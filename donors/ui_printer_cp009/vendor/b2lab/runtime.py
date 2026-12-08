"""B2 TinyLinux benchmark controller backed by canonical .ASIF CP064.

The byte store is authoritative; catalog entries are derived evidence only.
Untrusted imported source is never auto-executed.
"""
import argparse
import hashlib
import json
import os
import sys
import sqlite3
from pathlib import Path

from asifdb.paged import PagedObjects
from federation.store import Store
from b2lab.virtual import VirtualSpace
from b2lab.retrieve import EvidenceSearch

CHUNK = 65536
TEXT = {'.md','.txt','.py','.js','.ts','.tsx','.java','.kt','.dart','.json','.yml','.yaml','.toml','.csv','.sh','.c','.h','.cpp','.rs','.go','.html','.css'}

def cj(o): return json.dumps(o,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()
def dt():
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).isoformat()
def ident(text): return hashlib.sha256(text.encode()).hexdigest()[:24]

def digest_file(path):
    h=hashlib.sha256();n=0
    with open(path,'rb') as source:
        while part:=source.read(CHUNK):
            h.update(part);n+=len(part)
    return h.hexdigest(),n

def digest_text(path):
    import re
    gap = re.compile(r'\b(?:TODO|FIXME|TBD|PENDING|BLOCKED)\b|\[ \]', re.I)
    if path.suffix.lower() not in TEXT or path.stat().st_size>2_000_000:
        return {'kind':'binary_or_large','candidate_gaps':[]}
    try: data=path.read_text(encoding='utf-8')
    except (UnicodeDecodeError,OSError): return {'kind':'binary','candidate_gaps':[]}
    hints=[];headings=[]
    for line_no,line in enumerate(data.splitlines(),1):
        if line.lstrip().startswith('# ') and len(headings)<16: headings.append(line.lstrip('# ').strip()[:120])
        if gap.search(line) and len(hints)<60:
            hints.append({'line':line_no,'hint':line.strip()[:160],'state':'inferred_not_verified'})
    return {'kind':'text','chars':len(data),'lines':len(data.splitlines()),
            'words':len(re.findall(r'\w+',data)),'headings':headings,'candidate_gaps':hints,
            'autocorrect':'derived suggestion only; original bytes remain exact'}

