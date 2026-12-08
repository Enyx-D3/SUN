"""CP054 host-neutral ASIF object API above CP052 peers.
Use a real TLS reverse proxy outside loopback and enforce scope before deployment.
"""
import base64,json,re,threading,hmac
from http.server import ThreadingHTTPServer
from urllib.parse import urlparse,parse_qs,unquote
from federation.server import PeerHTTP,PeerHandler,MAX_BODY
from .paged import PagedObjects

class ASIFPeerHandler(PeerHandler):
    def _token_mode(self):
        auth=self.headers.get('Authorization','')
        for tok,mode in self.server.token_roles.items():
            if hmac.compare_digest(auth,'Bearer '+tok):return tok,mode
        return None,None
    def authenticated(self,write=False):
        tok,mode=self._token_mode()
        if tok is None:return False
        is_asif_path=urlparse(self.path).path.startswith('/v1/asif/')
        if is_asif_path:
            return mode in ('readwrite','asif-write') if write else mode in ('readwrite','read','asif-read','asif-write')
        # Application credentials must not reach the unrestricted blob/event peer API.
        if mode.startswith('asif-'):return False
        return super().authenticated(write=write)
    def _scope_ok(self,object_id):
        tok,_=self._token_mode()
        if tok is None:return False
        prefixes=self.server.asif_scopes.get(tok)
        return prefixes is None or any(object_id.startswith(prefix) for prefix in prefixes)
    def do_GET(self):
        p=urlparse(self.path);path=p.path
        if not path.startswith('/v1/asif/'):return super().do_GET()
        if not self.authenticated():return self.send_json(401,{'error':'unauthorized'})
        objects=self.server.asif_objects
        try:
            if path.startswith('/v1/asif/manifest/'):
                oid=unquote(path[len('/v1/asif/manifest/'):])
                if not self._scope_ok(oid):return self.send_json(403,{'error':'object scope denied'})
                return self.send_json(200,objects.get_manifest(oid))
            if path.startswith('/v1/asif/range/'):
                oid=unquote(path[len('/v1/asif/range/'):])
                if not self._scope_ok(oid):return self.send_json(403,{'error':'object scope denied'})
                qs=parse_qs(p.query)
                if any(len(v)!=1 for v in qs.values()):raise ValueError('bad query')
                begin=int(qs['begin'][0]);length=int(qs['length'][0]);root=qs.get('root',[None])[0]
                snapshot=objects.get_manifest(oid)
                if root and root!=snapshot['manifest_sha']:raise RuntimeError('STALE_ROOT')
                data=objects.read_range(oid,begin,length,expected_manifest_sha=snapshot['manifest_sha'])
                self.send_response(206)
                self.send_header('Content-Length',str(len(data)))
                self.send_header('Content-Type','application/octet-stream')
                self.send_header('X-ASIF-Manifest',snapshot['manifest_sha'])
                self.send_header('Cache-Control','no-store');self.end_headers();self.wfile.write(data);return
            return self.send_json(404,{'error':'unknown ASIF route'})
        except (KeyError,FileNotFoundError):return self.send_json(404,{'error':'not found'})
        except RuntimeError as e:return self.send_json(409,{'error':str(e)})
        except (ValueError,TypeError) as e:return self.send_json(400,{'error':str(e)[:120]})
    def do_POST(self):
        path=urlparse(self.path).path
        if not path.startswith('/v1/asif/'):return super().do_POST()
        if not self.authenticated(write=True):return self.send_json(401,{'error':'unauthorized'})
        n=self.headers.get('Content-Length','')
        if not n.isdigit() or not 0<int(n)<=MAX_BODY:return self.send_json(413,{'error':'bounded body required'})
        try:
            body=json.loads(self.rfile.read(int(n)));oid=body['id']
            if not self._scope_ok(oid):return self.send_json(403,{'error':'object scope denied'})
            if path=='/v1/asif/create':
                data=base64.b64decode(body.get('data64',''),validate=True)
                ans=self.server.asif_objects.create(oid,data,size=body.get('size'),meta=body.get('meta'))
            elif path=='/v1/asif/patch':
                data=base64.b64decode(body['data64'],validate=True)
                ans=self.server.asif_objects.patch(oid,body['offset'],data,body['expected_event'])
            elif path=='/v1/asif/meta':
                ans=self.server.asif_objects.update_meta(oid,body['meta'],body['expected_event'])
            else:return self.send_json(404,{'error':'unknown ASIF route'})
            return self.send_json(200,ans)
        except RuntimeError as e:return self.send_json(409,{'error':str(e)[:120]})
        except (ValueError,TypeError,KeyError) as e:return self.send_json(400,{'error':str(e)[:120]})
        except Exception as e:return self.send_json(500,{'error':type(e).__name__})

def start(store,token,host='127.0.0.1',port=0,token_roles=None,search_handler=None,token_scopes=None):
    if len(token)<12:raise ValueError('token too short')
    server=PeerHTTP((host,port),store,token,search_handler=search_handler)
    server.RequestHandlerClass=ASIFPeerHandler
    server.asif_objects=PagedObjects(store)
    if token_roles is not None:
        if not all(len(k)>=12 and v in ('read','readwrite','asif-read','asif-write') for k,v in token_roles.items()):raise ValueError('invalid token roles')
        server.token_roles=token_roles
    server.asif_scopes={}
    if token_scopes is not None:
        for tok,prefixes in token_scopes.items():
            if tok not in server.token_roles or not isinstance(prefixes,list) or not prefixes or any(not isinstance(p,str) or not p for p in prefixes):raise ValueError('invalid scopes')
            server.asif_scopes[tok]=prefixes
    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    return server
