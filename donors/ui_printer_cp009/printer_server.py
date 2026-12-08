#!/usr/bin/env python3
"""Additive CP009 UI Printer control plane.
Runs only on loopback. Retains CP007 Ledger and strict compare_ui unmodified.
Optional CP004 LiveLab local catalog proxy; snapshot marked as snapshot not live.
"""
from __future__ import annotations
import argparse, base64, binascii, hashlib, hmac, io, json, os, re, secrets, shutil, subprocess, sys, time, threading
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, urlsplit, parse_qs
from urllib.request import urlopen
from PIL import Image, ImageChops
from train_timecard import Ledger, compare_ui, sha256_file
from asif_bridge import EvidenceVault

HERE=Path(__file__).resolve().parent
MAX_BODY=13*1024*1024
ALLOWED_STAGES=('first_feedback','first_useful_output','final_output','human_verdict')


def json_bytes(x):return json.dumps(x,ensure_ascii=False,sort_keys=True).encode()

def utc():return datetime.now(timezone.utc).isoformat()

class Printer:
    def __init__(self, data_dir:Path, catalog_url:str|None=None, asif_root:Path|None=None):
        self.path=Path(data_dir).resolve();self.path.mkdir(parents=True, exist_ok=True)
        self.images=self.path/'images';self.images.mkdir(exist_ok=True)
        self.receipts=self.path/'receipts';self.receipts.mkdir(exist_ok=True)
        self.ledger=Ledger(self.path/'timecards.sqlite3');self.lock=threading.RLock()
        self.catalog_url=catalog_url
        self.token=secrets.token_urlsafe(32)
        self.vault_mode='SHARED_LIVELAB_ASIF' if asif_root else 'LOCAL_CANONICAL_ASIF'
        self.vault=EvidenceVault(Path(asif_root) if asif_root else self.path/'asif_lab')
    def close(self):self.ledger.close();self.vault.close()
    def list_images(self):
        arr=[]
        for f in sorted(self.images.glob('*.png'),key=lambda z:z.stat().st_mtime,reverse=True):
            arr.append({'name':f.name,'size':f.stat().st_size,'sha256':sha256_file(f),'url':'/api/image/'+f.name})
        return arr[:200]
    def name(self,name):
        if not isinstance(name,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,70}\.png',name):raise ValueError('only named PNG evidence is accepted')
        return self.images/name
    def ingest(self,name,b64):
        try: raw=base64.b64decode(b64,validate=True)
        except (binascii.Error,ValueError):raise ValueError('bad base64')
        if len(raw)>9*1024*1024:raise ValueError('image too large')
        with Image.open(io.BytesIO(raw)) as im:
            if im.format!='PNG' or im.width*im.height>12_000_000 or im.width<1 or im.height<1:raise ValueError('invalid PNG/dimensions')
            im.verify()
        clean=re.sub(r'[^A-Za-z0-9_-]+','_',name.rsplit('.',1)[0])[:45] or 'capture'
        filename=f'{clean}_{int(time.time()*1000)}_{secrets.token_hex(3)}.png'
        target=self.name(filename);target.write_bytes(raw)
        try: stored=self.vault.save(target,'images/'+filename)
        except Exception:
            target.unlink(missing_ok=True)
            raise
        return {'name':filename,'url':'/api/image/'+filename,'sha256':sha256_file(target),
                'bytes':len(raw),'asif':stored}
    def capture(self,url,width,height):
        parts=urlsplit(url)
        if parts.scheme!='http' or parts.hostname not in ('localhost','127.0.0.1','::1') or parts.username or parts.password:raise ValueError('capture limited to local HTTP sites')
        if not (320<=width<=2560 and 320<=height<=1600):raise ValueError('viewport out of bounds')
        chrome=shutil.which('chromium') or shutil.which('chromium-browser') or shutil.which('google-chrome')
        if not chrome:raise RuntimeError('Chromium not installed; use Upload Screenshot instead')
        target=self.name(f'capture_{int(time.time()*1000)}_{secrets.token_hex(3)}.png')
        cmd=[chrome,'--headless=new','--no-sandbox','--disable-gpu','--disable-dev-shm-usage','--hide-scrollbars','--no-first-run','--no-default-browser-check',f'--window-size={width},{height}',f'--screenshot={target}',url]
        try:result=subprocess.run(cmd,capture_output=True,timeout=22,env={**os.environ,'HOME':'/tmp'})
        except subprocess.TimeoutExpired:raise RuntimeError('capture timeout')
        if result.returncode!=0 or not target.exists():raise RuntimeError('Chromium capture failed')
        with Image.open(target) as im:
            if im.size[0]<320:raise RuntimeError('capture invalid')
        try: stored=self.vault.save(target,'images/'+target.name)
        except Exception:
            target.unlink(missing_ok=True)
            raise
        return {'name':target.name,'url':'/api/image/'+target.name,
                'sha256':sha256_file(target),'bytes':target.stat().st_size,
                'viewport_requested':[width,height],'asif':stored}
    def compare(self,ref,obs,tolerance,exclusions):
        p,q=self.name(ref),self.name(obs)
        if not p.is_file() or not q.is_file():raise ValueError('reference and observed images must be uploaded/captured first')
        result=compare_ui(p,q,tolerance,exclusions)
        with Image.open(p) as a,Image.open(q) as b:
            a=a.convert('RGBA'); b=b.convert('RGBA')
            if a.size!=b.size:raise ValueError('viewport mismatch')
            # Strict visual delta output; does not change test result.
            diff=ImageChops.difference(a,b).convert('RGB');overlay=Image.new('RGBA',a.size)
            overlay.paste(a,(0,0))
            pixels=overlay.load();da=a.load();db=b.load();w,h=a.size
            for y in range(h):
                for x in range(w):
                    if any(x0<=x<x1 and y0<=y<y1 for x0,y0,x1,y1 in exclusions):continue
                    if max(abs(u-v) for u,v in zip(da[x,y],db[x,y]))>tolerance:pixels[x,y]=(231,66,84,255)
            out=self.name(f'delta_{int(time.time()*1000)}_{secrets.token_hex(3)}.png');overlay.save(out)
        result.update({'compared_utc':utc(),'reference':ref,'observed':obs,'overlay':out.name,'overlay_url':'/api/image/'+out.name})
        rid=f'compare_{int(time.time()*1000)}_{secrets.token_hex(4)}';receipt=self.receipts/(rid+'.json');receipt.write_bytes(json_bytes(result))
        result['receipt']=rid+'.json'
        result['asif_overlay']=self.vault.save(out,'images/'+out.name)
        result['asif_receipt']=self.vault.save(receipt,'receipts/'+receipt.name)
        return result

    def editor_commit(self,source,b64,note='',auto_compare=True):
        if not isinstance(note,str) or len(note)>1500:raise ValueError('invalid editor note')
        original=self.name(source)
        if not original.is_file():raise ValueError('source image does not exist')
        edited=self.ingest('edited_'+source,b64)
        diff=None
        if auto_compare:
            try:
                diff=self.compare(source,edited['name'],0,[])
            except ValueError as e:
                if 'viewport mismatch' not in str(e): raise
                # Changed dimensions are not eligible for pixel-equality verdicts;
                # the edited image still receives a separate exact ASIF receipt.
                diff={'status':'NOT_COMPARABLE_DIMENSIONS','reason':'viewport mismatch',
                      'within_tolerance_pass':False,'pixels_changed':None,
                      'receipt':None,'asif_receipt':None}
        journal={'kind':'ui_printer_editor_commit','utc':utc(),
                 'source':source,'source_sha256':sha256_file(original),
                 'edited':edited['name'],'edited_sha256':edited['sha256'],
                 'source_asif':self.vault.save(original,'images/'+source),
                 'edited_asif':edited['asif'],'comparison_receipt':diff['receipt'] if diff else None,
                 'comparison_asif':diff['asif_receipt'] if diff else None,
                 'note':note,'editor':'B2 local canvas editing carriage','human_verdict':'NOT_YET_REVIEWED'}
        filename='edit_'+str(int(time.time()*1000))+'_'+secrets.token_hex(4)+'.json'
        path=self.receipts/filename
        path.write_bytes(json_bytes(journal))
        journal['asif_receipt']=self.vault.save(path,'receipts/'+filename)
        return {'edited':edited,'comparison':diff,'journal':filename,'journal_asif':journal['asif_receipt']}
    def list_edits(self):
        result=[]
        for f in sorted(self.receipts.glob('edit_*.json'),reverse=True)[:60]:
            try: result.append({'receipt':f.name,**json.loads(f.read_text())})
            except (ValueError, OSError): pass
        return result
    def catalog(self):
        if self.catalog_url:
            try:
                with urlopen(self.catalog_url+'/api/catalog',timeout=1.5) as f:
                    r=json.load(f);r['_source']='LIVE_LOCAL_ASIF';return r
            except Exception:pass
        p=HERE/'catalog_snapshot.json'
        if p.exists():
            r=json.loads(p.read_text());r['_source']='SAVED_SNAPSHOT_NOT_LIVE';return r
        return {'projects':[],'_source':'UNAVAILABLE'}
    def search(self,q):
        if not self.catalog_url:raise RuntimeError('live RapidRetrieve backend not connected')
        from urllib.parse import urlencode
        with urlopen(self.catalog_url+'/api/search?'+urlencode({'q':q}),timeout=8) as f:return json.load(f)
    def reviews(self):
        file=self.path/'reviews.jsonl'
        if not file.exists():return []
        return [json.loads(x) for x in file.read_text().splitlines()[-100:] if x.strip()]
    def review(self,what,score,note):
        if not (1<=score<=5):raise ValueError('score out of range')
        if len(note)>4000:raise ValueError('note too long')
        entry={'what':str(what)[:120],'score':score,'note':note,'utc':utc(),'type':'human_taste_review_not_pixel_verification'}
        with (self.path/'reviews.jsonl').open('a') as f:f.write(json.dumps(entry)+'\n')
        return entry

