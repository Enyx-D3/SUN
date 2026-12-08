"""CP057 exact, conflict-conserving two-writer merge for ASIFDB/2.
Ancestor must be the shared immediate parent. Mismatching overlapping bytes reject.
"""
import json
from .objects import CHUNK,canonical,validate_manifest
from .paged import PagedObjects,FANOUT

def _three_way_bytes(base,left,right):
    if not (len(base)==len(left)==len(right)):raise ValueError('nonmatching bytes')
    out=bytearray(base)
    for i,(a,b,c) in enumerate(zip(base,left,right)):
        if b!=a and c!=a and b!=c:raise RuntimeError('MERGE_CONFLICT:byte:'+str(i))
        out[i]=b if b!=a else c
    return bytes(out)

def _three_way_value(base,left,right):
    if left==right:return left
    if left==base:return right
    if right==base:return left
    raise RuntimeError('MERGE_CONFLICT:metadata')

def merge_heads(db:PagedObjects,logical_id):
    """Commit one merged head referencing both parents, or preserve conflict untouched."""
    key=db._key(logical_id);store=db.store
    with store.lock:
        heads=store.heads(key)
        if len(heads)!=2:raise RuntimeError('MERGE_REQUIRES_TWO_HEADS')
        if any(h['op']!='put' for h in heads):raise RuntimeError('MERGE_CONFLICT:delete')
        l,r=heads
        common=set(l['parents'])&set(r['parents'])
        if len(common)!=1:raise RuntimeError('MERGE_REQUIRES_SHARED_PARENT')
        old_id=next(iter(common));origin,seq=old_id.rsplit(':',1)
        row=store.db.execute('SELECT origin,seq,obj,digest,size,parents,op FROM events WHERE origin=? AND seq=?',(origin,int(seq))).fetchone()
        if not row or row[2]!=key or row[6]!='put':raise RuntimeError('MERGE_MISSING_ANCESTOR')
        b=validate_manifest(json.loads(store.get_blob(row[3])))
        lm=validate_manifest(json.loads(store.get_blob(l['digest'])))
        rm=validate_manifest(json.loads(store.get_blob(r['digest'])))
        if any(m['format']!='ASIFDB/2' or m['size']!=b['size'] or m['logical_id']!=logical_id for m in (b,lm,rm)):raise RuntimeError('MERGE_INCOMPATIBLE_FORMAT')
        result=dict(b);result['meta']=_three_way_value(b['meta'],lm['meta'],rm['meta']);result['pages']=dict(b['pages'])
        allpages=set(b['pages'])|set(lm['pages'])|set(rm['pages'])
        touched_chunks=0
        for p in allpages:
            old=b['pages'].get(p);left=lm['pages'].get(p);right=rm['pages'].get(p)
            if left==right:chosen=left
            elif left==old:chosen=right
            elif right==old:chosen=left
            else:
                # Both changed this page: reconcile each 64KiB logical block.
                oldp=db._load_page(old) if old else {};lp=db._load_page(left) if left else {};rp=db._load_page(right) if right else {};merged={}
                for key_idx in set(oldp)|set(lp)|set(rp):
                    bi=int(p)*FANOUT+int(key_idx)
                    if bi*CHUNK>=b['size']:raise ValueError('out of bounds page')
                    n=min(CHUNK,b['size']-bi*CHUNK)
                    zero=bytes(n)
                    def decode(d):return db._decode(d) if d else zero
                    base=decode(oldp.get(key_idx));L=decode(lp.get(key_idx));R=decode(rp.get(key_idx))
                    output=_three_way_bytes(base,L,R)
                    if any(output):merged[key_idx]=db._encode_block(output)
                    touched_chunks+=1
                chosen=store.put_blob(canonical(merged)) if merged else None
            if chosen:result['pages'][p]=chosen
            else:result['pages'].pop(p,None)
        # Publication under the same RLock ensures no third head appears after comparison.
        event=store.write(key,canonical(result),parents=[l['id'],r['id']])
        return {'event_id':event['id'],'manifest_sha':event['digest'],'parents':[l['id'],r['id']],'byte_merge_blocks':touched_chunks}
