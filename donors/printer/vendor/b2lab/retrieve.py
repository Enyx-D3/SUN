"""CP004 local, evidence-verified, current-version FTS index.

Source bytes live exclusively in canonical .ASIF; the SQLite FTS data is a
rebuildable *derived* accelerator. Every returned line is verified against
.ASIF before inclusion. Input code is never imported or executed.
"""
import hashlib
import json
import sqlite3
from pathlib import Path

MAX_TEXT_BYTES = 2_000_000
MAX_QUERY_CHARS = 200

class EvidenceSearch:
    def __init__(self, lab):
        self.lab = lab
        self.path = Path(lab.root) / 'search_derived.sqlite'
        self.db = sqlite3.connect(self.path)
        self.db.execute('CREATE TABLE IF NOT EXISTS documents (doc_key TEXT PRIMARY KEY, project TEXT NOT NULL, path TEXT NOT NULL, logical_id TEXT NOT NULL, sha256 TEXT NOT NULL, status TEXT NOT NULL, reason TEXT NOT NULL)')
        self.db.execute('CREATE VIRTUAL TABLE IF NOT EXISTS lines USING fts5(doc_key UNINDEXED, project UNINDEXED, path UNINDEXED, logical_id UNINDEXED, line_number UNINDEXED, byte_start UNINDEXED, byte_length UNINDEXED, content, tokenize="unicode61")')
        self.db.commit()

    def close(self): self.db.close()

    def _current_items(self):
        items = {}
        for key in self.lab.keys('b2:item:'):
            item = self.lab.latest(key)
            if item is not None:
                items[key] = item
        return items

    def sync(self):
        items = self._current_items()
        inserted=0; reused=0; skipped=0; deleted=0
        with self.db:
            existing={r[0]:r[1] for r in self.db.execute('SELECT doc_key,sha256 FROM documents')}
            for key in sorted(set(existing)-set(items)):
                self.db.execute('DELETE FROM lines WHERE doc_key=?',(key,))
                self.db.execute('DELETE FROM documents WHERE doc_key=?',(key,)); deleted+=1
            for key,item in sorted(items.items()):
                sha=item['sha256']
                if existing.get(key)==sha:
                    reused+=1
                    continue
                self.db.execute('DELETE FROM lines WHERE doc_key=?',(key,))
                self.db.execute('DELETE FROM documents WHERE doc_key=?',(key,))
                status='indexed';reason='';size=item['size']
                if Path(item['path']).suffix.lower() not in {'.txt','.md','.py','.json','.csv','.ts','.tsx','.js','.dart','.sh','.html','.css','.yaml','.yml','.toml','.java','.kt','.rs','.go','.c','.h','.cpp'}:
                    status='not_indexed';reason='unsupported extension'
                elif size>MAX_TEXT_BYTES:
                    status='not_indexed';reason='text size limit'
                else:
                    raw=self.lab.obj.read_range(item['logical_id'],0,size)
                    if hashlib.sha256(raw).hexdigest()!=sha:
                        raise ValueError('ASIF source verification failed before indexing')
                    try: raw.decode('utf-8')
                    except UnicodeError: status='not_indexed';reason='not UTF-8'
                    if status=='indexed':
                        cursor=0
                        for line_no,part in enumerate(raw.splitlines(keepends=True),1):
                            payload=part.rstrip(b'\r\n')
                            if len(payload)>16_384:
                                # Long lines are omitted explicitly to preserve reliable byte offsets.
                                skipped+=1
                            else:
                                body=payload.decode('utf-8')
                                self.db.execute('INSERT INTO lines(doc_key,project,path,logical_id,line_number,byte_start,byte_length,content) VALUES(?,?,?,?,?,?,?,?)',
                                    (key,item['project'],item['path'],item['logical_id'],line_no,cursor,len(payload),body))
                            cursor+=len(part)
                        assert cursor==size, 'line offsets do not cover source'
                self.db.execute('INSERT INTO documents(doc_key,project,path,logical_id,sha256,status,reason) VALUES(?,?,?,?,?,?,?)',
                    (key,item['project'],item['path'],item['logical_id'],sha,status,reason))
                inserted+=1
        stats=self.db.execute('SELECT status,COUNT(*) FROM documents GROUP BY status').fetchall()
        return {'indexed_sources':dict(stats).get('indexed',0),'not_indexed_sources':dict(stats).get('not_indexed',0),
                'source_rows_inserted':inserted,'reused':reused,'removed':deleted,'oversized_lines_unindexed':skipped,
                'scope':'current document versions only; FTS is derived and rebuildable'}

    def query(self,q,limit=20,project=None):
        if not isinstance(q,str) or not q.strip() or len(q)>MAX_QUERY_CHARS: raise ValueError('query length 1..200 required')
        if not isinstance(limit,int) or not 1<=limit<=100: raise ValueError('limit must be 1..100')
        self.sync()
        # Tokenize a user search string as an *escaped phrase*, never as SQL or FTS syntax.
        phrase='"'+q.strip().replace('"','""')+'"'
        sql='SELECT l.project,l.path,l.logical_id,l.line_number,l.byte_start,l.byte_length,l.content,d.sha256 FROM lines l JOIN documents d ON l.doc_key=d.doc_key WHERE lines MATCH ?'
        args=[phrase]
        if project:
            sql+=' AND l.project=?';args.append(project)
        sql+=' ORDER BY bm25(lines), l.project, l.path, CAST(l.line_number AS INTEGER) LIMIT ?';args.append(limit)
        matches=[]
        for p,path,logical,line,offset,length,body,expected in self.db.execute(sql,args):
            original=self.lab.obj.read_range(logical,int(offset),int(length))
            if original!=body.encode('utf-8'):
                raise ValueError('derived-index versus ASIF source mismatch')
            if self.lab.obj.get_manifest(logical)['manifest']['meta']['sha256']!=expected:
                raise ValueError('derived-index versus ASIF manifest mismatch')
            matches.append({'project':p,'path':path,'logical_id':logical,'source_sha256':expected,
                            'line':int(line),'byte_start':int(offset),'byte_length':int(length),
                            'text':body[:500],'verified_against_asif':True})
        return {'query':q,'results':matches,'returned':len(matches),'mode':'phrase/FTS5; verified .ASIF source line'}