class Lab:
    def __init__(self,root,node='tinylinux'):
        self.root=Path(root);self.store=Store(self.root/'asif',node);self.obj=PagedObjects(self.store)
        self.virtual=VirtualSpace(self.store,self.obj)
    def close(self): self.store.close()
    def latest(self,key):
        try: return json.loads(self.store.read(key)[1])
        except KeyError: return None
    def keys(self,prefix):
        return [r[0] for r in self.store.db.execute('SELECT DISTINCT obj FROM events WHERE obj LIKE ? ORDER BY obj',(prefix+'%',))]
    def ingest(self,path,project,relative=None,source='local',expected=None,benchmark=True):
        path=Path(path)
        if not path.is_file() or path.is_symlink(): raise ValueError('regular, non-symlink source required')
        sha,size=digest_file(path)
        if expected and sha.lower()!=expected.lower(): raise ValueError('source hash mismatch')
        logical='b2/source/'+sha
        try:
            existing=self.obj.get_manifest(logical)['manifest']
            if existing['size']!=size or existing['meta'].get('sha256')!=sha: raise ValueError('ASIF identity collision')
        except KeyError: self.obj.create_file(logical,path,meta={'sha256':sha,'type':'exact-source'})
        virtual=self.virtual.place_source(logical,size)
        relative=relative or path.name
        key='b2:item:'+ident(project+'\0'+relative)
        prior=self.latest(key)
        entry={'project':project,'path':relative,'source':source,'logical_id':logical,'sha256':sha,
               'size':size,'virtual':virtual,'text':digest_text(path),'updated_utc':dt(),'state':'bytes_in_asif'}
        changed=prior is None or prior['sha256']!=sha
        if changed: self.store.write(key,cj(entry))
        bench=self.bench(logical,project,relative) if benchmark else None
        return {'project':project,'path':relative,'logical_id':logical,'sha256':sha,
                'bytes_stored':size,'virtual':virtual,'new_version':changed,'benchmark':bench}
    def ingest_tree(self,base,project,benchmark=True):
        base=Path(base).resolve()
        if not base.is_dir(): raise ValueError('directory required')
        receipts=[]
        for directory,dirs,files in os.walk(base):
            dirs[:]=sorted(d for d in dirs if not d.startswith('.'))
            for name in sorted(files):
                path=Path(directory)/name
                if path.is_symlink() or self.root.resolve() in path.resolve().parents: continue
                receipts.append(self.ingest(path,project,str(path.relative_to(base)),'local_tree',benchmark=benchmark))
        return receipts
    def stream(self,src,project,name,expected=None,size=None):
        import tempfile
        (self.root/'spool').mkdir(parents=True,exist_ok=True)
        fd,temp=tempfile.mkstemp(dir=self.root/'spool',prefix='incoming-')
        h=hashlib.sha256();length=0
        try:
            with os.fdopen(fd,'wb') as dst:
                while data:=src.read(CHUNK):
                    if len(data)>CHUNK: raise ValueError('unbounded reader')
                    dst.write(data);h.update(data);length+=len(data)
                dst.flush();os.fsync(dst.fileno())
            if size is not None and length!=size: raise ValueError('transfer length mismatch')
            if expected and h.hexdigest()!=expected.lower(): raise ValueError('transfer hash mismatch')
            return self.ingest(temp,project,name,'authenticated-stream',expected=h.hexdigest())
        finally:
            if os.path.exists(temp): os.unlink(temp)
    def verify(self,logical):
        m=self.obj.get_manifest(logical)['manifest']; h=hashlib.sha256();offset=0
        while offset<m['size']:
            raw=self.obj.read_range(logical,offset,min(CHUNK,m['size']-offset))
            h.update(raw);offset+=len(raw)
        expected=m.get('meta',{}).get('sha256')
        if not expected: raise ValueError('source identity missing')
        return {'logical_id':logical,'sha256':h.hexdigest(),'expected_sha256':expected,
                'bytes':offset,'exact':h.hexdigest()==expected}
    def bench(self,logical,project,name,repeats=3):
        import statistics
        import time
        if not 1<=repeats<=20: raise ValueError('repeats must be 1..20')
        latencies=[];digests=[];verified=[]
        for unused in range(repeats):
            start=time.perf_counter_ns();v=self.verify(logical)
            latencies.append(time.perf_counter_ns()-start)
            digests.append(v['sha256']);verified.append(v['exact'])
        result={'project':project,'path':name,'logical_id':logical,'test':'ASIF_EXACT_RANGE_REPLAY',
                'repeats':repeats,'latency_ns':latencies,'median_latency_ns':int(statistics.median(latencies)),
                'input_bytes':v['bytes'],'sha256':v['sha256'],'recorded_utc':dt(),
                'environment':{'python':sys.version.split()[0],'platform':sys.platform},
                'verifiers':{'source_identity':all(verified),
                             'all_roundtrips':len(latencies)==repeats,
                             'independent_repeat_digests':len(set(digests))==1}}
        self.store.write('b2:bench:'+ident(project+'\0'+name+'\0'+logical),cj(result))
        return result
    def task(self,project,task_id,difficulty,status,minutes=None,evidence=None,description=''):
        if not .1<=difficulty<=1000: raise ValueError('difficulty outside 0.1..1000')
        if status not in ('planned','in_progress','blocked','claimed_done','verified_done'): raise ValueError('unknown task status')
        if minutes is not None and minutes<0: raise ValueError('negative effort')
        if status=='verified_done' and (not evidence or not self.verify(evidence)['exact']):
            raise ValueError('completion requires verified .ASIF source evidence')
        item={'project':project,'id':task_id,'difficulty':difficulty,'status':status,
              'actual_minutes':minutes,'evidence':evidence,'description':description,'updated_utc':dt()}
        self.store.write('b2:task:'+ident(project+'\0'+task_id),cj(item))
        return item
    def catalog(self):
        import statistics
        projects={}
        for prefix,field in [('b2:item:','sources'),('b2:task:','tasks'),('b2:bench:','benchmarks')]:
            for key in self.keys(prefix):
                item=self.latest(key)
                if item:
                    p=projects.setdefault(item['project'],{'sources':[],'tasks':[],'benchmarks':[]})
                    p[field].append(item)
        out=[]
        for project,p in sorted(projects.items()):
            tasks=p['tasks'];total=sum(t['difficulty'] for t in tasks)
            done=sum(t['difficulty'] for t in tasks if t['status']=='verified_done');left=total-done
            durations=[t['actual_minutes']/t['difficulty'] for t in tasks if t['status']=='verified_done' and t['actual_minutes'] is not None]
            rate=statistics.median(durations) if durations else None
            gaps=[{'path':s['path'],**g} for s in p['sources'] for g in s['text']['candidate_gaps']]
            out.append({'project':project,'files':len(p['sources']),
                'source_bytes_stored':sum(s['size'] for s in p['sources']),
                'benchmark_receipts':len(p['benchmarks']),
                'verified_benchmarks':sum(all(b['verifiers'].values()) for b in p['benchmarks']),
                'difficulty_done':round(done,2),'difficulty_remaining_known':round(left,2),
                'known_scope_percent':round(done/total*100,2) if total else None,
                'observed_minutes':sum(t['actual_minutes'] or 0 for t in tasks if t['status']=='verified_done'),
                'eta_minutes':round(left*rate,2) if rate is not None else None,
                'eta_range_minutes':([round(left*rate*.7,2),round(left*rate*1.5,2)] if rate is not None and len(durations)>=3 else None),
                'eta_sample_count':len(durations),'inferred_gaps':gaps[:100],
                'scope_warning':'Known-scope completion only; inferred gaps are not proven missing or done.'})
        return {'generated_utc':dt(),'storage':'real ASIF CP064 blobs',
                'virtual_space':self.virtual.stats(),'projects':out}
    def export(self,logical,dest):
        expected=self.obj.get_manifest(logical)['manifest'].get('meta',{}).get('sha256')
        if not expected: raise ValueError('not a verified source object')
        return self.obj.materialize(logical,dest,expected_sha=expected)