class Handler(BaseHTTPRequestHandler):
    server_version='UIPrinterCP008/1'
    def log_message(self,fmt,*args):pass
    def reply(self,code,obj,mime='application/json'):
        content=obj if isinstance(obj,bytes) else json_bytes(obj)
        self.send_response(code)
        self.send_header('Content-Type',mime)
        self.send_header('Content-Length',str(len(content)))
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('X-Frame-Options','SAMEORIGIN')
        self.send_header('Content-Security-Policy',"default-src 'self'; img-src 'self' data: blob:; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; connect-src 'self'; object-src 'none'; base-uri 'none'")
        self.end_headers();self.wfile.write(content)
    def do_GET(self):
        p=self.server.printer
        route=urlsplit(self.path).path
        try:
            if route=='/':return self.reply(200,(HERE/'UI_PRINTER_LIVELAB.html').read_bytes(),'text/html; charset=utf-8')
            if route=='/editor':return self.reply(200,(HERE/'B2_LOCAL_EDITOR.html').read_bytes(),'text/html; charset=utf-8')
            if route=='/api/edits':return self.reply(200,p.list_edits())
            if route=='/api/health':return self.reply(200,{'ok':True,'mode':'loopback','storage':'canonical_CP064_ASIF','storage_mode':p.vault_mode, 'catalog_source':p.catalog().get('_source'),'utc':utc()})
            if route=='/api/bootstrap':
                with p.lock:runs=p.ledger.latest(50)
                return self.reply(200,{'token':p.token,'images':p.list_images(),'runs':runs,'reviews':p.reviews()})
            if route=='/api/catalog':return self.reply(200,p.catalog())
            if route=='/api/search':return self.reply(200,p.search(parse_qs(urlsplit(self.path).query).get('q',[''])[0]))
            if route=='/api/images':return self.reply(200,p.list_images())
            if route=='/api/runs':
                with p.lock:runs=p.ledger.latest(100)
                return self.reply(200,runs)
            if route=='/api/reviews':return self.reply(200,p.reviews())
            if route.startswith('/api/image/'):
                name=route[len('/api/image/'):];f=p.name(name)
                if not f.exists():return self.reply(404,{'error':'no such image'})
                return self.reply(200,f.read_bytes(),'image/png')
            if route.startswith('/api/receipt/'):
                name=route[len('/api/receipt/'):]
                if not re.fullmatch(r'compare_\d+_[a-f0-9]{8}\.json',name):raise ValueError('invalid receipt')
                f=p.receipts/name
                if not f.exists():return self.reply(404,{'error':'not found'})
                return self.reply(200,f.read_bytes())
            return self.reply(404,{'error':'not found'})
        except Exception as e:return self.reply(400,{'error':str(e)})
    def do_POST(self):
        p=self.server.printer
        try:
            origin=self.headers.get('Origin','')
            if origin and urlsplit(origin).hostname not in ('localhost','127.0.0.1','::1'):raise PermissionError('origin is not local')
            if not hmac.compare_digest(self.headers.get('X-B2-Token',''),p.token):raise PermissionError('missing control token')
            length=int(self.headers.get('Content-Length','0'))
            if length<=0 or length>MAX_BODY:raise ValueError('body size invalid')
            body=json.loads(self.rfile.read(length));route=urlsplit(self.path).path
            if route=='/api/timecard/start':
                with p.lock:answer={'run_id':p.ledger.start(str(body['task']),str(body['operator']))}
            elif route=='/api/timecard/mark':
                stage=body['stage']
                if stage not in ALLOWED_STAGES:raise ValueError('invalid stage')
                with p.lock:answer=p.ledger.mark(body['run_id'],stage,note=str(body.get('note',''))[:1500],verdict=body.get('verdict') if stage=='human_verdict' else None)
            elif route=='/api/image/upload':answer=p.ingest(body['name'],body['b64'])
            elif route=='/api/image/capture':answer=p.capture(body['url'],int(body['width']),int(body['height']))
            elif route=='/api/editor/commit':answer=p.editor_commit(body['source'],body['b64'],str(body.get('note','')),bool(body.get('auto_compare',True)))
            elif route=='/api/compare':answer=p.compare(body['reference'],body['observed'],int(body.get('tolerance',0)),body.get('exclusions',[]))
            elif route=='/api/review':answer=p.review(body.get('what',''),int(body['score']),str(body.get('note','')))
            else:return self.reply(404,{'error':'route not found'})
            return self.reply(200,answer)
        except (KeyError,ValueError,TypeError,PermissionError,RuntimeError) as e:return self.reply(400,{'error':str(e)})
        except Exception as e:return self.reply(500,{'error':str(e)})

def main(argv=None):
    ap=argparse.ArgumentParser()
    ap.add_argument('--port',type=int,default=8770)
    ap.add_argument('--data',type=Path,default=HERE/'workspace')
    ap.add_argument('--asif-root',type=Path,default=None,help='Reuse existing CP004 rootfs/work/lab for one shared .ASIF store')
    ap.add_argument('--livelab',default='http://127.0.0.1:8765')
    args=ap.parse_args(argv)
    if not (1024<=args.port<=65535):ap.error('port range 1024..65535')
    p=Printer(args.data,args.livelab,args.asif_root)
    http=ThreadingHTTPServer(('127.0.0.1',args.port),Handler);http.printer=p
    print(json.dumps({'ui_url':f'http://127.0.0.1:{args.port}','storage':str(p.path),'catalog_backend':args.livelab,'asif_mode':p.vault_mode,'asif_root':str(p.vault.lab.root)}),flush=True)
    try:http.serve_forever()
    finally:http.server_close();p.close()
if __name__=='__main__':main()
