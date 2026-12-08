"""Snapshot-bound federated search: explicit replica-race or exhaustive shard merge.

The individual search backend sets `exact`. Merging cannot improve the proof
strength of approximate inputs; exact distributed Top-K requires exact Top-K
from each disjoint shard and a complete declared shard roster.
"""
from __future__ import annotations
import concurrent.futures, hashlib,json,math,struct,threading
from .mesh import Peer,Client

class SearchError(RuntimeError):pass

def validate_request(req):
    if not isinstance(req,dict):raise ValueError('request must be JSON object')
    q=req.get('query');topk=req.get('topk',10);root=req.get('root')
    if not isinstance(q,list) or not 1<=len(q)<=8192 or any(not isinstance(x,(int,float)) or not math.isfinite(x) for x in q):raise ValueError('invalid query')
    if type(topk)!=int or not 1<=topk<=100:raise ValueError('topk outside supported bound')
    if not isinstance(root,str) or len(root)!=64 or any(c not in '0123456789abcdef' for c in root):raise ValueError('root must be SHA256 digest')
    return q,topk,root

def validate_answer(ans,root,topk):
    if not isinstance(ans,dict) or ans.get('root')!=root:raise SearchError('stale or unknown index root')
    hits=ans.get('hits');exact=ans.get('exact')
    if not isinstance(hits,list) or type(exact)!=bool:raise SearchError('malformed search response')
    ids=[]
    for hit in hits:
        if not isinstance(hit,list) or len(hit)!=2 or type(hit[0])!=int or hit[0]<0 or not isinstance(hit[1],(int,float)) or not math.isfinite(hit[1]):raise SearchError('malformed hit')
        ids.append(hit[0])
    if len(set(ids))!=len(ids) or len(hits)>topk:raise SearchError('duplicate/excess hit')
    return hits,exact

class FederatedSearch:
    def __init__(self,peers:list[Peer],mode='shards',timeout=5,replica_cursor=0):
        if mode not in ('shards','replicas'):raise ValueError('mode')
        self.peers=[p for p in peers if p.permit_search and p.role!='cache']
        if not self.peers:raise ValueError('no search peers')
        self.mode=mode;self.timeout=timeout;self.replica_cursor=replica_cursor
    def query(self,request):
        q,topk,root=validate_request(request)
        if self.mode=='replicas':
            # Each request charges one replica. Rotate across peers and try a
            # fallback only after an error. Never waste all replica CPU on one query.
            roster=sorted(self.peers,key=lambda x:(x.priority,x.name))
            for j in range(len(roster)):
                p=roster[(self.replica_cursor+j)%len(roster)]
                try:
                    hits,exact=validate_answer(Client(p,self.timeout).json('/v1/search','POST',request),root,topk)
                    return {'root':root,'hits':hits,'exact':exact,'peers':[p.name],'complete':True}
                except Exception:continue
            raise SearchError('all replicas failed')
        results={}
        with concurrent.futures.ThreadPoolExecutor(max_workers=min(32,len(self.peers))) as pool:
            fs={pool.submit(Client(peer,self.timeout).json,'/v1/search','POST',request):peer for peer in self.peers}
            for f in concurrent.futures.as_completed(fs):
                peer=fs[f]
                try:
                    hits,exact=validate_answer(f.result(),root,topk)
                    results[peer.name]=(hits,exact)
                except Exception:
                    continue
        if self.mode=='shards':
            if len(results)!=len(self.peers):raise SearchError('incomplete shard roster; refuse partial result')
            merged={}
            for hits,_ in results.values():
                for ident,score in hits:
                    if ident in merged and abs(merged[ident]-score)>1e-4:raise SearchError('inconsistent candidate ID across shards')
                    merged[ident]=score
            best=sorted(merged.items(),key=lambda v:(-v[1],v[0]))[:topk]
            return {'root':root,'hits':[[k,v] for k,v in best], 'exact':all(exact for _,exact in results.values()),'peers':sorted(results),'complete':True}

class NativeCP036Adapter:
    """Expose existing CP036 PersistentSearcher behind an authenticated HTTP peer API.

    Start native worker separately and load its frozen index manifest. Do not
    create/retrain an index at request time. Limited to native backend Top-10.
    """
    def __init__(self,searcher,root):self.searcher=searcher;self.root=root;self.lock=threading.RLock()
    def __call__(self,req):
        q,topk,root=validate_request(req)
        if root!=self.root:raise ValueError('stale root')
        if topk!=10:raise ValueError('native adapter currently supports Top-10')
        mode=req.get('mode','exact');probes=req.get('probes',32)
        if mode not in ('approx','exact'):raise ValueError('route')
        # Native coordinator uses one sqlite query-cache connection; serialize
        # its mutations across HTTP client threads without serializing peer hosts.
        with self.lock:results,_=self.searcher.search(q,mode,probes,use_cache=True)
        return {'root':self.root,'exact':mode=='exact','hits':[[int(ident),float(score)] for score,ident in results]}
