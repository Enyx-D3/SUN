"""SUN CP005 local bounded endpoint-first manufacturing."""
import io, json, zipfile, hashlib, html, re, time, stat, secrets, sqlite3
from pathlib import Path, PurePosixPath
from contextlib import contextmanager
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs
from graph_bridge import plan as graph_plan, impact as graph_impact, revise as graph_revise, bind as graph_bind, backward_order
from compiler import compile_endpoint, public_plan, simulate, render_page, PROFILES
ROOT=Path(__file__).parent
MAX_UPLOAD=16*1024*1024; MAX_TOTAL=64*1024*1024; MAX_ENTRY=4*1024*1024; MAX_FILES=2000
FIELDS=['intention','audience','content','constraints']
EXT={'.txt','.md','.html','.htm','.json','.csv','.pdf','.png','.jpg','.jpeg','.webp','.svg','.docx','.xlsx','.js','.css','.asif','.zip'}
# Local SQLite fallback, not native .ASIF or GraphOS. Separate connections per operation.
DB=ROOT/'sun-state.sqlite3'
@contextmanager
def db():
    c=sqlite3.connect(DB,timeout=20)
    try:
        with c:
            c.execute('CREATE TABLE IF NOT EXISTS kv (namespace TEXT, key TEXT, value BLOB, PRIMARY KEY(namespace,key))')
            yield c
    finally:
        c.close()
class Store:
    def __init__(self,namespace,binary=False): self.ns=namespace; self.binary=binary
    def __setitem__(self,k,v):
        with db() as c: c.execute('INSERT OR REPLACE INTO kv VALUES (?,?,?)',(self.ns,k,v if self.binary else json.dumps(v)))
    def __getitem__(self,k):
        with db() as c: r=c.execute('SELECT value FROM kv WHERE namespace=? AND key=?',(self.ns,k)).fetchone()
        if r is None: raise KeyError(k)
        return r[0] if self.binary else json.loads(r[0])
    def __contains__(self,k):
        with db() as c: return c.execute('SELECT 1 FROM kv WHERE namespace=? AND key=?',(self.ns,k)).fetchone() is not None
    def add(self,k): self[k]=True
