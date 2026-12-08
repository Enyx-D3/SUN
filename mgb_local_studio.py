"""CP009 local composition boundary. Single trusted local owner session only.
T05 is the studio accepted-head authority; T02 is a separate research alternative.
Partition files are local, pinned transport snapshots, not CP064 storage.
"""
import hashlib,json,os,re,tempfile
from pathlib import Path
import sun,capsule_studio,capsule_partition_t04 as partition
from maintenance_t05 import Maintenance,project_id


def dispatch(path,d):
    p=project_id(d['project']);m=Maintenance()
    if path=='/maintenance-status':return {'head':m.head(p),'pending':m.pending(p)}
    if path=='/maintenance-initialize':return {'head':m.initialize(p,d['id']),'pending':m.pending(p)}
    if path=='/maintenance-patch':
        h=m.head(p)
        if h['package']!=d['expected']:raise ValueError('Open the exact accepted head before proposing a patch')
        t=m.propose_patch(p,d['n'],d['title'],d['body'],expected=d['expected'])
        if t['base']!=d['expected']:raise ValueError('Head moved; refresh before reviewing proposal')
        return t
    if path=='/maintenance-refresh':return m.propose_refresh(p,d['id'])
    if path=='/maintenance-rollback':return m.propose_rollback(p,d['generation'])
    if path=='/maintenance-revoke':return m.revoke_pending(p,d['epoch'])
    if path=='/maintenance-decide':
        with sun.db() as c:
            r=c.execute('SELECT project FROM t05_ticks WHERE id=?',(d['tick'],)).fetchone()
            if not r or r[0]!=p:raise ValueError('Unknown tick in this project')
        return m.decide(d['tick'],d['candidate'],d['decision'])
    raise ValueError('Unknown maintenance operation')


def file_sha(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
    return h.hexdigest()


def directory():
    p=sun.DB.parent/(sun.DB.name+'.partitions');p.mkdir(exist_ok=True);return p


def partition_create(key):
    root=directory()
    with tempfile.TemporaryDirectory(dir=root,prefix='stage-') as t:
        staged=Path(t)/'bundle.zip';r=partition.create(key,staged)
        receipt={**r,'bundle_sha256':file_sha(staged),'scope':'local optional partition export; separately pinned outer index'}
        eid=sun.digest(receipt);dest=root/(eid+'.zip')
        try:os.link(staged,dest)
        except FileExistsError:
            if file_sha(dest)!=receipt['bundle_sha256']:raise ValueError('Existing partition conflict')
        with sun.db() as c:
            c.execute('INSERT OR IGNORE INTO kv VALUES (?,?,?)',('partition_receipts',eid,json.dumps(receipt)))
        return {'id':eid,**receipt}


def stored(eid):
    if not isinstance(eid,str) or not re.fullmatch('[0-9a-f]{64}',eid):raise ValueError('Invalid partition export ID')
    r=sun.Store('partition_receipts')[eid];p=directory()/(eid+'.zip')
    if sun.digest(r)!=eid or p.stat().st_size!=r['bundle_bytes']:raise ValueError('Partition identity mismatch')
    return r,p


def partition_page(eid,n):
    r,p=stored(eid);key=r['package_key'];pages=sun.MANIFESTS[key]['pages']
    if type(n)!=int or not 0<=n<len(pages):raise ValueError('Invalid page')
    b=partition.page(p,r['index_sha256'],n)
    if hashlib.sha256(b).hexdigest()!=sun.INDEXES[key][pages[n]['path']]:raise ValueError('SUN page identity mismatch')
    return b


def partition_download(eid):
    r,p=stored(eid);raw=p.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=r['bundle_sha256']:raise ValueError('Partition bundle mismatch')
    return raw