DASH='''<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>B2 Live Catalog</title>
<style>body{font:16px system-ui;background:#10192a;color:#e8f0f8;max-width:960px;margin:auto;padding:20px}.card{background:#1b2a40;padding:18px;border-radius:12px;margin:14px 0}.track{background:#42526b;height:12px;border-radius:8px}.fill{background:#46d5ae;height:100%;border-radius:8px}small{color:#9fb4cb}</style>
<h1>B2 Live Catalog</h1><section class="card"><label for="q">Source evidence search</label> <input id="q" maxlength="200" placeholder="Exact phrase" style="padding:10px;border-radius:8px"/><button id="go">Search</button><div id="found"></div></section><small>Real .ASIF source bytes • verified replay • inferred gaps clearly marked • refreshes every 10s</small><div id="cards"></div>
<script>async function refresh(){try{let a=await(await fetch('/api/catalog',{cache:'no-store'})).json();let root=document.querySelector('#cards');root.replaceChildren();for(let p of a.projects){let s=document.createElement('section');s.className='card';let h=document.createElement('h2');h.textContent=p.project;s.append(h);for(let v of [`Stored: ${p.files} files / ${p.source_bytes_stored} bytes`,`Exact replay receipts: ${p.verified_benchmarks}/${p.benchmark_receipts}`,`Known difficulty done: ${p.difficulty_done}; remaining: ${p.difficulty_remaining_known}`,`Known-scope progress: ${p.known_scope_percent===null?'unknown':p.known_scope_percent+'%'}`,`Observed work: ${p.observed_minutes} min; remaining ETA: ${p.eta_minutes===null?'unknown':p.eta_minutes+' min'}`,`Inferred gap clues (not confirmed): ${p.inferred_gaps.length}`]){let line=document.createElement('p');line.textContent=v;s.append(line)}let t=document.createElement('div');t.className='track';let f=document.createElement('div');f.className='fill';f.style.width=(p.known_scope_percent||0)+'%';t.append(f);s.append(t);root.append(s)}if(!a.projects.length)root.textContent='No sources imported yet.'}catch(e){document.querySelector('#cards').textContent=e.message}}refresh();setInterval(refresh,10000);document.querySelector('#go').addEventListener('click',async()=>{let found=document.querySelector('#found');found.replaceChildren();try{let q=document.querySelector('#q').value;let data=await(await fetch('/api/search?q='+encodeURIComponent(q))).json();for(let x of data.results){let d=document.createElement('p');d.textContent=x.project+' / '+x.path+':'+x.line+' — '+x.text;found.append(d)}if(!data.results.length)found.textContent='No verified match';}catch(err){found.textContent='Search error: '+err.message}})</script></html>'''

def serve(lab,host,port):
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    if host not in ('localhost','127.0.0.1','::1'): raise ValueError('unauthenticated HTTP is loopback-only')
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path=='/api/catalog': body,mime=cj(lab.catalog()),'application/json'
            elif self.path.startswith('/api/search?'):
                from urllib.parse import parse_qs,urlsplit
                q=parse_qs(urlsplit(self.path).query).get('q',[''])[0]
                try:
                    idx=EvidenceSearch(lab)
                    try: body=cj(idx.query(q))
                    finally:idx.close()
                    mime='application/json'
                except (ValueError,sqlite3.Error) as error:
                    self.send_error(400,str(error));return
            elif self.path=='/':body,mime=DASH.encode(),'text/html; charset=utf-8'
            else:self.send_error(404);return
            self.send_response(200);self.send_header('Content-Type',mime)
            self.send_header('Cache-Control','no-store');self.send_header('Content-Length',str(len(body)))
            self.end_headers();self.wfile.write(body)
    server=ThreadingHTTPServer((host,port),Handler)
    print(json.dumps({'catalog_url':f'http://{host}:{port}/','scope':'loopback-only'}),flush=True)
    try:server.serve_forever()
    finally:server.server_close()