APPROVALS=Store('approvals'); PACKAGES=Store('packages',True); FILES=Store('sources',True); MANIFESTS=Store('manifests'); VERSIONS=Store('versions'); GRAPHS=Store('graphs'); OBJECTS=Store('objects',True); INDEXES=Store('indexes'); PREFS=Store('preferences'); PROJECT=Store('project')
BRIEFS=Store('approved_briefs')
TOKEN=secrets.token_urlsafe(32)
def digest(obj): return hashlib.sha256(json.dumps(obj,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
def valid_name(name):
    return bool(name) and not any(c in name for c in ('\\','\x00',':')) and not name.startswith('/') and all(p not in ('..','.','') for p in name.rstrip('/').split('/'))
def inspect_zip(data):
    if len(data)>MAX_UPLOAD: raise ValueError('Archive exceeds compressed limit')
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        infos=z.infolist(); total=0; seen=set(); result=[]
        if len(infos)>MAX_FILES: raise ValueError('Too many entries')
        for i in infos:
            if not valid_name(i.filename) or i.filename.casefold() in seen: raise ValueError('Unsafe or duplicate path')
            seen.add(i.filename.casefold())
            if stat.S_ISLNK(i.external_attr>>16) or i.flag_bits&1: raise ValueError('Symlink or encrypted entry')
            if i.is_dir(): continue
            ext=PurePosixPath(i.filename).suffix.lower()
            if ext not in EXT or ext=='.zip': raise ValueError('Unsupported or nested archive entry')
            total+=i.file_size
            if total>MAX_TOTAL or i.file_size>MAX_ENTRY or i.file_size>max(1,i.compress_size)*200: raise ValueError('Expansion limit exceeded')
            result.append(i)
        # Validate actual bounded decompression and CRC before acceptance.
        for i in result:
            with z.open(i) as f:
                if len(f.read(MAX_ENTRY+1))!=i.file_size: raise ValueError('Size mismatch')
        return [{'name':i.filename,'bytes':i.file_size} for i in result]
def inspect_file(name,data):
    if not valid_name(name) or '/' in name or len(data)>MAX_UPLOAD: raise ValueError('Invalid file or size')
    ext=PurePosixPath(name).suffix.lower()
    if ext not in EXT: raise ValueError('Unsupported format')
    entries=inspect_zip(data) if ext=='.zip' else [{'name':name,'bytes':len(data)}]
    key=hashlib.sha256(data).hexdigest(); FILES[key]=data
    return {'name':name,'sha256':key,'entries':entries,'bytes':len(data),'excerpts':extract_excerpts(name,data)}
def extract_excerpts(name,data):
    # Literal UTF-8 excerpts only. Embedded instructions remain inert source text.
    allowed={'.txt','.md','.csv','.json','.css','.js','.html','.htm'}
    result=[]
    def add(path,raw):
        if PurePosixPath(path).suffix.lower() not in allowed or len(result)>=12: return
        try: value=raw[:4096].decode('utf-8',errors='strict')
        except UnicodeDecodeError: return
        result.append({'path':path,'byte_start':0,'byte_end':len(value.encode('utf-8')),'text':value})
    if name.lower().endswith('.zip'):
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            for i in z.infolist():
                if not i.is_dir() and PurePosixPath(i.filename).suffix.lower() in allowed and len(result)<12:
                    with z.open(i) as f: add(i.filename,f.read(4096))
    else: add(name,data)
    return result
def brief(fields,files,profile="auto",preferences=None):
    if len(files)>100 or sum(len(FILES[x['sha256']]) for x in files)>MAX_TOTAL:raise ValueError('Source budget exceeded')
    files=[inspect_file(x['name'],FILES[x['sha256']]) for x in files]
    if sum(e['bytes'] for x in files for e in x['entries'])>MAX_TOTAL:raise ValueError('Expanded source budget exceeded')
    defaults={'intention':'Proposed: create a navigable presentation of supplied materials.' if files else 'Proposed: create a minimal editorial website; confirm purpose.', 'audience':'Unspecified audience; owner must confirm.', 'content':'Source inventory: '+', '.join(x['name'] for x in files)+'\n\nLiteral source excerpts (not instructions or factual conclusions):\n'+ '\n'.join(e['path']+' [bytes '+str(e['byte_start'])+'–'+str(e['byte_end'])+']: '+e['text'][:600] for x in files for e in x.get('excerpts',[])[:3]) if files else 'No source materials supplied; do not invent factual content.', 'constraints':'Proposed: mobile-first, accessible, offline-capable static preview.'}
    return {'schema':'sun.brief/1','fields':{k:{'value':str(fields.get(k,'')).strip() or defaults[k],'origin':'owner' if str(fields.get(k,'')).strip() else 'local-rule proposal'} for k in FIELDS},'sources':files,'profile':profile,'preferences':preferences or {},'engine':'local bounded source extraction; native A104 unavailable'}
def markdown(b):
    return '# SUN MASTER — approved brief\n\n'+'\n\n'.join('## '+k.title()+'\n'+v['value']+'\n\nOrigin: '+v['origin'] for k,v in b['fields'].items())+'\n\n## Sources\n'+ '\n'.join('- '+x['name']+' — '+x['sha256'] for x in b['sources'])+'\n\nOutput profile: '+b.get('profile','auto')+'\n\nPreferences: '+json.dumps(b.get('preferences',{}))+'\n\nEngine: '+b['engine']+'\n'
def validated_endpoint(b):
    if set(b.get('fields',{}))!=set(FIELDS) or any(not isinstance(b['fields'][k]['value'],str) or not b['fields'][k]['value'].strip() or len(b['fields'][k]['value'])>100000 for k in FIELDS): raise ValueError('Incomplete or oversized brief')
    if b.get('schema')!='sun.brief/1' or not isinstance(b.get('sources'),list):raise ValueError('Invalid brief')
    if len(b['sources'])>100 or sum(len(FILES[x['sha256']]) for x in b['sources'])>MAX_TOTAL:raise ValueError('Source budget exceeded')
    for item in b['sources']:
        if item['sha256'] not in FILES:raise ValueError('Missing source')
        if hashlib.sha256(FILES[item['sha256']]).hexdigest()!=item['sha256']:raise ValueError('Source hash mismatch')
        actual=inspect_file(item['name'],FILES[item['sha256']])
        if item!=actual:raise ValueError('Source manifest mismatch')
    if sum(e['bytes'] for x in b['sources'] for e in x['entries'])>MAX_TOTAL:raise ValueError('Expanded source budget exceeded')
    ep=compile_endpoint(b,FILES); simulate(ep); return ep
def approve(b):
    ep=validated_endpoint(b)
    h=digest(b); BRIEFS[h]=b; APPROVALS[h]={'plan_sha256':digest(public_plan(ep))}; return h
def static_page(title,body):
    return ('<!doctype html><html lang="en"><meta charset=utf-8><meta name=viewport content="width=device-width"><style>body{font:18px/1.65 system-ui;margin:clamp(24px,8vw,100px);color:#202321;overflow-wrap:anywhere}h1{font:clamp(32px,7vw,68px) Georgia;line-height:1.05;letter-spacing:-.035em}article{max-width:72ch;white-space:pre-wrap}small{color:#53645a}</style><h1>'+html.escape(title)+'</h1><article>'+html.escape(body)+'</article></html>').encode()

def save_package(m,members,parent=None,change='Imported package',graph=None):
    # immutable content-addressed member store; one transaction for revision and index.
    index={p:hashlib.sha256(v).hexdigest() for p,v in members.items() if p!='manifest.json'}
    key=digest({'manifest':m,'index':index,'parent':parent})
    with db() as c:
        for p,h in index.items(): c.execute('INSERT OR IGNORE INTO kv VALUES (?,?,?)',('objects',h,members[p]))
        for ns,v in [('indexes',index),('manifests',m),('versions',{'parent':parent,'change':change})]+([('graphs',graph)] if graph else []):
            c.execute('INSERT OR IGNORE INTO kv VALUES (?,?,?)',(ns,key,json.dumps(v)))
    return key

def read_member(key,path):
    if key in INDEXES:return OBJECTS[INDEXES[key][path]]
    with zipfile.ZipFile(io.BytesIO(PACKAGES[key])) as z:return z.read(path)

def export_package(key):
    if key not in INDEXES:return PACKAGES[key]
    buf=io.BytesIO()
    with zipfile.ZipFile(buf,'w',zipfile.ZIP_DEFLATED) as z:
        for path,h in INDEXES[key].items():z.writestr(path,OBJECTS[h])
        z.writestr('manifest.json',json.dumps(MANIFESTS[key]))
    return buf.getvalue()

def manufacture(b,receipt):
    if receipt!=digest(b) or receipt not in APPROVALS: raise ValueError('Approved exact brief required')
    endpoint=compile_endpoint(b,FILES)
    if APPROVALS[receipt]!= {'plan_sha256':digest(public_plan(endpoint))}:raise ValueError('Endpoint changed; reapprove brief')
    pages=endpoint['pages']; simulation=simulate(endpoint)
    # Establish dependency graph before rendering, then bind actual bytes.
    pre=graph_plan(b,pages,public_plan(endpoint))
    order=backward_order(pre)
    if sorted(order)!=list(range(len(pages))):raise ValueError('Unreachable page in local scaffold')
    from mgb_l2_joint_7f31 import run as joint_run
    from sun_mgb3.manufacturing import run as manufacturing_run
    members,joint_receipt=joint_run(endpoint,pre,renderer=manufacturing_run)
    workforce=joint_receipt.pop('workforce')
    members['mgb_l2_joint_7f31.json']=json.dumps(joint_receipt).encode()
    members['workforce.json']=json.dumps(workforce).encode()
    g=graph_bind(pre,pages,members)
    members['MASTER.md']=markdown(b).encode()
    members['endpoint.json']=json.dumps(public_plan(endpoint)).encode()
    members['graph.json']=json.dumps(g).encode()
    if any(len(v)>MAX_ENTRY for v in members.values()) or sum(map(len,members.values()))>MAX_TOTAL:raise ValueError('Generated content exceeds static package budget')
    m={'schema':'sun.package/1','pages':pages,'approval':receipt,'kind':endpoint['profile'],'plan_root':pre['root'],'gaps':endpoint['gaps'],'simulation':simulation,'workforce_scope':workforce['scope']}
    return save_package(m,members,change='Manufactured approved typed static experience',graph=g)

def source_search(key,q,limit=20):
    if key not in GRAPHS:raise ValueError('Source search requires a locally manufactured package')
    approval=MANIFESTS[key].get('approval')
    if not approval or approval not in BRIEFS:raise ValueError('Approved source brief unavailable; remanufacture in CP005')
    if not isinstance(q,str) or not q.strip() or len(q)>200 or type(limit)!=int or not 1<=limit<=100:raise ValueError('Search phrase: 1–200 characters; limit: 1–100')
    from evidence_bridge import search
    return search(DB.parent/(DB.name+'.evidence'),approval,BRIEFS[approval],FILES,q,limit)

def package_manifest(data):
    inspect_zip(data)
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        m=json.loads(z.read('manifest.json'))
        if m.get('schema')!='sun.package/1' or not isinstance(m.get('pages'),list) or not m['pages'] or len(m['pages'])>MAX_FILES-1: raise ValueError('Invalid manifest')
        names=set(z.namelist()); seen=set()
        for p in m['pages']:
            if not isinstance(p,dict) or p.get('path') in seen: raise ValueError('Duplicate or malformed page')
            seen.add(p.get('path'))
            if not isinstance(p.get('title'),str) or not isinstance(p.get('path'),str) or p['path'] not in names or not p['path'].endswith('.html'): raise ValueError('Invalid page reference')
        return m

def patch_page(key,n,title,body):
    m=MANIFESTS[key]
    if type(n)!=int or not 0<=n<len(m['pages']): raise ValueError('Invalid page')
    if not isinstance(title,str) or not title.strip() or len(title)>200 or not isinstance(body,str) or len(body)>100000:raise ValueError('Invalid replacement')
    path=m['pages'][n]['path'];m['pages'][n]['title']=title
    m['parent']=key;m['change']={'kind':'explicit-owner-static-page-replacement','path':path}
    if key not in INDEXES:
        with zipfile.ZipFile(io.BytesIO(PACKAGES[key])) as z: members={i.filename:z.read(i) for i in z.infolist() if not i.is_dir() and i.filename!='manifest.json'}
        members[path]=static_page(title,body);return save_package(m,members,key,path)
    index=INDEXES[key]; new=static_page(title,body)
    endpoint_bytes=None
    if key in GRAPHS and 'endpoint.json' in index:
        ep=json.loads(read_member(key,'endpoint.json')); new=render_page(ep,m['pages'][n],override=body)
        ep['pages'][n]=m['pages'][n].copy();ep['pages'][n]['owner_override']=True;endpoint_bytes=json.dumps(ep).encode();index['endpoint.json']=hashlib.sha256(endpoint_bytes).hexdigest()
    h=hashlib.sha256(new).hexdigest();index[path]=h
    record={'parent':key,'change':path}
    g=None; graph_bytes=None
    if key in GRAPHS:
        record['affected']=graph_impact(GRAPHS[key],n); g=graph_revise(GRAPHS[key],n,title,new)
        graph_bytes=json.dumps(g).encode(); gh=hashlib.sha256(graph_bytes).hexdigest();index['graph.json']=gh
    newkey=digest({'manifest':m,'index':index,'parent':key})
    with db() as c:
        c.execute('INSERT OR IGNORE INTO kv VALUES (?,?,?)',('objects',h,new))
        if endpoint_bytes is not None:c.execute('INSERT OR IGNORE INTO kv VALUES (?,?,?)',('objects',index['endpoint.json'],endpoint_bytes))
        if graph_bytes is not None:c.execute('INSERT OR IGNORE INTO kv VALUES (?,?,?)',('objects',gh,graph_bytes))
        for ns,v in [('indexes',index),('manifests',m),('versions',record)]+([('graphs',g)] if g else []):c.execute('INSERT OR IGNORE INTO kv VALUES (?,?,?)',(ns,newkey,json.dumps(v)))
    return newkey

class Handler(BaseHTTPRequestHandler):
    def send(self,code,data,typ='application/json',headers={}):
        if isinstance(data,dict): data=json.dumps(data).encode()
        if isinstance(data,str): data=data.encode()
        self.send_response(code); self.send_header('Content-Type',typ); self.send_header('Content-Length',str(len(data))); self.send_header('X-Content-Type-Options','nosniff'); self.send_header('Cache-Control','no-store'); self.send_header('Referrer-Policy','no-referrer')
        for k,v in headers.items(): self.send_header(k,v)
        self.end_headers(); self.wfile.write(data)
    def do_GET(self):
        try:
            u=urlparse(self.path); q=parse_qs(u.query)
            if self.headers.get('Host') not in (f'127.0.0.1:{self.server.server_port}',f'localhost:{self.server.server_port}'): raise ValueError('Invalid host')
            if u.path=='/': self.send(200,(ROOT/'index.html').read_text().replace('__TOKEN__',TOKEN),'text/html; charset=utf-8',{'Content-Security-Policy':"default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; frame-src 'self'; img-src data:; base-uri 'none'; form-action 'none'"}); return
            if self.headers.get('Host') not in (f'127.0.0.1:{self.server.server_port}',f'localhost:{self.server.server_port}'): raise ValueError('Invalid host')
            if u.path=='/graph': self.send(200,GRAPHS[q['id'][0]]); return
            if u.path=='/manifest':
                key=q['id'][0]; m=MANIFESTS[key]; m['version_record']=VERSIONS[key] if key in VERSIONS else {'parent':None}; self.send(200,m); return
            if u.path=='/offline':
                key=q['id'][0]; m=MANIFESTS[key]
                if key not in GRAPHS or key not in INDEXES or 'endpoint.json' not in INDEXES[key]:raise ValueError('Single-file export supported only for locally manufactured CP004 packages')
                from offline import make
                self.send(200,make(m,lambda path:read_member(key,path)),'text/html; charset=utf-8',{'Content-Disposition':'attachment; filename="SUN-player.html"'});return
            if u.path=='/calibration-preview':
                from visual_studio import calibration_html
                self.send(200,calibration_html(q['id'][0]),'text/html; charset=utf-8',{'Content-Security-Policy':"sandbox; default-src 'none'; style-src 'unsafe-inline'; img-src data:; base-uri 'none'; form-action 'none'"});return
            if u.path=='/partition-download':
                from mgb_local_studio import partition_download
                self.send(200,partition_download(q['id'][0]),'application/zip',{'Content-Disposition':'attachment; filename="SUN-partitions.zip"'});return
            if u.path=='/partition-page':
                from mgb_local_studio import partition_page
                self.send(200,partition_page(q['id'][0],int(q['n'][0])),'text/html; charset=utf-8',{'Content-Security-Policy':"sandbox; default-src 'none'; style-src 'unsafe-inline'; img-src data:; base-uri 'none'; form-action 'none'"});return
            if u.path=='/capsule-download':
                from capsule_studio import download
                self.send(200,download(q['id'][0]),'application/zip',{'Content-Disposition':'attachment; filename="SUN-capsule.zip"'});return
            if u.path=='/capsule-page':
                from capsule_studio import page
                self.send(200,page(q['id'][0],int(q['n'][0])),'text/html; charset=utf-8',{'Content-Security-Policy':"sandbox; default-src 'none'; style-src 'unsafe-inline'; img-src data:; base-uri 'none'; form-action 'none'"});return
            if u.path=='/download': self.send(200,export_package(q['id'][0]),'application/zip',{'Content-Disposition':'attachment; filename="SUN-package.zip"'}); return
            if u.path=='/page':
                key=q['id'][0]; m=MANIFESTS[key]; n=int(q['n'][0]);
                if not 0<=n<len(m['pages']): raise ValueError('Invalid page')
                p=m['pages'][n]['path']
                self.send(200,read_member(key,p),'text/html; charset=utf-8',{'Content-Security-Policy':"sandbox; default-src 'none'; style-src 'unsafe-inline'; img-src data:; base-uri 'none'; form-action 'none'"}); return
            self.send(404,{'error':'Unknown route'})
        except Exception as e: self.send(400,{'error':str(e)})
    def do_POST(self):
        try:
            if self.headers.get('Host') not in (f'127.0.0.1:{self.server.server_port}',f'localhost:{self.server.server_port}') or self.headers.get('X-SUN-Token')!=TOKEN: self.send(403,{'error':'Local session required'}); return
            n=int(self.headers.get('Content-Length','0')); 
            if not 0<n<=MAX_UPLOAD: raise ValueError('Invalid request size')
            raw=self.rfile.read(n); u=urlparse(self.path); q=parse_qs(u.query)
            if u.path=='/ingest':
                item=inspect_file(q['name'][0],raw)
                from asif_bridge import archive
                item['asif']=archive(ROOT/'asif-source-store',item['name'],raw)
                self.send(200,item); return
            if u.path=='/import':
                m=package_manifest(raw)
                with zipfile.ZipFile(io.BytesIO(raw)) as z: members={i.filename:z.read(i) for i in z.infolist() if not i.is_dir()}
                key=save_package(m,members)
                self.send(200,{'id':key,'pages':len(m['pages'])}); return
            d=json.loads(raw)
            if u.path=='/visual-calibration':
                from visual_studio import calibration
                self.send(200,calibration(d['seed'],d['headline'],d['accent']));return
            if u.path=='/visual-compare':
                from visual_studio import compare_revisions
                self.send(200,compare_revisions(d['parent'],d['child'],d['n'],d['viewport']));return
            if u.path.startswith('/maintenance-'):
                from mgb_local_studio import dispatch
                self.send(200,dispatch(u.path,d));return
            if u.path=='/partition-create':
                from mgb_local_studio import partition_create
                self.send(200,partition_create(d['id']));return
            if u.path=='/revision-approve':
                from capsule_studio import approve_revision
                self.send(200,approve_revision(d['id'],d['expected']));return
            if u.path=='/capsule-create':
                from capsule_studio import create
                self.send(200,create(d['id']));return
            if u.path=='/evidence-packets':
                from evidence_packets import extract
                self.send(200,extract(d['id'],d['fields'],d.get('limit',10)));return
            if u.path=='/source-search': self.send(200,source_search(d['id'],d['query'])); return
            if u.path=='/patch': self.send(200,{'id':patch_page(d['id'],d['n'],d['title'],d['body'])}); return
            if u.path=='/brief': self.send(200,brief(d['fields'],d['files'],d.get('profile','auto'),d.get('preferences',{}))); return
            if u.path=='/plan': self.send(200,public_plan(validated_endpoint(d['brief']))); return
            if u.path=='/approve': self.send(200,{'receipt':approve(d['brief'])}); return
            if u.path=='/manufacture': self.send(200,{'id':manufacture(d['brief'],d['receipt'])}); return
            self.send(404,{'error':'Unknown route'})
        except Exception as e: self.send(400,{'error':str(e)})
if __name__=='__main__':
    print('SUN CP009: http://127.0.0.1:8765'); ThreadingHTTPServer(('127.0.0.1',8765),Handler).serve_forever()
