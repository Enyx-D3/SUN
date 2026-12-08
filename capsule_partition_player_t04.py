"""Optional loopback-only SUN partition player; retains CP008 white/sun/Play design."""
import argparse,json,html,re
from pathlib import Path
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from urllib.parse import urlparse,parse_qs
import capsule_partition_t04 as part
CSP_UI="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; frame-src 'self'; base-uri 'none'; form-action 'none'"
CSP_PAGE="sandbox; default-src 'none'; style-src 'unsafe-inline'; img-src data:; base-uri 'none'; form-action 'none'"

def ui(idx):
    titles=json.dumps(idx['page_titles'],ensure_ascii=True).replace('<','\\u003c')
    return ('''<!doctype html><html lang=en><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1"><title>SUN / partition player</title><style>*{box-sizing:border-box}body{margin:0;font:15px system-ui;color:#202522;background:#fff}button,select,input{font:inherit;min-height:44px}#sun{position:fixed;top:16px;right:16px;width:52px;border:0;border-radius:50%;background:#fff;color:#926900;font-size:30px;box-shadow:0 0 25px #e5b65c66;z-index:5}#desk{padding:16px 80px 16px 16px;border-bottom:1px solid #ddd}#desk h1{font:32px Georgia;margin:0 0 12px}#desk div{display:flex;flex-wrap:wrap;gap:8px;align-items:center}iframe{border:0;width:100%;height:calc(100dvh - 4px)}#desk:not([hidden])+iframe{height:70dvh}select,input{max-width:100%}button{cursor:pointer;background:#fff;border:1px solid #aaa;padding:6px 12px}#status{font-size:12px} [hidden]{display:none!important}</style><body><button id=sun aria-label="Open player controls" aria-expanded=false>☀</button><section id=desk hidden><h1>Play your experience.</h1><div><input id=q placeholder="Find a page title" aria-label="Find a page title"><select id=sel aria-label="Choose page"></select><button id=play>▶ Play</button><button id=prev disabled>Previous</button><button id=next disabled>Next</button><span id=status role=status></span></div><small>Verified partition playback · title search only · local static pages</small></section><iframe hidden id=frame sandbox title="Isolated static page" referrerpolicy=no-referrer></iframe><script>const titles='''+titles+''';let i=0,playing=false;const $=s=>document.getElementById(s);function list(){const sel=$('sel');sel.replaceChildren();titles.forEach((p,j)=>{if(p.toLowerCase().includes($('q').value.toLowerCase())){const o=document.createElement('option');o.value=j;o.textContent=(j+1)+' · '+p;sel.append(o)}});if([...sel.options].some(o=>Number(o.value)===i))sel.value=i;else if(sel.options.length)sel.selectedIndex=0;$('play').disabled=!sel.options.length;$('status').textContent=sel.options.length+' matching / '+titles.length}function show(){playing=true;$('frame').hidden=false;$('frame').src='/page?n='+i;$('status').textContent=(i+1)+' / '+titles.length;$('prev').disabled=i===0;$('next').disabled=i===titles.length-1;$('sel').value=i}function toggle(){const d=$('desk');d.hidden=!d.hidden;$('sun').setAttribute('aria-expanded',String(!d.hidden))}$('sun').onclick=toggle;$('q').oninput=list;$('play').onclick=()=>{if($('sel').value!==''){i=Number($('sel').value);show();$('desk').hidden=true;$('sun').setAttribute('aria-expanded','false')}};$('prev').onclick=()=>{if(playing&&i>0){i--;show()}};$('next').onclick=()=>{if(playing&&i<titles.length-1){i++;show()}};list();</script></body></html>''').encode()

def server(bundle,pin,port=8766):
    # Only one explicitly pinned bundle, not a general filesystem service.
    bundle=Path(bundle).resolve();idx=part.index(bundle,pin)
    class Handler(BaseHTTPRequestHandler):
        def _send(self,code,body,typ,csp):
            self.send_response(code);self.send_header('Content-Type',typ);self.send_header('Content-Length',str(len(body)));self.send_header('Content-Security-Policy',csp);self.send_header('X-Content-Type-Options','nosniff');self.send_header('Cache-Control','no-store');self.send_header('Referrer-Policy','no-referrer');self.end_headers();self.wfile.write(body)
        def do_GET(self):
            if self.headers.get('Host')!=f'127.0.0.1:{self.server.server_port}':self._send(403,b'Local player only','text/plain',CSP_PAGE);return
            u=urlparse(self.path)
            if u.path=='/' and not u.query:self._send(200,ui(idx),'text/html; charset=utf-8',CSP_UI);return
            if u.path=='/page':
                try:
                    q=parse_qs(u.query,strict_parsing=True);n=q.get('n',[])
                    if set(q)!={'n'} or len(n)!=1 or not re.fullmatch(r'[0-9]{1,4}',n[0]):raise ValueError('Invalid page')
                    raw=part.page(bundle,pin,int(n[0]))
                except Exception:self._send(400,b'Page unavailable or integrity check failed.','text/plain',CSP_PAGE);return
                self._send(200,raw,'text/html; charset=utf-8',CSP_PAGE);return
            self._send(404,b'Not found','text/plain',CSP_PAGE)
    return ThreadingHTTPServer(('127.0.0.1',port),Handler)

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('bundle');p.add_argument('pin');p.add_argument('--port',type=int,default=8766);a=p.parse_args()
    with server(a.bundle,a.pin,a.port) as s:
        print(f'SUN partition player: http://127.0.0.1:{s.server_port}',flush=True);s.serve_forever()
