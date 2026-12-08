"""IDM-style multi-source segmented transfer with concurrent verified assembly.

Implemented source protocols: HTTPS/HTTP byte-range and local file extents.
Presigned object-store HTTPS URLs work with HTTPRangeSource(auth_token=None).
Other protocols (QUIC/WebRTC/SSH) require distinct adapters; no fake H3 claims.
"""
from __future__ import annotations
import concurrent.futures, hashlib, os, re, threading, time
from pathlib import Path
from urllib.request import Request,urlopen
from urllib.parse import urlparse
from typing import Protocol

class Source(Protocol):
    name:str
    def length(self)->int:...
    def read(self,begin:int,end:int)->bytes:...

class FileRangeSource:
    def __init__(self,name,path):self.name=name;self.path=Path(path)
    def length(self):return self.path.stat().st_size
    def read(self,begin,end):
        with self.path.open('rb') as f:
            f.seek(begin);b=f.read(end-begin+1)
        if len(b)!=end-begin+1:raise ValueError('short file extent')
        return b

class HTTPRangeSource:
    def __init__(self,name,url,token=None,timeout=10):
        self.name=name;self.url=url;self.token=token;self.timeout=timeout
        u=urlparse(url)
        if u.scheme not in ('http','https') or not u.hostname or u.username or u.password:raise ValueError('invalid source URL')
        if u.scheme=='http' and u.hostname not in ('localhost','127.0.0.1','::1'):raise ValueError('remote HTTP requires TLS')
    def _request(self,range_value):
        headers={'Range':range_value,'Accept-Encoding':'identity'}
        if self.token:headers['Authorization']='Bearer '+self.token
        req=Request(self.url,headers=headers)
        with urlopen(req,timeout=self.timeout) as resp:return resp.status,dict(resp.headers),resp.read()
    def length(self):
        code,h,data=self._request('bytes=0-0')
        if code==206:
            m=re.fullmatch(r'bytes 0-0/(\d+)',h.get('Content-Range',''))
            if not m:raise ValueError('missing Content-Range')
            return int(m.group(1))
        if code==200 and 'Content-Length' in h:
            return int(h['Content-Length'])
        raise ValueError('range source cannot report length')
    def read(self,begin,end):
        code,h,data=self._request(f'bytes={begin}-{end}')
        if code!=206 or h.get('Content-Range','')!=f'bytes {begin}-{end}/{self._length}':
            raise ValueError('source ignored range or changed object')
        if len(data)!=end-begin+1:raise ValueError('short range')
        return data

class TransferError(Exception):pass

class SegmentedTransfer:
    def __init__(self,sources:list[Source],workers=8,chunk_size=1024*1024,retries=3,adaptive=True):
        if not sources or not 1<=workers<=64 or not 4096<=chunk_size<=16*1024*1024 or not 1<=retries<=20:raise ValueError('bad transfer settings')
        self.sources=sources;self.workers=workers;self.chunk_size=chunk_size;self.retries=retries;self.adaptive=adaptive
    def fetch(self,digest:str,destination):
        if not re.fullmatch(r'[0-9a-f]{64}',digest):raise ValueError('bad SHA-256')
        # Select only sources claiming an identical length; final full-blob SHA guards identity.
        valid=[];fail=[];latencies=[]
        for source in self.sources:
            try:
                t0=time.perf_counter();n=source.length();dt=time.perf_counter()-t0;source._length=n
                if n>=0:valid.append((source,n));latencies.append(dt)
            except Exception as e:fail.append(f'{source.name}:{type(e).__name__}')
        if not valid:raise TransferError('no reachable source: '+','.join(fail))
        size=valid[0][1];usable=[s for s,n in valid if n==size]
        if not usable:raise TransferError('no matching-size source')
        blocks=[(i,min(i+self.chunk_size-1,size-1)) for i in range(0,size,self.chunk_size)]
        # Keep byte ranges separate until the assembled SHA is verified.
        def grab(item):
            idx,(a,b)=item
            errors=[]
            for attempt in range(max(self.retries,len(usable))):
                source=usable[(idx+attempt)%len(usable)]
                try:
                    return idx,source.read(a,b),source.name
                except Exception as e:errors.append(f'{source.name}:{type(e).__name__}')
            raise TransferError('all transfer routes failed for '+str(idx)+' '+','.join(errors))
        pieces={};served={}
        latency=min(latencies) if latencies else 0
        # Ceiling-first heuristic: with tiny RTT, connections/threading may cost more
        # than the ranges saved. Override with adaptive=False for controlled A/B tests.
        effective_workers=(1 if latency<0.002 else min(self.workers,max(2,int(latency/0.002)+1))) if self.adaptive else self.workers
        with concurrent.futures.ThreadPoolExecutor(max_workers=effective_workers) as pool:
            for idx,part,used in pool.map(grab,enumerate(blocks)):
                pieces[idx]=part;served[used]=served.get(used,0)+1
        data=b''.join(pieces[i] for i in range(len(blocks)))
        if len(data)!=size or hashlib.sha256(data).hexdigest()!=digest:
            # If one source supplied bad bytes, retry the entire object against each source alone.
            for s in usable:
                try:
                    fixed=b''.join(s.read(a,b) for a,b in blocks)
                    if len(fixed)==size and hashlib.sha256(fixed).hexdigest()==digest:
                        data=fixed;served={'verified_fallback_'+s.name:len(blocks)};break
                except Exception:pass
            else:raise TransferError('assembled data failed SHA256 and no complete verified source exists')
        destination=Path(destination);destination.parent.mkdir(parents=True,exist_ok=True)
        tmp=destination.with_name(destination.name+'.tmp-'+str(os.getpid()))
        try:
            with tmp.open('wb') as f:f.write(data);f.flush();os.fsync(f.fileno())
            os.replace(tmp,destination)
        finally:
            if tmp.exists():tmp.unlink()
        return {'sha256':digest,'bytes':size,'ranges':len(blocks),'sources':served,'verified':True,'effective_workers':effective_workers,'estimate_rtt_ms':round(latency*1000,3)}
