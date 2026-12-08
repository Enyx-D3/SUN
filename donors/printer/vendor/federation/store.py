"""Train1 CP052: append-only multiwriter event journal and immutable content store.
No global timestamps or LWW. Concurrent updates retain distinct heads until explicit resolution.
"""
import hashlib,json,os,re,sqlite3,tempfile,threading
from pathlib import Path
from urllib.parse import quote

IDENT=re.compile(r'^[A-Za-z0-9_.-]{1,64}$')
DIGEST=re.compile(r'^[0-9a-f]{64}$')
MAX_OBJECT=64*1024*1024

class Store:
    def __init__(self,root,node_id):
        if not IDENT.fullmatch(node_id): raise ValueError('invalid node id')
        self.root=Path(root);self.root.mkdir(parents=True,exist_ok=True)
        self.node_id=node_id;self.lock=threading.RLock()
        self.blobs=self.root/'blobs';self.blobs.mkdir(exist_ok=True)
        self.db=sqlite3.connect(self.root/'journal.sqlite',check_same_thread=False,timeout=20)
        self.db.execute('PRAGMA journal_mode=WAL');self.db.execute('PRAGMA synchronous=FULL');self.db.execute('PRAGMA busy_timeout=20000')
        self.db.execute('CREATE TABLE IF NOT EXISTS events(origin TEXT NOT NULL, seq INTEGER NOT NULL, obj TEXT NOT NULL, digest TEXT, size INTEGER NOT NULL, parents TEXT NOT NULL, op TEXT NOT NULL, PRIMARY KEY(origin,seq))')
        self.db.execute('CREATE INDEX IF NOT EXISTS ix_obj ON events(obj)')
        self.db.commit()
    def close(self):self.db.close()
    def _valid_obj(self,key):
        if not isinstance(key,str) or not key or len(key)>350 or '\x00' in key: raise ValueError('bad object key')
    def put_blob(self,data):
        if not isinstance(data,bytes) or len(data)>MAX_OBJECT: raise ValueError('blob size/type')
        dig=hashlib.sha256(data).hexdigest();dst=self.blobs/dig
        if not dst.exists():
            fd,tmp=tempfile.mkstemp(dir=self.blobs,prefix='.tmp-')
            try:
                with os.fdopen(fd,'wb') as f:f.write(data);f.flush();os.fsync(f.fileno())
                os.replace(tmp,dst)
            finally:
                if os.path.exists(tmp):os.unlink(tmp)
        return dig
    def get_blob(self,dig):
        if not DIGEST.fullmatch(dig):raise ValueError('bad digest')
        p=self.blobs/dig
        if not p.is_file():raise FileNotFoundError(dig)
        data=p.read_bytes()
        if hashlib.sha256(data).hexdigest()!=dig:raise ValueError('corrupt blob')
        return data
    def has_blob(self,dig):return bool(DIGEST.fullmatch(str(dig)) and (self.blobs/dig).is_file())
    def _events(self,key):
        rows=self.db.execute('SELECT origin,seq,obj,digest,size,parents,op FROM events WHERE obj=?',(key,)).fetchall()
        return [self._conv(row) for row in rows]
    @staticmethod
    def _conv(row):return dict(origin=row[0],seq=row[1],obj=row[2],digest=row[3],size=row[4],parents=json.loads(row[5]),op=row[6],id=f'{row[0]}:{row[1]}')
    def heads(self,key):
        self._valid_obj(key)
        with self.lock:
            evs=self._events(key)
            replaced={p for e in evs for p in e['parents']}
            return sorted((e for e in evs if e['id'] not in replaced),key=lambda e:e['id'])
    def write(self,key,data=None,parents=None):
        self._valid_obj(key)
        with self.lock:
            if data is None:op='delete';dig=None;size=0
            else:op='put';dig=self.put_blob(data);size=len(data)
            current=[e['id'] for e in self.heads(key)]
            if parents is None:parents=current
            elif not isinstance(parents,list) or any(p not in current for p in parents):raise ValueError('resolution must reference current heads')
            seq=self.db.execute('SELECT coalesce(max(seq),0)+1 FROM events WHERE origin=?',(self.node_id,)).fetchone()[0]
            self.db.execute('INSERT INTO events VALUES (?,?,?,?,?,?,?)',(self.node_id,seq,key,dig,size,json.dumps(sorted(parents)),op));self.db.commit()
            return self._conv(self.db.execute('SELECT origin,seq,obj,digest,size,parents,op FROM events WHERE origin=? and seq=?',(self.node_id,seq)).fetchone())
    def resolve(self,key,chosen_id):
        with self.lock:
            h=self.heads(key);selected=next((e for e in h if e['id']==chosen_id),None)
            if not selected:raise ValueError('chosen version is not a current head')
            data=self.get_blob(selected['digest']) if selected['digest'] else None
            return self.write(key,data,parents=[e['id'] for e in h])
    def read(self,key):
        with self.lock:
            h=self.heads(key)
            if not h:raise KeyError(key)
            if len(h)>1:raise RuntimeError('CONFLICT:'+','.join(e['id'] for e in h))
            e=h[0]
            if e['op']=='delete':raise KeyError(key)
            return e,self.get_blob(e['digest'])
    def ingest(self,events):
        """Atomic journal batch with verified referenced payloads."""
        with self.lock:
            try:
                if not isinstance(events,list):raise ValueError('invalid batch')
                for e in events:
                    if isinstance(e,dict) and e.get('op')=='put':
                        digest=e.get('digest')
                        if not isinstance(digest,str) or not DIGEST.fullmatch(digest):raise ValueError('bad digest')
                        content=self.get_blob(digest)
                        if len(content)!=e.get('size'):raise ValueError('event/payload size mismatch')
                return self._ingest_checked(events)
            except Exception:
                self.db.rollback()
                raise
    def _ingest_checked(self,events):
        if not isinstance(events,list) or len(events)>1000:raise ValueError('invalid batch')
        count=0
        with self.lock:
            for e in events:
                if not isinstance(e,dict):raise ValueError('bad event')
                origin=e.get('origin');seq=e.get('seq');key=e.get('obj');dig=e.get('digest');size=e.get('size');parents=e.get('parents');op=e.get('op')
                if not isinstance(origin,str) or not IDENT.fullmatch(origin) or type(seq)!=int or seq<1 or seq>2**60:raise ValueError('invalid event id')
                self._valid_obj(key)
                if op not in ('put','delete') or type(size)!=int or size<0 or size>MAX_OBJECT:raise ValueError('bad event payload')
                if (op=='delete' and (dig is not None or size!=0)) or (op=='put' and (not isinstance(dig,str) or not DIGEST.fullmatch(dig))):raise ValueError('bad payload digest')
                if not isinstance(parents,list) or len(parents)>128 or len(set(parents))!=len(parents) or any(not isinstance(p,str) or not re.fullmatch(r'[A-Za-z0-9_.-]{1,64}:[1-9][0-9]{0,18}',p) for p in parents):raise ValueError('bad parents')
                if f'{origin}:{seq}' in parents:raise ValueError('self-parent')
                row=(origin,seq,key,dig,size,json.dumps(sorted(parents)),op)
                old=self.db.execute('SELECT origin,seq,obj,digest,size,parents,op FROM events WHERE origin=? and seq=?',(origin,seq)).fetchone()
                if old:
                    if old!=row:raise ValueError('event equivocation')
                    continue
                # Parent object consistency for any parent already known. Out-of-order parent checked on later arrival as well.
                for p in parents:
                    o,s=p.rsplit(':',1)
                    par=self.db.execute('SELECT obj FROM events WHERE origin=? AND seq=?',(o,int(s))).fetchone()
                    if par is not None and par[0]!=key:raise ValueError('cross-object parent')
                child_ids=[f'{origin}:{seq}']
                existing=self.db.execute('SELECT obj,parents FROM events').fetchall()
                if any(f'{origin}:{seq}' in json.loads(pp) and child_key!=key for child_key,pp in existing):raise ValueError('cross-object late parent')
                self.db.execute('INSERT INTO events VALUES (?,?,?,?,?,?,?)',row);count+=1
            self.db.commit()
        return count
    def clock(self):
        """Contiguous high water, not MAX(seq), so out-of-order deliveries cannot lose gaps."""
        with self.lock:
            out={};cur=self.db.execute('SELECT origin,seq FROM events ORDER BY origin,seq')
            for origin,seq in cur:
                expected=out.get(origin,0)+1
                if seq==expected:out[origin]=seq
            return out
    def changes(self,since,limit=100):
        if not isinstance(since,dict) or len(since)>1000 or not 1<=limit<=1000:raise ValueError('bad cursor')
        if any(not IDENT.fullmatch(str(k)) or type(v)!=int or v<0 for k,v in since.items()):raise ValueError('bad clock')
        with self.lock:
            rows=self.db.execute('SELECT origin,seq,obj,digest,size,parents,op FROM events ORDER BY origin,seq').fetchall()
            return [self._conv(r) for r in rows if r[1]>since.get(r[0],0)][:limit]
    def status(self):
        with self.lock:
            return {'node_id':self.node_id,'clock':self.clock(),'events':self.db.execute('select count(*) from events').fetchone()[0]}
