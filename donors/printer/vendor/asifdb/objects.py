"""CP053 durable, exact, sparse, chunked .ASIF logical objects above CP052 Store.
One immutable SHA-256 manifest is committed by an existing WAL-backed CP052 event.
Storing the manifest (rather than a monolithic object) makes small updates cheap.
"""
import hashlib,json,math,re,struct,zlib
from dataclasses import dataclass

MAGIC='ASIFDB/1'; MAGIC_PAGED='ASIFDB/2'; CHUNK=65536
RECORD=re.compile(r'^[a-zA-Z0-9][a-zA-Z0-9_.:/-]{0,255}$')
DYPES={'u8':('B',1),'i32':('<i',4),'f32':('<f',4),'f64':('<d',8)}

def sha(data):return hashlib.sha256(data).hexdigest()
def canonical(obj):return json.dumps(obj,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()

def validate_manifest(m):
    if not isinstance(m,dict) or m.get('format') not in (MAGIC,MAGIC_PAGED):raise ValueError('unknown ASIF DB format')
    if not isinstance(m.get('logical_id'),str) or not RECORD.fullmatch(m['logical_id']):raise ValueError('invalid logical id')
    if type(m.get('size'))!=int or not 0<=m['size']<=2**63-1:raise ValueError('bad logical size')
    if m.get('chunk_bytes')!=CHUNK:raise ValueError('unsupported block geometry')
    count=(m['size']+CHUNK-1)//CHUNK
    if m['format']==MAGIC_PAGED:
        pages=m.get('pages')
        if not isinstance(pages,dict):raise ValueError('invalid page map')
        for i,d in pages.items():
            if not str(i).isdigit() or int(i)>=((count+255)//256) or not isinstance(d,str) or not re.fullmatch('[0-9a-f]{64}',d):raise ValueError('invalid page digest')
        if not isinstance(m.get('meta'),dict) or len(canonical(m['meta']))>65536:raise ValueError('invalid metadata')
        return m
    if not isinstance(m.get('blocks'),dict):raise ValueError('invalid blocks')
    for i,b in m['blocks'].items():
        if not str(i).isdigit() or int(i)>=count or not isinstance(b,dict):raise ValueError('invalid block index')
        n=min(CHUNK,m['size']-int(i)*CHUNK)
        if b.get('size')!=n or b.get('codec') not in ('raw','zlib'):raise ValueError('invalid block length/codec')
        for key in ('raw_sha','stored_sha'):
            if not isinstance(b.get(key),str) or not re.fullmatch('[0-9a-f]{64}',b[key]):raise ValueError('invalid digest')
    if not isinstance(m.get('meta'),dict) or len(canonical(m['meta']))>65536:raise ValueError('invalid metadata')
    return m

class ASIFObjects:
    def __init__(self,store): self.store=store
    def _key(self,logical_id):
        if not isinstance(logical_id,str) or not RECORD.fullmatch(logical_id):raise ValueError('invalid logical id')
        return 'asifdb:'+logical_id
    def _read_manifest(self,logical_id):
        event,data=self.store.read(self._key(logical_id))
        m=validate_manifest(json.loads(data));
        if m['logical_id']!=logical_id:raise ValueError('object identity collision')
        return event,m
    def get_manifest(self,logical_id):
        e,m=self._read_manifest(logical_id)
        return {'event_id':e['id'],'manifest_sha':e['digest'],'manifest':m}
    def _save(self,logical_id,m,expected=None):
        key=self._key(logical_id);validate_manifest(m)
        # Check expected ancestor and publish while holding the same store lock.
        with self.store.lock:
            if expected is not None:
                heads=self.store.heads(key)
                if len(heads)!=1 or heads[0]['id']!=expected:raise RuntimeError('STALE_ROOT')
            elif self.store.heads(key):raise RuntimeError('OBJECT_ALREADY_EXISTS')
            e=self.store.write(key,canonical(m))
        return {'event_id':e['id'],'manifest_sha':e['digest'],'size':m['size'],'blocks':len(m.get('blocks',{})),'pages':len(m.get('pages',{}))}
    def _encode_block(self,raw):
        packed=zlib.compress(raw,level=1)
        if len(packed)+48 < len(raw)*0.94:stored=packed;codec='zlib'
        else:stored=raw;codec='raw'
        stored_sha=self.store.put_blob(stored)
        return {'raw_sha':sha(raw),'stored_sha':stored_sha,'codec':codec,'size':len(raw)}
    def _decode(self,b):
        stored=self.store.get_blob(b['stored_sha'])
        raw=zlib.decompress(stored) if b['codec']=='zlib' else stored
        if len(raw)!=b['size'] or sha(raw)!=b['raw_sha']:raise ValueError('CORRUPT_ASIF_BLOCK')
        return raw
    @staticmethod
    def _block_size(m,idx):return min(CHUNK,m['size']-idx*CHUNK)
    def _block(self,m,idx):
        n=self._block_size(m,idx)
        b=m['blocks'].get(str(idx))
        return self._decode(b) if b is not None else bytes(n)
    def create(self,logical_id,data=b'',size=None,meta=None):
        self._key(logical_id)
        if not isinstance(data,(bytes,bytearray,memoryview)):raise TypeError('bytes required')
        data=bytes(data); size=len(data) if size is None else size
        if type(size)!=int or size<len(data) or size>2**63-1:raise ValueError('bad size')
        m={'format':MAGIC,'logical_id':logical_id,'size':size,'chunk_bytes':CHUNK,'blocks':{},'meta':meta or {}}
        for idx in range((len(data)+CHUNK-1)//CHUNK):
            begin=idx*CHUNK;n=min(CHUNK,size-begin);raw=data[begin:begin+n]+bytes(max(0,n-len(data[begin:begin+n])))
            if any(raw):m['blocks'][str(idx)]=self._encode_block(raw)
        return self._save(logical_id,m)
    def read_range(self,logical_id,begin,length,expected_manifest_sha=None):
        e,m=self._read_manifest(logical_id)
        if expected_manifest_sha and expected_manifest_sha!=e['digest']:raise RuntimeError('STALE_ROOT')
        if type(begin)!=int or type(length)!=int or begin<0 or length<0 or begin+length>m['size'] or length>32*1024*1024:raise ValueError('bounded range required')
        if length==0:return b''
        out=bytearray()
        for idx in range(begin//CHUNK,(begin+length-1)//CHUNK+1):
            chunk=self._block(m,idx)
            lo=max(begin,idx*CHUNK)-idx*CHUNK
            hi=min(begin+length,(idx+1)*CHUNK)-idx*CHUNK
            out.extend(chunk[lo:hi])
        return bytes(out)
    def patch(self,logical_id,begin,data,expected_event):
        if not isinstance(data,bytes) or len(data)>32*1024*1024:raise ValueError('bounded patch bytes required')
        e,m=self._read_manifest(logical_id)
        if e['id']!=expected_event:raise RuntimeError('STALE_ROOT')
        if type(begin)!=int or begin<0 or begin+len(data)>m['size']:raise ValueError('patch outside logical size')
        n=dict(m);n['blocks']=dict(m['blocks']);
        if data:
            for idx in range(begin//CHUNK,(begin+len(data)-1)//CHUNK+1):
                start=idx*CHUNK;chunk=bytearray(self._block(m,idx));low=max(begin,start)-start; high=min(begin+len(data),start+len(chunk))-start
                chunk[low:high]=data[start+low-begin:start+high-begin]
                if any(chunk):n['blocks'][str(idx)]=self._encode_block(bytes(chunk))
                else:n['blocks'].pop(str(idx),None)
        return self._save(logical_id,n,expected_event)
    def update_meta(self,logical_id,meta,expected_event):
        e,m=self._read_manifest(logical_id)
        if e['id']!=expected_event:raise RuntimeError('STALE_ROOT')
        n=dict(m);n['meta']=meta
        return self._save(logical_id,n,expected_event)
    def dependencies(self,logical_id):
        m=self._read_manifest(logical_id)[1];return set(m['meta'].get('depends_on',[]))
    def get_point(self,logical_id,coords):
        m=self._read_manifest(logical_id)[1];spec=m['meta'].get('tensor')
        if not isinstance(spec,dict):raise ValueError('not a typed tensor')
        dtype=spec.get('dtype');shape=spec.get('shape')
        if dtype not in DYPES or not isinstance(shape,list) or not shape or len(shape)>8 or any(type(s)!=int or s<1 for s in shape):raise ValueError('invalid tensor spec')
        if len(coords)!=len(shape) or any(type(i)!=int or i<0 or i>=s for i,s in zip(coords,shape)):raise IndexError('tensor coordinate out of range')
        flat=0
        for i,s in zip(coords,shape):flat=flat*s+i
        fmt,n=DYPES[dtype]
        if math.prod(shape)*n!=m['size']:raise ValueError('tensor size mismatch')
        return struct.unpack(fmt,self.read_range(logical_id,flat*n,n))[0]
    def create_tensor(self,logical_id,shape,dtype,data):
        if dtype not in DYPES or not isinstance(shape,list) or not shape or any(type(s)!=int or not 1<=s<=10**9 for s in shape):raise ValueError('bad tensor')
        if math.prod(shape)*DYPES[dtype][1]!=len(data):raise ValueError('tensor data length')
        return self.create(logical_id,data,meta={'tensor':{'dtype':dtype,'shape':shape,'layout':'row-major'}})
