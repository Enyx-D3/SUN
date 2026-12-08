"""CP052+ portable .ASIF peer mesh: arbitrary website origins, source/replica/cache roles.

The HTTP API is host-neutral. HTTP cleartext is permitted *only* on loopback unless
explicitly enabled for controlled development. In production deploy behind TLS.
"""
from __future__ import annotations
from dataclasses import dataclass
from urllib.parse import urlencode, urlparse, quote
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError
import base64, hashlib, json, time
from typing import Optional

@dataclass(frozen=True)
class Peer:
    name: str
    origin: str
    token: str
    role: str = 'replica'    # origin, replica, cache, search, backup
    priority: int = 100
    permit_pull: bool = True
    permit_push: bool = True
    permit_search: bool = True
    def __post_init__(self):
        u=urlparse(self.origin)
        assert self.name and self.role in ('origin','replica','cache','search','backup')
        if u.scheme not in ('https','http') or not u.hostname or u.username or u.password or u.query or u.fragment or u.path not in ('','/'):
            raise ValueError('peer origin must be scheme://hostname[:port] without path/credentials')
        if u.scheme=='http' and u.hostname not in ('localhost','127.0.0.1','::1'):
            raise ValueError('non-loopback peers require HTTPS')
        if not isinstance(self.token,str) or len(self.token)<12:raise ValueError('peer token missing/too short')

class PeerError(RuntimeError):
    def __init__(self, status, reason):super().__init__(f'peer HTTP {status}: {reason}');self.status=status

class Client:
    def __init__(self, peer:Peer, timeout=5):self.peer=peer;self.timeout=timeout
    def raw(self,path,method='GET',payload=None,headers=None):
        req_headers={'Authorization':'Bearer '+self.peer.token}
        if headers:req_headers.update(headers)
        body=None
        if payload is not None:
            body=json.dumps(payload,separators=(',',':')).encode()
            req_headers['Content-Type']='application/json'
        req=Request(self.peer.origin.rstrip('/')+path,data=body,headers=req_headers,method=method)
        try:
            with urlopen(req,timeout=self.timeout) as r:
                return r.status,dict(r.headers),r.read()
        except HTTPError as e:
            b=e.read(1000).decode('utf-8','replace')
            raise PeerError(e.code,b) from e
    def json(self,path,method='GET',payload=None):
        code,h,raw=self.raw(path,method,payload)
        return json.loads(raw)
    def events(self,clock,limit=100):
        return self.json('/v1/events?'+urlencode({'since':json.dumps(clock,separators=(',',':')),'limit':limit}))['events']
    def send_events(self,events):return self.json('/v1/events','POST',{'events':events})['accepted']
    def blob(self,digest):
        code,headers,raw=self.raw('/v1/blob/'+digest)
        if hashlib.sha256(raw).hexdigest()!=digest:raise ValueError('remote blob SHA256 mismatch')
        return raw
    def has_blob(self,digest):
        req=Request(self.peer.origin.rstrip('/')+'/v1/blob/'+digest,headers={'Authorization':'Bearer '+self.peer.token},method='HEAD')
        try:
            with urlopen(req,timeout=self.timeout) as r:return r.status==200
        except HTTPError as e:
            if e.code==404:return False
            raise PeerError(e.code,'HEAD failed') from e
    def send_blob(self,digest,data):
        if hashlib.sha256(data).hexdigest()!=digest:raise ValueError('local blob SHA256 mismatch')
        if self.has_blob(digest):return {'sha256':digest,'size':len(data),'existing':True}
        req=Request(self.peer.origin.rstrip('/')+'/v1/blob/'+digest,data=data,method='PUT',headers={'Authorization':'Bearer '+self.peer.token,'Content-Type':'application/octet-stream'})
        try:
            with urlopen(req,timeout=max(self.timeout,60)) as r:ans=json.load(r)
        except HTTPError as e:raise PeerError(e.code,'binary upload failed') from e
        if ans['sha256']!=digest:raise ValueError('remote blob upload mismatch')
        return ans
    def status(self):return self.json('/v1/status')

class Mesh:
    """Synchronous one-cycle anti-entropy; caller schedules repeated cycles.

    Both directions are independently paginated. Per-origin contiguous clocks are
    persisted in SQLite events, rather than only volatile synchronization cursors.
    """
    def __init__(self,store,peers:list[Peer],batch=100):
        if not 1<=batch<=1000:raise ValueError('bad batch')
        self.store=store;self.peers=sorted(peers,key=lambda p:(p.priority,p.name));self.batch=batch
    def pull(self, peer:Peer):
        if not peer.permit_pull or peer.role=='search':return {'events':0,'batches':0,'blobs':0}
        client=Client(peer);accepted=batches=blobs=0
        for i in range(10000):
            events=client.events(self.store.clock(),self.batch)
            if not events:break
            for ev in events:
                dig=ev['digest']
                if dig and not self.store.has_blob(dig):
                    data=client.blob(dig)
                    if len(data)!=ev['size']:raise ValueError('remote event size mismatch')
                    self.store.put_blob(data);blobs+=1
            accepted+=self.store.ingest(events);batches+=1
            if not len(events)==self.batch:break
        else:raise TimeoutError('pull exceeded max pagination windows')
        return {'events':accepted,'batches':batches,'blobs':blobs}
    def push(self,peer:Peer):
        if not peer.permit_push or peer.role=='search':return {'events':0,'batches':0,'blobs':0}
        client=Client(peer);accepted=batches=blobs=0
        # remote vector clock is an acknowledgement of contiguous event delivery.
        for i in range(10000):
            events=self.store.changes(client.status()['clock'],self.batch)
            if not events:break
            for ev in events:
                dig=ev['digest']
                if dig:
                    data=self.store.get_blob(dig)
                    if len(data)!=ev['size']:raise ValueError('local event size mismatch')
                    client.send_blob(dig,data);blobs+=1
            accepted+=client.send_events(events);batches+=1
            if len(events)<self.batch:break
        else:raise TimeoutError('push exceeded max pagination windows')
        return {'events':accepted,'batches':batches,'blobs':blobs}
    def cycle(self):
        results={}
        for peer in self.peers:
            try:
                inbound=self.pull(peer)
                outbound=self.push(peer)
                results[peer.name]={'ok':True,'pull':inbound,'push':outbound}
            except (OSError,TimeoutError,PeerError,ValueError,KeyError,URLError) as e:
                results[peer.name]={'ok':False,'error':str(e)[:160]}
        return results

