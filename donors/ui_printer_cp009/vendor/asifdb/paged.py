"""CP055 ASIFDB/2 immutable paginated index: small root even for huge objects.
256 chunk descriptors per leaf, only touched leaf/root are replaced on patch.
Transparent read support for ASIFDB/1 via superclass.
"""
from functools import lru_cache
from .objects import ASIFObjects,MAGIC_PAGED,CHUNK,canonical,validate_manifest,sha
import json

FANOUT=256
class PagedObjects(ASIFObjects):
    @lru_cache(maxsize=256)
    def _load_page(self,page_sha):
        data=self.store.get_blob(page_sha);obj=json.loads(data)
        if not isinstance(obj,dict) or len(obj)>FANOUT:raise ValueError('invalid page')
        for i,b in obj.items():
            if not i.isdigit() or type(b)!=dict or b.get('codec') not in ('raw','zlib') or any(not isinstance(b.get(x),str) or len(b[x])!=64 for x in ('stored_sha','raw_sha')):raise ValueError('malformed page')
        return obj
    def _block(self,m,idx):
        if m['format']!=MAGIC_PAGED:return super()._block(m,idx)
        n=self._block_size(m,idx)
        root=m['pages'].get(str(idx//FANOUT))
        if root is None:return bytes(n)
        descriptor=self._load_page(root).get(str(idx%FANOUT))
        if descriptor is None:return bytes(n)
        if descriptor.get('size')!=n:raise ValueError('page/block length mismatch')
        return self._decode(descriptor)
    def create(self,logical_id,data=b'',size=None,meta=None):
        self._key(logical_id)
        if not isinstance(data,(bytes,bytearray,memoryview)):raise TypeError('bytes required')
        data=bytes(data);size=len(data) if size is None else size
        if type(size)!=int or size<len(data) or size>2**63-1:raise ValueError('invalid size')
        m={'format':MAGIC_PAGED,'logical_id':logical_id,'size':size,'chunk_bytes':CHUNK,'pages':{},'meta':meta or {}}
        pages={}
        for idx in range((len(data)+CHUNK-1)//CHUNK):
            begin=idx*CHUNK;n=min(CHUNK,size-begin);raw=data[begin:begin+n].ljust(n,b'\x00')
            if any(raw):pages.setdefault(idx//FANOUT,{})[str(idx%FANOUT)]=self._encode_block(raw)
        for key,page in pages.items():m['pages'][str(key)]=self.store.put_blob(canonical(page))
        return self._save(logical_id,m)
    def patch(self,logical_id,begin,data,expected_event):
        if not isinstance(data,bytes) or len(data)>32*1024*1024:raise ValueError('bounded patch bytes required')
        e,m=self._read_manifest(logical_id)
        if m['format']!=MAGIC_PAGED:return super().patch(logical_id,begin,data,expected_event)
        if e['id']!=expected_event:raise RuntimeError('STALE_ROOT')
        if type(begin)!=int or begin<0 or begin+len(data)>m['size']:raise ValueError('patch outside logical size')
        n=dict(m);n['pages']=dict(m['pages']);pages={}
        if data:
            for idx in range(begin//CHUNK,(begin+len(data)-1)//CHUNK+1):
                p=str(idx//FANOUT)
                if p not in pages:
                    root=m['pages'].get(p);pages[p]=dict(self._load_page(root)) if root else {}
                start=idx*CHUNK;chunk=bytearray(self._block(m,idx));low=max(begin,start)-start;high=min(begin+len(data),start+len(chunk))-start
                chunk[low:high]=data[start+low-begin:start+high-begin]
                if any(chunk):pages[p][str(idx%FANOUT)]=self._encode_block(bytes(chunk))
                else:pages[p].pop(str(idx%FANOUT),None)
        for p,page in pages.items():
            if page:n['pages'][p]=self.store.put_blob(canonical(page))
            else:n['pages'].pop(p,None)
        return self._save(logical_id,n,expected_event)
    def create_file(self,logical_id,file_path,meta=None):
        from pathlib import Path
        path=Path(file_path);size=path.stat().st_size
        m={'format':MAGIC_PAGED,'logical_id':logical_id,'size':size,'chunk_bytes':CHUNK,'pages':{},'meta':meta or {}}
        with path.open('rb') as file:
            page={};page_idx=0
            for idx in range((size+CHUNK-1)//CHUNK):
                raw=file.read(min(CHUNK,size-idx*CHUNK))
                if any(raw):page[str(idx%FANOUT)]=self._encode_block(raw)
                if idx%FANOUT==FANOUT-1 or idx==(size+CHUNK-1)//CHUNK-1:
                    if page:m['pages'][str(page_idx)]=self.store.put_blob(canonical(page))
                    page={};page_idx+=1
        return self._save(logical_id,m)
    def materialize(self,logical_id,destination,expected_sha=None):
        from pathlib import Path
        import hashlib,os,tempfile
        _,m=self._read_manifest(logical_id);dest=Path(destination);dest.parent.mkdir(parents=True,exist_ok=True)
        fd,tmp=tempfile.mkstemp(dir=dest.parent,prefix='.asif-tmp-');h=hashlib.sha256()
        try:
            with os.fdopen(fd,'wb') as f:
                for i in range((m['size']+CHUNK-1)//CHUNK):
                    chunk=self._block(m,i);f.write(chunk);h.update(chunk)
                f.flush();os.fsync(f.fileno())
            if expected_sha and h.hexdigest()!=expected_sha:raise ValueError('exact source mismatch')
            os.replace(tmp,dest);return {'sha256':h.hexdigest(),'size':m['size']}
        finally:
            if os.path.exists(tmp):os.unlink(tmp)

    def read_historical(self,logical_id,manifest_sha,begin,length):
        # Only manifests actually named by this object's event history are readable.
        with self.store.lock:
            events=self.store._events(self._key(logical_id))
            if manifest_sha not in {e['digest'] for e in events}:raise ValueError('unknown or cross-object historical root')
            m=validate_manifest(json.loads(self.store.get_blob(manifest_sha)))
            if m['logical_id']!=logical_id:raise ValueError('cross-object root')
        if type(begin)!=int or type(length)!=int or begin<0 or length<0 or begin+length>m['size'] or length>32*1024*1024:raise ValueError('bounded historical range')
        if not length:return b''
        out=bytearray()
        for i in range(begin//CHUNK,(begin+length-1)//CHUNK+1):
            part=self._block(m,i);lo=max(begin,i*CHUNK)-i*CHUNK;hi=min(begin+length,(i+1)*CHUNK)-i*CHUNK;out.extend(part[lo:hi])
        return bytes(out)
