"""CP061 resumable multipeer ranged downloader; journaled verified local ranges.
Supports CP052 HTTP/local/ASIF-TCP range sources. End-to-end SHA256 mandatory.
"""
import hashlib,json,os,tempfile,concurrent.futures
from pathlib import Path
from federation.idm import TransferError

class PartialTransfer(TransferError):pass

class ResumableTransfer:
 def __init__(self,sources,workers=5,chunk_size=256*1024,retries=3):
  if not sources or not 1<=workers<=32 or not 4096<=chunk_size<=8*1024*1024:raise ValueError('bad transfer settings')
  self.sources=sources;self.workers=workers;self.chunk_size=chunk_size;self.retries=retries
 def fetch(self,digest,destination,max_new_blocks=None):
  if not isinstance(digest,str) or len(digest)!=64 or any(x not in '0123456789abcdef' for x in digest):raise ValueError('bad digest')
  valid=[]
  for src in self.sources:
   try:
    size=src.length();src._length=size
    if size>=0:valid.append((src,size))
   except Exception:pass
  if not valid:raise TransferError('no reachable source')
  size=valid[0][1];sources=[s for s,n in valid if n==size]
  count=(size+self.chunk_size-1)//self.chunk_size
  if count>100000:raise ValueError('progress manifest size limit')
  dest=Path(destination);dest.parent.mkdir(parents=True,exist_ok=True)
  partial=Path(str(dest)+'.asif.partial');progress=Path(str(dest)+'.asif.progress.json')
  recipe={'sha256':digest,'size':size,'chunk_size':self.chunk_size,'checked':{}}
  if progress.exists():
   try:
    x=json.loads(progress.read_text())
    if all(x.get(k)==recipe[k] for k in ('sha256','size','chunk_size')) and isinstance(x.get('checked'),dict):recipe=x
   except (ValueError,OSError):pass
  fd=os.open(partial,os.O_CREAT|os.O_RDWR,0o600)
  try:
   os.ftruncate(fd,size)
   checked={}
   for key,d in recipe['checked'].items():
    try:
     idx=int(key);a=idx*self.chunk_size;n=min(self.chunk_size,size-a)
     if 0<=idx<count and isinstance(d,str) and hashlib.sha256(os.pread(fd,n,a)).hexdigest()==d:checked[key]=d
    except Exception:pass
   resumed=len(checked)
   missing=[i for i in range(count) if str(i) not in checked]
   if max_new_blocks is not None and type(max_new_blocks)==int and max_new_blocks>=0:todo=missing[:max_new_blocks]
   else:todo=missing
   def get(idx):
    a=idx*self.chunk_size;n=min(self.chunk_size,size-a)
    for k in range(max(self.retries,len(sources))):
     src=sources[(idx+k)%len(sources)]
     try:
      data=src.read(a,a+n-1)
      if len(data)!=n:raise ValueError('short transfer')
      return idx,data,src.name
     except Exception:pass
    raise TransferError('all sources failed for block '+str(idx))
   served={}
   with concurrent.futures.ThreadPoolExecutor(max_workers=self.workers) as pool:
    for idx,data,name in pool.map(get,todo):
     off=idx*self.chunk_size
     written=os.pwrite(fd,data,off)
     if written!=len(data):raise OSError('short local write')
     os.fsync(fd) # data reaches filesystem before published progress receipt
     checked[str(idx)]=hashlib.sha256(data).hexdigest()
     recipe['checked']=checked
     tmp=Path(str(progress)+'.tmp')
     with tmp.open('w') as f:json.dump(recipe,f,sort_keys=True,separators=(',',':'));f.flush();os.fsync(f.fileno())
     os.replace(tmp,progress)
     served[name]=served.get(name,0)+1
   if len(checked)!=count:raise PartialTransfer('RESUMABLE_PARTIAL:'+str(len(checked))+'/'+str(count))
   digestor=hashlib.sha256()
   with open(partial,'rb') as f:
    for b in iter(lambda:f.read(1024*1024),b''):digestor.update(b)
   if digestor.hexdigest()!=digest:raise TransferError('FINAL_SHA_MISMATCH')
   os.close(fd);fd=-1;os.replace(partial,dest)
   if progress.exists():progress.unlink()
   return {'verified':True,'sha256':digest,'bytes':size,'source_counts':served,'resumed_blocks':resumed,'total_blocks':count,'max_inflight_bytes_bound':self.workers*self.chunk_size}
  finally:
   if fd>=0:os.close(fd)
