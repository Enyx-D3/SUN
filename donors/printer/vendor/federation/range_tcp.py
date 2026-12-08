"""ASIF-RANGE/1 independent authenticated byte-range transport.

Loopback TCP for tests; arbitrary remote nodes MUST use TLS (`asif+tls`).
SHA-256 is checked on every returned extent, plus full-object SHA at assembly.
"""
import hashlib,hmac,json,os,re,secrets,socket,socketserver,ssl,struct,threading
from urllib.parse import urlparse

class RangeServer(socketserver.ThreadingTCPServer):
    allow_reuse_address=True;daemon_threads=True
    def __init__(self,address,store,secret,tls_context=None):
        self.store=store;self.secret=secret.encode() if isinstance(secret,str) else secret
        self.tls_context=tls_context
        if len(self.secret)<12:raise ValueError('secret too short')
        if address[0] not in ('127.0.0.1','localhost','::1') and tls_context is None:raise ValueError('non-loopback requires TLS')
        super().__init__(address,RangeHandler)
    def get_request(self):
        sock,addr=super().get_request()
        if self.tls_context:sock=self.tls_context.wrap_socket(sock,server_side=True)
        return sock,addr

def exact_read(sock,n):
    chunks=[]
    while n:
        p=sock.recv(n)
        if not p:raise ConnectionError('unexpected EOF')
        chunks.append(p);n-=len(p)
    return b''.join(chunks)

def mac_for(key,digest,begin,end,nonce):
    return hmac.new(key,f'{digest}|{begin}|{end}|{nonce}'.encode(),hashlib.sha256).hexdigest()

class RangeHandler(socketserver.BaseRequestHandler):
    def handle(self):
        sock=self.request;sock.settimeout(10)
        try:
            size=struct.unpack('!I',exact_read(sock,4))[0]
            if not 1<=size<=2048:return
            req=json.loads(exact_read(sock,size))
            dig=req['digest'];begin=req['begin'];end=req['end'];nonce=req['nonce'];mac=req['mac']
            if not re.fullmatch('[0-9a-f]{64}',dig) or type(begin)!=int or type(end)!=int or begin<0 or end<begin or end-begin+1>8*1024*1024:return
            if not isinstance(nonce,str) or not re.fullmatch('[0-9a-f]{32}',nonce):return
            expected=mac_for(self.server.secret,dig,begin,end,nonce)
            if not hmac.compare_digest(expected,mac):return
            data=self.server.store.get_blob(dig)
            if end>=len(data):return
            part=data[begin:end+1]
            signed=hmac.new(self.server.secret,nonce.encode()+part,hashlib.sha256).digest()
            sock.sendall(b'ASIF'+struct.pack('!I',len(part))+signed+part)
        except (KeyError,ValueError,OSError,ConnectionError):pass

class AsifTCPRangeSource:
    def __init__(self,name,origin,digest,size,secret,timeout=10):
        self.name=name;self.origin=origin;self.digest=digest;self._length=size
        self.secret=secret.encode() if isinstance(secret,str) else secret
        self.timeout=timeout
        u=urlparse(origin)
        if u.scheme not in ('asif','asif+tls') or not u.hostname or not u.port or u.username or u.password or u.path or u.query:raise ValueError('invalid ASIF range transport URI')
        if u.scheme=='asif' and u.hostname not in ('127.0.0.1','localhost','::1'):raise ValueError('remote TCP requires asif+tls')
        if not re.fullmatch('[0-9a-f]{64}',digest) or len(self.secret)<12 or size<0:raise ValueError('invalid source settings')
    def length(self):return self._length
    def read(self,begin,end):
        if end>=self._length or begin<0 or begin>end:raise ValueError('bad extent')
        u=urlparse(self.origin);nonce=secrets.token_hex(16)
        req={'digest':self.digest,'begin':begin,'end':end,'nonce':nonce,'mac':mac_for(self.secret,self.digest,begin,end,nonce)}
        data=json.dumps(req,separators=(',',':')).encode()
        with socket.create_connection((u.hostname,u.port),timeout=self.timeout) as plain:
            sock=ssl.create_default_context().wrap_socket(plain,server_hostname=u.hostname) if u.scheme=='asif+tls' else plain
            with sock:
                sock.settimeout(self.timeout);sock.sendall(struct.pack('!I',len(data))+data)
                head=exact_read(sock,40)
                if head[:4]!=b'ASIF':raise ValueError('bad range response')
                n=struct.unpack('!I',head[4:8])[0]
                if n!=end-begin+1:raise ValueError('wrong range length')
                buf=exact_read(sock,n)
                exp=hmac.new(self.secret,nonce.encode()+buf,hashlib.sha256).digest()
                if not hmac.compare_digest(exp,head[8:40]):raise ValueError('range authenticity mismatch')
                return buf

def start_range(store,secret,host='127.0.0.1',port=0,tls_context=None):
    srv=RangeServer((host,port),store,secret,tls_context)
    threading.Thread(target=srv.serve_forever,daemon=True).start()
    return srv
