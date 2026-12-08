"""Persistent dependency-cone invalidation with source-version truth checks.
No speculative content generation: processors must supply their own derived outputs.
"""
import json,sqlite3,threading
from collections import deque

class DeltaGraph:
    def __init__(self,db_file,objects):
        self.db=sqlite3.connect(db_file,check_same_thread=False)
        self.db.execute('PRAGMA journal_mode=WAL');self.db.execute('PRAGMA synchronous=FULL')
        self.db.execute('CREATE TABLE IF NOT EXISTS derived(name TEXT PRIMARY KEY, inputs TEXT NOT NULL, output_sha TEXT NOT NULL, stale INTEGER NOT NULL DEFAULT 0)')
        self.db.execute('CREATE TABLE IF NOT EXISTS edges(src TEXT NOT NULL,dest TEXT NOT NULL,PRIMARY KEY(src,dest))')
        self.db.commit();self.lock=threading.RLock();self.objects=objects
    def close(self):self.db.close()
    def register(self,name,sources,output_sha):
        if not name or not isinstance(sources,dict) or not sources:raise ValueError('bad derived mapping')
        if name in sources:raise ValueError('self cycle')
        with self.lock:
            # A derived may depend on an existing derived. Avoid cycles.
            for src in sources:
                if self._reachable(name,src):raise ValueError('dependency cycle')
            self.db.execute('INSERT OR REPLACE INTO derived VALUES (?,?,?,0)',(name,json.dumps(sources,sort_keys=True),output_sha))
            self.db.execute('DELETE FROM edges WHERE dest=?',(name,))
            for src in sources:self.db.execute('INSERT INTO edges VALUES (?,?)',(src,name))
            self.db.commit()
    def _reachable(self,start,target):
        queue=[start];seen=set()
        while queue:
            x=queue.pop()
            if x==target:return True
            if x in seen:continue
            seen.add(x);queue.extend(r[0] for r in self.db.execute('SELECT dest FROM edges WHERE src=?',(x,)))
        return False
    def invalidate(self,changed):
        with self.lock:
            seen=set();queue=deque([changed]);out=[]
            while queue:
                item=queue.popleft()
                for (dest,) in self.db.execute('SELECT dest FROM edges WHERE src=?',(item,)):
                    if dest in seen:continue
                    seen.add(dest);out.append(dest);queue.append(dest)
            for name in out:self.db.execute('UPDATE derived SET stale=1 WHERE name=?',(name,))
            self.db.commit();return sorted(out)
    def status(self,name):
        row=self.db.execute('SELECT inputs,output_sha,stale FROM derived WHERE name=?',(name,)).fetchone()
        if row is None:raise KeyError(name)
        sources=json.loads(row[0]);stale=bool(row[2]);mismatches=[]
        for oid,version in sources.items():
            try:
                if oid.startswith('derived:'):
                    dep=self.status(oid)
                    actual=dep['output_sha'];stale=stale or dep['stale']
                else:actual=self.objects.get_manifest(oid)['manifest_sha']
                if version!=actual:mismatches.append(oid)
            except (KeyError,RuntimeError):mismatches.append(oid)
        return {'name':name,'output_sha':row[1],'stale':stale or bool(mismatches),'changed_sources':mismatches}
