"""Snapshot-bound, exact-source backed lexical/metadata search projection.
Index is disposable; underlying .ASIF object manifests and CP052 logs are authoritative.
"""
import json,sqlite3,threading
from .objects import ASIFObjects

class SearchProjection:
    def __init__(self,db_file,objects:ASIFObjects):
        self.objects=objects;self.lock=threading.RLock()
        self.db=sqlite3.connect(db_file,check_same_thread=False)
        self.db.execute('PRAGMA journal_mode=WAL');self.db.execute('PRAGMA synchronous=FULL')
        self.db.execute('CREATE TABLE IF NOT EXISTS records(id TEXT PRIMARY KEY, manifest_sha TEXT NOT NULL, facets TEXT NOT NULL)')
        self.db.execute('CREATE VIRTUAL TABLE IF NOT EXISTS text_fts USING fts5(id UNINDEXED, body, tokenize="unicode61")')
        self.db.commit()
    def close(self):self.db.close()
    def reindex(self,logical_id):
        snapshot=self.objects.get_manifest(logical_id);m=snapshot['manifest'];size=m['size']
        if size>4*1024*1024:raise ValueError('text indexing requires <= 4MiB; stream-index planned')
        txt=self.objects.read_range(logical_id,0,size).decode('utf8')
        with self.lock:
            self.db.execute('DELETE FROM records WHERE id=?',(logical_id,))
            self.db.execute('DELETE FROM text_fts WHERE id=?',(logical_id,))
            self.db.execute('INSERT INTO records VALUES (?,?,?)',(logical_id,snapshot['manifest_sha'],json.dumps(m['meta'].get('facets',{}),sort_keys=True)))
            self.db.execute('INSERT INTO text_fts(id,body) VALUES (?,?)',(logical_id,txt))
            self.db.commit()
        return snapshot['manifest_sha']
    def search(self,query,facets=None,limit=10):
        if not isinstance(query,str) or not query.strip() or len(query)>500 or not 1<=limit<=100:raise ValueError('invalid query')
        with self.lock:
            rows=self.db.execute('SELECT id,rank FROM text_fts WHERE text_fts MATCH ? ORDER BY rank LIMIT ?',(query,limit*10)).fetchall()
            out=[]
            for oid,rank in rows:
                stored=self.db.execute('SELECT manifest_sha,facets FROM records WHERE id=?',(oid,)).fetchone()
                if stored is None:continue
                try:real=self.objects.get_manifest(oid)
                except (KeyError,RuntimeError):continue
                if real['manifest_sha']!=stored[0]:continue # fail-closed invalidation
                actual=json.loads(stored[1])
                if facets and any(actual.get(k)!=v for k,v in facets.items()):continue
                out.append({'id':oid,'manifest_sha':stored[0],'score':-rank,'facets':actual})
                if len(out)>=limit:break
            return out
