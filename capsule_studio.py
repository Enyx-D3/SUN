"""Local explicit revision approval and optional native Capsule playback/export."""
import io, json, hashlib, zipfile, tempfile, subprocess
from pathlib import Path
import sun, capsule_bridge as base
from donors.capsule_support.capsule_export import convert
ROOT=Path(__file__).resolve().parent
sha=lambda b:hashlib.sha256(b).hexdigest()

def snapshot(key):
    if not isinstance(key,str) or key not in sun.INDEXES or key not in sun.GRAPHS or key not in sun.VERSIONS:raise ValueError('Local manufactured package required')
    m=sun.MANIFESTS[key]; idx=sun.INDEXES[key]; parent=sun.VERSIONS[key]['parent']
    if sun.digest({'manifest':m,'index':idx,'parent':parent})!=key:raise ValueError('Package identity mismatch')
    for p,h in idx.items():
        if sha(sun.read_member(key,p))!=h:raise ValueError('Member identity mismatch')
    if json.loads(sun.read_member(key,'graph.json'))!=sun.GRAPHS[key]:raise ValueError('Graph snapshot mismatch')
    return m,idx,parent

def lineage(key):
    seen=set(); current=key
    while True:
        if current in seen or len(seen)>=200:raise ValueError('Invalid ancestry')
        seen.add(current); m,idx,parent=snapshot(current)
        if parent is None:
            base.approved_zip(current);return current
        pm,pi,_=snapshot(parent)
        change=m.get('change',{}); path=change.get('path')
        if m.get('parent')!=parent or m.get('approval')!=pm.get('approval') or change.get('kind')!='explicit-owner-static-page-replacement' or path not in [p['path'] for p in pm['pages']] or set(idx)!=set(pi) or any(idx[p]!=pi[p] for p in idx if p not in {path,'endpoint.json','graph.json'}):raise ValueError('Invalid revision lineage')
        current=parent

def revision_record(key):
    root=lineage(key);m,idx,parent=snapshot(key)
    if parent is None:raise ValueError('Original already has brief approval')
    return {'schema':'sun.revision.approval/1','revision':key,'parent':parent,'approved_root':root,'original_brief':m['approval'],'member_index_sha256':sun.digest(idx)}

def approve_revision(key,expected):
    if expected!=key:raise ValueError('Exact displayed revision required')
    record=revision_record(key)
    # Managed histories have a single authority. Guard legacy standalone approval
    # under the same SQLite write reservation used by the managed head CAS.
    with sun.db() as c:
        c.execute('BEGIN IMMEDIATE')
        if c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='t05_history'").fetchone():
            current=record['parent'];seen=set()
            while current is not None:
                if current in seen or len(seen)>=200:raise ValueError('Invalid ancestry')
                seen.add(current)
                if c.execute('SELECT 1 FROM t05_history WHERE package=? LIMIT 1',(current,)).fetchone():
                    raise ValueError('Managed revision requires an exact maintenance Tick decision')
                row=c.execute('SELECT value FROM kv WHERE namespace=? AND key=?',('versions',current)).fetchone()
                if row is None:raise ValueError('Missing revision ancestry')
                current=json.loads(row[0])['parent']
        c.execute('INSERT OR IGNORE INTO kv VALUES (?,?,?)',('revision_approvals',key,json.dumps(record)))
        actual=c.execute('SELECT value FROM kv WHERE namespace=? AND key=?',('revision_approvals',key)).fetchone()
        if json.loads(actual[0])!=record:raise ValueError('Conflicting revision approval')
    return record

def authorized_zip(key):
    m,idx,parent=snapshot(key)
    if parent is None:return base.approved_zip(key)
    if key not in sun.Store('revision_approvals') or sun.Store('revision_approvals')[key]!=revision_record(key):raise ValueError('Explicit approval of this exact revision required')
    raw=sun.export_package(key)
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        if set(z.namelist())!=set(idx)|{'manifest.json'} or json.loads(z.read('manifest.json'))!=m or any(sha(z.read(p))!=h for p,h in idx.items()):raise ValueError('Export mismatch')
    return raw

def create(key):
    raw=authorized_zip(key);suitcase,pin=convert(raw)
    with tempfile.TemporaryDirectory() as d:
        p=Path(d)/'package.asif';p.write_bytes(suitcase);native=base.replay(p,pin)
    if native.get('integrity')!='PASS' or native.get('sourceZip')!=sha(raw):raise ValueError('Native replay mismatch')
    receipt={'schema':'sun.capsule.studio/1','package_key':key,'source_zip_sha256':sha(raw),'suitcase_sha256':sha(suitcase),'trusted_index_sha256':pin,'native_replay':native}
    # Atomic local persistence, identity derives from exact suitcase bytes and package.
    eid=sun.digest(receipt)
    with sun.db() as c:
        for ns,val in [('capsule_bytes',suitcase),('capsule_receipts',json.dumps(receipt))]:c.execute('INSERT OR IGNORE INTO kv VALUES (?,?,?)',(ns,eid,val))
    return {'id':eid,**receipt}

def stored(eid):
    r=sun.Store('capsule_receipts')[eid]; b=sun.Store('capsule_bytes',True)[eid]
    if sun.digest(r)!=eid or sha(b)!=r['suitcase_sha256']:raise ValueError('Capsule identity mismatch')
    return r,b

def download(eid):
    r,b=stored(eid);out=io.BytesIO()
    with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED) as z:z.writestr('package.asif',b);z.writestr('receipt.json',json.dumps(r,indent=2))
    return out.getvalue()

def page(eid,n):
    r,b=stored(eid);m=sun.MANIFESTS[r['package_key']]
    if type(n)!=int or not 0<=n<len(m['pages']):raise ValueError('Invalid page index')
    path=m['pages'][n]['path']
    with tempfile.TemporaryDirectory() as d:
        f=Path(d)/'package.asif';f.write_bytes(b)
        p=subprocess.run(['node',str(ROOT/'capsule_selected.cjs'),str(f),r['trusted_index_sha256'],path],capture_output=True,timeout=90)
        if p.returncode:raise ValueError('Native selected-page replay failed')
    if sha(p.stdout)!=sun.INDEXES[r['package_key']][path]:raise ValueError('Page hash mismatch')
    return p.stdout
