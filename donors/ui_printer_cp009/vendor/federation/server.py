"""Local peer HTTP/1.1 federation API; production TLS termination and authentication required."""
import base64,hashlib,hmac,json,re,threading
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from urllib.parse import urlparse,parse_qs,unquote
from .store import Store,DIGEST

MAX_BODY=4*1024*1024
class PeerHTTP(ThreadingHTTPServer):
    daemon_threads=True
    def __init__(self,address,store,token,search_handler=None):
        self.store=store;self.search_handler=search_handler;self.token=token;self.token_roles={token:'readwrite'};super().__init__(address,PeerHandler)
class PeerHandler(BaseHTTPRequestHandler):
    protocol_version='HTTP/1.1'
    def log_message(self,*args):pass
    def send_json(self,status,data):
        raw=json.dumps(data,sort_keys=True,separators=(',',':')).encode()
        self.send_response(status);self.send_header('Content-Type','application/json');self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw)
    def authenticated(self,write=False):
        h=self.headers.get('Authorization','')
        scope=self.server.token_roles
        for token,mode in scope.items():
            if hmac.compare_digest(h,'Bearer '+token):
                return not write or mode=='readwrite'
        return False
    def do_GET(self):
        if not self.authenticated():return self.send_json(401,{'error':'unauthorized'})
        p=urlparse(self.path);path=p.path;store=self.server.store
        try:
            if path=='/healthz':return self.send_json(200,{'ok':True,'node_id':store.node_id})
            if path=='/v1/status':return self.send_json(200,store.status())
            if path=='/v1/events':
                qs=parse_qs(p.query);clock=json.loads(qs.get('since',['{}'])[0]);limit=int(qs.get('limit',['100'])[0]);return self.send_json(200,{'events':store.changes(clock,limit),'clock':store.clock()})
            if path.startswith('/v1/object/'):
                key=unquote(path[len('/v1/object/'):]);heads=store.heads(key)
                if not heads:return self.send_json(404,{'error':'not found'})
                if len(heads)>1:return self.send_json(409,{'error':'conflict','heads':heads})
                if heads[0]['op']=='delete':return self.send_json(404,{'error':'deleted','head':heads[0]})
                return self.send_json(200,{'head':heads[0]})
            if path.startswith('/v1/blob/'):
                dig=path[len('/v1/blob/'):]
                data=store.get_blob(dig);n=len(data)
                rng=self.headers.get('Range','')
                if rng:
                    m=re.fullmatch(r'bytes=(\d+)-(\d+)',rng)
                    if not m: return self.send_json(416,{'error':'invalid range'})
                    begin=int(m.group(1));end=int(m.group(2))
                    if begin>=n or end<begin or end>=n:return self.send_json(416,{'error':'out of bounds'})
                    content=data[begin:end+1];code=206
                else:begin=0;end=n-1;content=data;code=200
                self.send_response(code);self.send_header('Content-Length',str(len(content)))
                self.send_header('ETag','"'+dig+'"');self.send_header('Accept-Ranges','bytes')
                if code==206:self.send_header('Content-Range',f'bytes {begin}-{end}/{n}')
                self.end_headers();self.wfile.write(content);return
            return self.send_json(404,{'error':'unknown route'})
        except (KeyError,FileNotFoundError):return self.send_json(404,{'error':'not found'})
        except (ValueError,TypeError,json.JSONDecodeError) as e:return self.send_json(400,{'error':str(e)[:200]})
    def do_POST(self):
        path=urlparse(self.path).path
        if not self.authenticated(write=(path!='/v1/search')):return self.send_json(401,{'error':'unauthorized'})
        n=self.headers.get('Content-Length')
        if n is None or not n.isdigit() or int(n)>MAX_BODY:return self.send_json(413,{'error':'body limit'})
        try:
            body=json.loads(self.rfile.read(int(n)))
            if path=='/v1/search':
                if not callable(self.server.search_handler):return self.send_json(501,{'error':'search unavailable'})
                try:return self.send_json(200,self.server.search_handler(body))
                except ValueError as e:return self.send_json(409,{'error':str(e)[:150]})
            if path=='/v1/events':return self.send_json(200,{'accepted':self.server.store.ingest(body['events']),'clock':self.server.store.clock()})
            if path=='/v1/blob':
                data=base64.b64decode(body['data'],validate=True);dig=hashlib.sha256(data).hexdigest()
                if dig!=body['sha256']:return self.send_json(422,{'error':'blob sha mismatch'})
                self.server.store.put_blob(data)
                return self.send_json(200,{'sha256':dig,'size':len(data)})
            if path=='/v1/write':
                data=base64.b64decode(body['data'],validate=True) if body.get('data') is not None else None
                return self.send_json(200,{'event':self.server.store.write(body['obj'],data)})
            if path=='/v1/resolve':return self.send_json(200,{'event':self.server.store.resolve(body['obj'],body['chosen'])})
            return self.send_json(404,{'error':'unknown route'})
        except (KeyError,ValueError,TypeError) as e:return self.send_json(400,{'error':str(e)[:200]})
        except Exception as e:return self.send_json(500,{'error':type(e).__name__})
    def do_HEAD(self):
        if not self.authenticated():return self.send_json(401,{'error':'unauthorized'})
        p=urlparse(self.path).path
        if not p.startswith('/v1/blob/'):return self.send_json(404,{'error':'unknown route'})
        dig=p[len('/v1/blob/'):]
        present=self.server.store.has_blob(dig)
        self.send_response(200 if present else 404)
        self.send_header('Content-Length','0')
        self.end_headers()
    def do_PUT(self):
        if not self.authenticated(write=True):return self.send_json(401,{'error':'unauthorized'})
        p=urlparse(self.path).path
        if not p.startswith('/v1/blob/'):return self.send_json(404,{'error':'unknown route'})
        dig=p[len('/v1/blob/'):]
        if not DIGEST.fullmatch(dig):return self.send_json(400,{'error':'invalid digest'})
        n=self.headers.get('Content-Length','')
        if not n.isdigit() or int(n)>64*1024*1024:return self.send_json(413,{'error':'binary upload size'})
        buf=self.rfile.read(int(n))
        if hashlib.sha256(buf).hexdigest()!=dig:return self.send_json(422,{'error':'blob sha mismatch'})
        self.server.store.put_blob(buf)
        return self.send_json(200,{'sha256':dig,'size':len(buf)})

def start(store,token,host='127.0.0.1',port=0,token_roles=None,search_handler=None):
    if len(token)<12:raise ValueError('token too short')
    srv=PeerHTTP((host,port),store,token,search_handler=search_handler)
    if token_roles is not None:
        if not all(len(k)>=12 and v in ('read','readwrite') for k,v in token_roles.items()):raise ValueError('invalid peer token scopes')
        srv.token_roles=token_roles
    th=threading.Thread(target=srv.serve_forever,daemon=True);th.start();return srv
