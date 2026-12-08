"""CP060 snapshot-aware hybrid lexical+facet+vector result merger.
Makes NO mathematical exact-ANN claim when using approximate routing or post-filters.
Native backend callable follows CP036 NativeCP036Adapter request/answer schema.
"""
import json,sqlite3,threading,math
from .evidence import evidence_box

class VectorSourceMap:
 def __init__(self,path,objects):
  self.objects=objects;self.lock=threading.RLock()
  self.db=sqlite3.connect(path,check_same_thread=False)
  self.db.execute('PRAGMA journal_mode=WAL')
  self.db.execute('CREATE TABLE IF NOT EXISTS ids(vector_id INTEGER NOT NULL,index_root TEXT NOT NULL,logical_id TEXT NOT NULL,object_manifest_sha TEXT NOT NULL,PRIMARY KEY(vector_id,index_root))')
  self.db.commit()
 def bind(self,vector_id,index_root,logical_id):
  if type(vector_id)!=int or vector_id<0 or not isinstance(index_root,str) or len(index_root)!=64:raise ValueError('invalid vector/root')
  info=self.objects.get_manifest(logical_id)
  with self.lock:
   self.db.execute('INSERT OR REPLACE INTO ids VALUES(?,?,?,?)',(vector_id,index_root,logical_id,info['manifest_sha']));self.db.commit()
 def resolve(self,vector_id,index_root):
  row=self.db.execute('SELECT logical_id,object_manifest_sha FROM ids WHERE vector_id=? AND index_root=?',(vector_id,index_root)).fetchone()
  if row is None:return None
  try:
   m=self.objects.get_manifest(row[0])
   if m['manifest_sha']!=row[1]:return None
   return (row[0],m)
  except (KeyError,RuntimeError):return None
 def close(self):self.db.close()

class HybridQuery:
 def __init__(self,objects,fts,vector_map,vector_backend=None):
  self.objects=objects;self.fts=fts;self.vector_map=vector_map;self.vector_backend=vector_backend
 def query(self,text_query=None,vector=None,index_root=None,facets=None,topk=10,scope_prefixes=None,require_exact=False):
  if not text_query and vector is None:raise ValueError('specify text and/or vector')
  if type(topk)!=int or not 1<=topk<=100:raise ValueError('invalid topk')
  if scope_prefixes is not None and (not isinstance(scope_prefixes,list) or not scope_prefixes):raise ValueError('explicit non-empty scopes')
  if facets is not None and (not isinstance(facets,dict) or len(facets)>64):raise ValueError('invalid filters')
  def allowed(oid):return scope_prefixes is None or any(oid.startswith(p) for p in scope_prefixes)
  lexical=self.fts.search(text_query,facets,limit=topk*4) if text_query else []
  candidates={};sources=[]
  for rank,r in enumerate(lexical):
   oid=r['id']
   if not allowed(oid):continue
   candidates.setdefault(oid,{'score':0.,'routes':set(),'manifest_sha':r['manifest_sha']})
   candidates[oid]['score']+=1./(60+rank+1);candidates[oid]['routes'].add('lexical')
  vector_exact=False;vector_total=0;vector_kept=0
  if vector is not None:
   if self.vector_backend is None or not isinstance(index_root,str) or len(index_root)!=64:raise ValueError('vector backend/root unavailable')
   if not isinstance(vector,list) or not vector or any(not isinstance(x,(int,float)) or not math.isfinite(x) for x in vector):raise ValueError('invalid vector')
   v=self.vector_backend({'query':vector,'root':index_root,'topk':min(10,topk),'mode':'exact' if require_exact else 'approx'})
   if not isinstance(v,dict) or v.get('root')!=index_root or not isinstance(v.get('exact'),bool):raise RuntimeError('UNTRUSTED_VECTOR_ROOT')
   hits=v.get('hits');vector_exact=v['exact'];vector_total=len(hits)
   for rank,hit in enumerate(hits):
    if not isinstance(hit,list) or len(hit)!=2 or type(hit[0])!=int or not isinstance(hit[1],(int,float)) or not math.isfinite(hit[1]):raise RuntimeError('malformed vector hit')
    match=self.vector_map.resolve(hit[0],index_root)
    if match is None:continue
    oid,info=match
    if not allowed(oid):continue
    if facets is not None and any(info['manifest']['meta'].get('facets',{}).get(k)!=x for k,x in facets.items()):continue
    vector_kept+=1
    candidates.setdefault(oid,{'score':0.,'routes':set(),'manifest_sha':info['manifest_sha']})
    candidates[oid]['score']+=1./(60+rank+1);candidates[oid]['routes'].add('vector')
  items=sorted(candidates.items(),key=lambda z:(-z[1]['score'],z[0]))[:topk]
  out=[]
  for oid,detail in items:
   m=self.objects.get_manifest(oid)
   if m['manifest_sha']!=detail['manifest_sha']:continue
   record={'id':oid,'manifest_sha':m['manifest_sha'],'fusion_score':round(detail['score'],9),'routes':sorted(detail['routes'])}
   if 'lexical' in detail['routes']:
    # Exact range evidence is attached only when a literal query token occurs.
    size=m['manifest']['size']
    if size<=4*1024*1024:
     txt=self.objects.read_range(oid,0,size)
     term=str(text_query).split()[0].encode('utf8')
     pos=txt.lower().find(term.lower())
     if pos>=0:record['evidence']=evidence_box(self.objects,oid,pos,min(256,len(txt)-pos))
   out.append(record)
  if require_exact and vector is not None and (not vector_exact or vector_kept!=vector_total):
   raise RuntimeError('EXACT_VECTOR_REQUIREMENT_NOT_SATISFIED')
  # For a hybrid score union, absolute top-k exactness is undefined. Preserve route status.
  return {'results':out,'ranker':'reciprocal-rank-union','vector_input_exact':vector_exact,'vector_candidates':vector_total,'vector_source_valid':vector_kept,'fused_exact_topk_claim':False}
