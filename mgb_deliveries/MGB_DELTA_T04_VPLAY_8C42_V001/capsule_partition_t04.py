"""SUN CP008 optional partitioned Capsule adapter; no donor or baseline mutation."""
from __future__ import annotations
import argparse, hashlib, io, json, os, re, subprocess, tempfile, zipfile
from pathlib import Path
import sun, capsule_studio, capsule_bridge
from donors.capsule_support.capsule_export import convert, safe, MAX_RAW, MAX_MEMBERS

ROOT=Path(__file__).resolve().parent
SCHEMA='sun.capsule.partition/1'
PART_RAW=5*1048576
MAX_BUNDLE=128*1048576
MAX_INDEX=2*1048576
MAX_PART=12*1048576
MAX_PARTS=2000
ANCHOR='transport-anchor.html'
sha=lambda b:hashlib.sha256(b).hexdigest()
canon=lambda x:json.dumps(x,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode('utf-8')

def _zipwrite(z,path,raw):
    info=zipfile.ZipInfo(path,date_time=(1980,1,1,0,0,0));info.compress_type=zipfile.ZIP_STORED;z.writestr(info,raw)

def _parts(members,target):
    group=[]; size=0
    for p,b in members:
        # Keep members whole. Reserve at least 1 MiB for native index and transport metadata.
        if len(b)>target:raise ValueError('Member exceeds partition target')
        if group and (size+len(b)>target or len(group)>=MAX_MEMBERS-2):
            yield group;group=[];size=0
        group.append((p,b));size+=len(b)
    if group:yield group

def _shard(group,page_paths,approval):
    selected=[{'path':'payload/'+p} for p,_ in group if p in page_paths]
    if not selected:selected=[{'path':ANCHOR}]
    m={'schema':'sun.package/1','approval':approval,'pages':selected,'transport_only':True}
    bio=io.BytesIO()
    with zipfile.ZipFile(bio,'w') as z:
        _zipwrite(z,'manifest.json',canon(m))
        if selected[0]['path']==ANCHOR:_zipwrite(z,ANCHOR,b'<!doctype html><title>Transport metadata only</title>')
        for p,b in group:_zipwrite(z,'payload/'+p,b)
    raw=bio.getvalue(); suitcase,pin=convert(raw)
    return raw,suitcase,pin

def create(key:str, output:Path|str, *, target:int=PART_RAW)->dict:
    """Authorize exact CP008 package, write a new portable ZIP, return separately pinnable index hash."""
    if type(target)!=int or not sun.MAX_ENTRY<=target<=PART_RAW:raise ValueError('Invalid partition target')
    output=Path(output).resolve()
    if output.exists():raise FileExistsError(output)
    raw=capsule_studio.authorized_zip(key)
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        infos=z.infolist()
        if not 1<=len(infos)<=sun.MAX_FILES or sum(i.file_size for i in infos)>sun.MAX_TOTAL+sun.MAX_ENTRY:raise ValueError('Package budget')
        if any(i.file_size>sun.MAX_ENTRY for i in infos):raise ValueError('Member budget')
        names=[i.filename for i in infos]
        if len({p.casefold() for p in names})!=len(names) or any(not safe(p) or i.is_dir() for p,i in zip(names,infos)):raise ValueError('Invalid member path')
        m=json.loads(z.read('manifest.json'));pages=[p['path'] for p in m['pages']]
        if len(set(pages))!=len(pages) or any(p not in names or not p.endswith('.html') for p in pages):raise ValueError('Invalid page references')
        ordered=sorted(names,key=lambda p:(p not in pages,p))
        members=[(p,z.read(p)) for p in ordered]
    for _,b in members:b.decode('utf-8',errors='strict')
    index={'schema':SCHEMA,'package_key':key,'source_zip_sha256':sha(raw),'approval':m['approval'],'pages':pages,'page_titles':[p['title'] for p in m['pages']],'members':{},'parts':[]}
    output.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.sun-part-',dir=output.parent) as d:
        temp=Path(d); stage=temp/'bundle.zip'; pfile=temp/'replay.asif'
        with zipfile.ZipFile(stage,'w') as bundle:
            for n,group in enumerate(_parts(members,target)):
                if n>=MAX_PARTS:raise ValueError('Too many partitions')
                inner,suitcase,pin=_shard(group,set(pages),m['approval'])
                if len(suitcase)>MAX_PART:raise ValueError('Partition envelope budget')
                pfile.write_bytes(suitcase);receipt=capsule_bridge.replay(pfile,pin)
                if receipt.get('integrity')!='PASS' or receipt.get('sourceZip')!=sha(inner):raise ValueError('Native partition receipt mismatch')
                name=f'parts/{n:04d}.asif'
                index['parts'].append({'name':name,'bytes':len(suitcase),'sha256':sha(suitcase),'trusted_index_sha256':pin,'source_zip_sha256':sha(inner)})
                for p,b in group:index['members'][p]={'part':n,'bytes':len(b),'sha256':sha(b)}
                _zipwrite(bundle,name,suitcase)
            data=canon(index)
            if len(data)>MAX_INDEX:raise ValueError('Outer index budget')
            _zipwrite(bundle,'index.json',data)
        if stage.stat().st_size>MAX_BUNDLE:raise ValueError('Bundle budget')
        # Same-filesystem atomic no-overwrite publication; any failure leaves no output.
        os.link(stage,output)
    return {'schema':SCHEMA,'package_key':key,'index_sha256':sha(data),'parts':len(index['parts']),'members':len(members),'raw_bytes':sum(len(b) for _,b in members),'bundle_bytes':output.stat().st_size}

def _index(z,pin):
    if not isinstance(pin,str) or not re.fullmatch('[a-f0-9]{64}',pin):raise ValueError('Trusted outer index pin required')
    infos=z.infolist();names=[i.filename for i in infos]
    if not 2<=len(infos)<=MAX_PARTS+1 or len(set(names))!=len(names):raise ValueError('Invalid bundle members')
    if any(i.compress_type!=zipfile.ZIP_STORED or i.flag_bits&1 for i in infos):raise ValueError('Invalid bundle encoding')
    if z.getinfo('index.json').file_size>MAX_INDEX:raise ValueError('Outer index budget')
    data=z.read('index.json')
    if sha(data)!=pin:raise ValueError('Outer index mismatch')
    idx=json.loads(data)
    if idx.get('schema')!=SCHEMA:raise ValueError('Wrong partition schema')
    parts=idx['parts']; members=idx['members']; pages=idx['pages']
    if not 1<=len(parts)<=MAX_PARTS or not 1<=len(members)<=sun.MAX_FILES or not pages or len(set(pages))!=len(pages) or 'manifest.json' not in members:raise ValueError('Invalid index shape')
    if any(p not in members or not p.endswith('.html') for p in pages):raise ValueError('Invalid page map')
    if not isinstance(idx.get('page_titles'),list) or len(idx['page_titles'])!=len(pages) or any(not isinstance(t,str) or len(t)>200 for t in idx['page_titles']):raise ValueError('Invalid page title map')
    expected={'index.json'}
    for n,p in enumerate(parts):
        name=f'parts/{n:04d}.asif';expected.add(name)
        if p['name']!=name or not 0<p['bytes']<=MAX_PART or z.getinfo(name).file_size!=p['bytes']:raise ValueError('Invalid partition metadata')
    if set(names)!=expected:raise ValueError('Unexpected bundle member')
    if any(not safe(p) or type(v['part'])!=int or not 0<=v['part']<len(parts) or not 0<=v['bytes']<=sun.MAX_ENTRY for p,v in members.items()):raise ValueError('Invalid member map')
    return idx

def _open(bundle):
    p=Path(bundle)
    if p.stat().st_size>MAX_BUNDLE:raise ValueError('Bundle budget')
    return zipfile.ZipFile(p)

def index(bundle,pin):
    with _open(bundle) as z:return _index(z,pin)

def _read(z,idx,path):
    rec=idx['members'].get(path)
    if rec is None:raise ValueError('Unknown original member')
    part=idx['parts'][rec['part']];b=z.read(part['name'])
    if sha(b)!=part['sha256']:raise ValueError('Partition digest mismatch')
    with tempfile.TemporaryDirectory() as d:
        f=Path(d)/'selected.asif';f.write_bytes(b)
        p=subprocess.run(['node',str(ROOT/'capsule_selected.cjs'),str(f),part['trusted_index_sha256'],'payload/'+path],capture_output=True,timeout=90)
        if p.returncode:raise ValueError('Native selected member replay failed')
    if len(p.stdout)!=rec['bytes'] or sha(p.stdout)!=rec['sha256']:raise ValueError('Original member mismatch')
    return p.stdout

def member(bundle,pin,path):
    with _open(bundle) as z:return _read(z,_index(z,pin),path)

def page(bundle,pin,n):
    with _open(bundle) as z:
        idx=_index(z,pin)
        if type(n)!=int or not 0<=n<len(idx['pages']):raise ValueError('Invalid page index')
        return _read(z,idx,idx['pages'][n])

def main():
    p=argparse.ArgumentParser(description=__doc__);sub=p.add_subparsers(dest='cmd',required=True)
    c=sub.add_parser('create');c.add_argument('key');c.add_argument('output');c.add_argument('--state',type=Path,required=True)
    r=sub.add_parser('page');r.add_argument('bundle');r.add_argument('pin');r.add_argument('n',type=int);r.add_argument('output')
    i=sub.add_parser('index');i.add_argument('bundle');i.add_argument('pin')
    a=p.parse_args()
    if a.cmd=='create':
        sun.DB=a.state.resolve()
        if not sun.DB.is_file():p.error('Existing SUN state required')
        print(json.dumps(create(a.key,a.output),indent=2))
    elif a.cmd=='page':
        data=page(a.bundle,a.pin,a.n)
        with open(a.output,'xb') as f:f.write(data)
    else:print(json.dumps(index(a.bundle,a.pin),indent=2))
if __name__=='__main__':main()
