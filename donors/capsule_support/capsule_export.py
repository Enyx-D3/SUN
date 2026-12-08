"""Additive, offline CP005 ZIP -> Capsule CP009 suitcase adapter. Static text members only.
The experimental suitcase is NOT CP064 ASIF or a production filesystem.
No HTML execution, networking, extraction to disk, or modification of the source package.
"""
import argparse,base64,hashlib,io,json,stat,zipfile
from pathlib import Path,PurePosixPath
CAP=1500000000000000; MAX_RAW=6*1048576; MAX_MEMBERS=2000
MAGIC='B2-ASIF-SUITCASE/0.1\n'; INDEX='/indexes/sun-integrity.json'
def sha(b):return hashlib.sha256(b).hexdigest()
def fnv(b):
    h=2166136261
    for x in b:h=((h^x)*16777619)&0xffffffff
    return f'{h:08x}'
def canonical(o):return json.dumps(o,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()
def safe(p):return bool(p) and not p.startswith('/') and all(x not in ('','.','..') and len(x)<=120 and not any(ord(c)<32 or c in '\\:' for c in x) for x in p.split('/'))
def convert(raw):
    if len(raw)>16*1048576:raise ValueError('archive limit')
    nodes={'/':{'type':'dir','tags':[]}}
    def directory(p):
        if p in nodes:
            if nodes[p]['type']!='dir':raise ValueError('file/directory conflict')
            return
        directory(p.rsplit('/',1)[0] or '/');nodes[p]={'type':'dir','tags':[]}
    def put(p,b):
        directory(p.rsplit('/',1)[0] or '/')
        if p in nodes:raise ValueError('duplicate path')
        nodes[p]={'type':'file','size':len(b),'tags':['SUN'], 'extents':([{'offset':0,'length':len(b),'mode':'raw','seed':0,'data':base64.b64encode(b).decode(),'rawBytes':len(b),'fnv32':fnv(b)}] if b else [])}
    for p in ['original','content','indexes','deltas','databox','cache','experiments','graphs','logs','models','snapshots']:directory('/'+p)
    files={};total=0;seen=set()
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        if len(z.infolist())>MAX_MEMBERS:raise ValueError('member count limit')
        for i in z.infolist():
            p=i.filename.rstrip('/')
            if not safe(p) or p.casefold() in seen or stat.S_ISLNK(i.external_attr>>16) or i.flag_bits&1:raise ValueError('unsafe archive member')
            seen.add(p.casefold())
            if i.is_dir():continue
            if i.file_size>4*1048576 or i.file_size>max(1,i.compress_size)*200:raise ValueError('member budget')
            total+=i.file_size
            if total>MAX_RAW:raise ValueError('Capsule six MiB raw budget')
            b=z.read(i);b.decode('utf8',errors='strict')
            files[p]=b
    manifest=json.loads(files['manifest.json'])
    if manifest.get('schema')!='sun.package/1' or not isinstance(manifest.get('pages'),list) or not manifest['pages']:raise ValueError('SUN package manifest required')
    pages=manifest['pages'];paths=[p['path'] for p in pages]
    if len(set(paths))!=len(paths) or any(p not in files or not p.endswith('.html') for p in paths):raise ValueError('invalid page reference')
    hashes={p:{'bytes':len(b),'sha256':sha(b)} for p,b in sorted(files.items())}
    index=canonical({'schema':'sun.capsule.bridge/1','source_zip_sha256':sha(raw),'approval':manifest.get('approval'),'members':hashes,'pages':paths})
    if total+len(index)>MAX_RAW:raise ValueError('Capsule six MiB raw budget including index')
    for p,b in files.items():put('/content/'+p,b)
    put(INDEX,index)
    db={'format':'B2-ASIF-SUITCASE/0.1','capacity':CAP,'nodes':nodes,'mount':{'id':'ASIF_1500TB','path':'/','logicalBytes':CAP,'kind':'sparse-virtual-descriptor','attached':True,'physicallyAllocatedBytes':0},'mag':{'weights':[.35,.28,.22,.15],'hits':0,'baseline':0,'obs':0,'transitions':{},'last':None},'settings':{'theme':'light','font':14,'budget':6,'learn':.3,'autocal':True,'autosave':False}}
    return MAGIC.encode()+canonical(db),sha(index)
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('source',type=Path);p.add_argument('output',type=Path);a=p.parse_args();raw,index=convert(a.source.read_bytes());a.output.write_bytes(raw);print(json.dumps({'suitcase_sha256':sha(raw),'trusted_index_sha256':index,'bytes':len(raw)}))