def main(argv=None):
    ap=argparse.ArgumentParser(description='B2 TinyLinux .ASIF source store and benchmark')
    ap.add_argument('--store',default=os.environ.get('B2_STORE','./b2-store'))
    ap.add_argument('--node',default='tinylinux')
    sub=ap.add_subparsers(dest='command',required=True)
    a=sub.add_parser('ingest');a.add_argument('path');a.add_argument('--project',required=True);a.add_argument('--no-benchmark',action='store_true')
    a=sub.add_parser('stream');a.add_argument('--project',required=True);a.add_argument('--name',required=True)
    a.add_argument('--url',help='connector-authorized temporary HTTPS URL (never saved)');a.add_argument('--sha256');a.add_argument('--size',type=int)
    a=sub.add_parser('bench');a.add_argument('logical_id');a.add_argument('--project',required=True);a.add_argument('--name',required=True);a.add_argument('--repeats',type=int,default=3)
    a=sub.add_parser('task');a.add_argument('--project',required=True);a.add_argument('--id',required=True)
    a.add_argument('--difficulty',required=True,type=float);a.add_argument('--status',required=True)
    a.add_argument('--minutes',type=float);a.add_argument('--evidence');a.add_argument('--description',default='')
    sub.add_parser('catalog')
    a=sub.add_parser('search');a.add_argument('query');a.add_argument('--project');a.add_argument('--limit',type=int,default=20)
    sub.add_parser('reindex')
    a=sub.add_parser('verify');a.add_argument('logical_id')
    a=sub.add_parser('export');a.add_argument('logical_id');a.add_argument('destination')
    a=sub.add_parser('serve');a.add_argument('--host',default='127.0.0.1');a.add_argument('--port',default=8765,type=int)
    a=sub.add_parser('virtual-map');a.add_argument('--start',required=True,type=int);a.add_argument('--length',required=True,type=int)
    a.add_argument('--kind',required=True,choices=['FILL','SEQ','REF','XOR'])
    a.add_argument('--value',type=int);a.add_argument('--step',type=int)
    a.add_argument('--source');a.add_argument('--source-offset',type=int,default=0)
    a.add_argument('--patch');a.add_argument('--patch-offset',type=int,default=0)
    a.add_argument('--expected-epoch',type=int)
    a=sub.add_parser('virtual-read');a.add_argument('--start',required=True,type=int);a.add_argument('--length',required=True,type=int)
    a.add_argument('--expected-sha256')
    sub.add_parser('virtual-stats')
    opts=ap.parse_args(argv);lab=Lab(opts.store,opts.node)
    try:
        if opts.command=='ingest':
            p=Path(opts.path);answer=lab.ingest_tree(p,opts.project,not opts.no_benchmark) if p.is_dir() else lab.ingest(p,opts.project,benchmark=not opts.no_benchmark)
        elif opts.command=='stream':
            if opts.url:
                from urllib.request import Request, urlopen
                if not opts.url.startswith('https://'):raise ValueError('HTTPS required')
                with urlopen(Request(opts.url,headers={'User-Agent':'B2BenchLab/0.1'}),timeout=60) as source:
                    answer=lab.stream(source,opts.project,opts.name,opts.sha256,opts.size)
            else:answer=lab.stream(sys.stdin.buffer,opts.project,opts.name,opts.sha256,opts.size)
        elif opts.command=='bench':answer=lab.bench(opts.logical_id,opts.project,opts.name,opts.repeats)
        elif opts.command=='task':answer=lab.task(opts.project,opts.id,opts.difficulty,opts.status,opts.minutes,opts.evidence,opts.description)
        elif opts.command=='catalog':answer=lab.catalog()
        elif opts.command in ('search','reindex'):
            idx=EvidenceSearch(lab)
            try: answer=idx.sync() if opts.command=='reindex' else idx.query(opts.query,limit=opts.limit,project=opts.project)
            finally: idx.close()
        elif opts.command=='verify':answer=lab.verify(opts.logical_id)
        elif opts.command=='export':answer=lab.export(opts.logical_id,opts.destination)
        elif opts.command=='virtual-map':
            answer=lab.virtual.map(opts.start,opts.length,opts.kind,value=opts.value,step=opts.step,
                                   source=opts.source,source_offset=opts.source_offset,
                                   patch=opts.patch,patch_offset=opts.patch_offset,
                                   expected_epoch=opts.expected_epoch)
        elif opts.command=='virtual-read':
            answer=lab.virtual.receipt(opts.start,opts.length,opts.expected_sha256)
        elif opts.command=='virtual-stats':answer=lab.virtual.stats()
        else:return serve(lab,opts.host,opts.port)
        print(json.dumps(answer,ensure_ascii=False,indent=2,sort_keys=True))
        return 0
    finally:lab.close()

if __name__=='__main__':raise SystemExit(main())
