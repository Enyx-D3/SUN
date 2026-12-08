"""Bounded-memory multi-source downloader compatible with CP052 range-source adapters.
No full-file join. Writing is offset-based; digest verified streaming from disk.
"""
import hashlib,os,tempfile,concurrent.futures
from pathlib import Path
from federation.idm import TransferError

class StreamingTransfer:
    def __init__(self,sources,workers=5,chunk_size=256*1024,retries=3):
        if not sources or not 1<=workers<=64 or not 4096<=chunk_size<=16*1024*1024:raise ValueError('transfer config')
        self.sources=sources;self.workers=workers;self.chunk_size=chunk_size;self.retries=retries
    def fetch(self,digest,destination):
        if not isinstance(digest,str) or len(digest)!=64 or any(c not in '0123456789abcdef' for c in digest):raise ValueError('bad digest')
        valid=[]
        for s in self.sources:
            try:n=s.length();s._length=n;valid.append((s,n))
            except Exception:pass
        if not valid:raise TransferError('no source')
        n=valid[0][1];sources=[s for s,size in valid if size==n]
        dest=Path(destination);dest.parent.mkdir(parents=True,exist_ok=True)
        fd,tmp=tempfile.mkstemp(dir=dest.parent,prefix='.asif-transfer-')
        try:
            os.ftruncate(fd,n)
            extents=[(i,min(i+self.chunk_size-1,n-1)) for i in range(0,n,self.chunk_size)]
            def receive(item):
                idx,(a,b)=item
                for retry in range(max(self.retries,len(sources))):
                    s=sources[(idx+retry)%len(sources)]
                    try:
                        data=s.read(a,b)
                        if len(data)!=b-a+1:raise ValueError('short range')
                        if hasattr(os,'pwrite'):os.pwrite(fd,data,a)
                        else:
                            import threading
                            with write_lock:os.lseek(fd,a,os.SEEK_SET);os.write(fd,data)
                        return s.name
                    except Exception:continue
                raise TransferError('all sources failed for offset '+str(a))
            import threading
            write_lock=threading.Lock()
            with concurrent.futures.ThreadPoolExecutor(max_workers=self.workers) as pool:
                served=list(pool.map(receive,enumerate(extents)))
            os.fsync(fd);h=hashlib.sha256()
            with open(tmp,'rb') as f:
                for chunk in iter(lambda:f.read(1024*1024),b''):h.update(chunk)
            if h.hexdigest()!=digest:raise TransferError('STREAM_SHA_MISMATCH')
            os.close(fd);fd=-1;os.replace(tmp,dest)
            return {'bytes':n,'sha256':digest,'verified':True,'ranges':len(extents),'sources':{k:served.count(k) for k in set(served)},'max_inflight_bytes_bound':self.workers*self.chunk_size}
        finally:
            if fd>=0:os.close(fd)
            if os.path.exists(tmp):os.unlink(tmp)
