"""T05 additive local maintenance socket; native CP064 bytes, provisional A008/Tick control.
No network, automatic publication, or native B2Build/Tick identity claim.
Trusted local caller must authenticate owner and independent gate outside this module.
"""
import hashlib, json, re, threading
from pathlib import Path
import sun, capsule_studio
from compiler import render_page
from graph_bridge import revise, impact
# Reuse CP008 import setup and exact donor; do not change donor source.
from asif_bridge import Lab, LOCK

SCHEMA='sun.maintenance.tick/1'
class Rejected(ValueError): pass

def sha(raw): return hashlib.sha256(raw).hexdigest()
def canonical(x): return json.dumps(x,sort_keys=True,separators=(',',':'),ensure_ascii=False).encode()
def ident(x): return sha(canonical(x))
def need(ok,msg):
    if not ok: raise Rejected(msg)
def project_id(p):
    need(isinstance(p,str) and re.fullmatch(r'[A-Za-z0-9_-]{1,80}',p),'INVALID_PROJECT')
    return p

def package(key):
    m,idx,parent=capsule_studio.snapshot(key)
    capsule_studio.lineage(key)
    return m,idx,parent

def source_inventory(key):
    m,_,_=package(key); brief=sun.BRIEFS[m['approval']]
    need(sun.digest(brief)==m['approval'],'BRIEF_HASH')
    result={}
    for x in brief['sources']:
        name,h=x['name'],x['sha256']; need(name not in result,'AMBIGUOUS_SOURCE_NAME')
        need(sha(sun.FILES[h])==h,'SOURCE_HASH')
        result[name]=h
    return result

def detect_changes(key,observed):
    """Observed is a complete mapping of source names to actual bytes (not claimed digests)."""
    need(isinstance(observed,dict) and len(observed)<=100,'INVALID_OBSERVATIONS')
    need(all(isinstance(n,str) and sun.valid_name(n) and '/' not in n and isinstance(v,bytes) and len(v)<=sun.MAX_UPLOAD for n,v in observed.items()),'INVALID_OBSERVATION')
    need(sum(map(len,observed.values()))<=sun.MAX_TOTAL,'SOURCE_BUDGET')
    before=source_inventory(key); after={n:sha(v) for n,v in observed.items()}
    changes=[{'name':n,'before':before.get(n),'after':after.get(n),'kind':'added' if n not in before else 'removed' if n not in after else 'modified'} for n in sorted(before.keys()|after.keys()) if before.get(n)!=after.get(n)]
    m,_,_=package(key); ep=json.loads(sun.read_member(key,'endpoint.json'))
    ids={s['id'] for s in ep.get('inventory',[]) if s.get('parent_sha256') in {x['before'] for x in changes if x['before']}}
    pages=[p['path'] for p in m['pages'] if ids.intersection(p.get('items',[]))]
    return {'schema':'sun.maintenance.change/1','base':key,'changes':changes,'direct_page_hints':pages,'requires_rebrief':bool(changes),'automatic_commit':False,'scope':'direct hints only; shared brief obligations require re-evaluation'}

def patch_gate(base,candidate,n,title,body):
    """Independent code path from patch writer: compare exact rendered bytes, graph and scope."""
    bm,bi,_=package(base); cm,ci,parent=package(candidate)
    need(type(n)==int and 0<=n<len(bm['pages']),'INVALID_PAGE')
    path=bm['pages'][n]['path']
    need(parent==base and cm.get('approval')==bm.get('approval'),'WRONG_PARENT')
    expected=json.loads(json.dumps(bm)); expected['pages'][n]['title']=title
    expected['parent']=base; expected['change']={'kind':'explicit-owner-static-page-replacement','path':path}
    need(cm==expected,'MANIFEST_SCOPE')
    ep=json.loads(sun.read_member(base,'endpoint.json')); page=cm['pages'][n]
    raw=render_page(ep,page,override=body)
    ep['pages'][n]=page.copy(); ep['pages'][n]['owner_override']=True
    g=revise(sun.GRAPHS[base],n,title,raw)
    expected_index=dict(bi); expected_index.update({path:sha(raw),'endpoint.json':sha(json.dumps(ep).encode()),'graph.json':sha(json.dumps(g).encode())})
    need(ci==expected_index and canonical(sun.GRAPHS[candidate])==canonical(g),'OUT_OF_SCOPE_OR_WRONG_OUTPUT')
    need(sun.read_member(candidate,path)==raw,'RENDER_MISMATCH')
    return {'schema':'sun.maintenance.local-gate/1','base':base,'candidate':candidate,'changed_members':sorted(p for p in ci if ci[p]!=bi[p]),'page':path,'affected':json.loads(canonical(impact(sun.GRAPHS[base],n))),'scope':'same-process structural and deterministic render comparison; not A101 independent certification'}

def refresh_gate(base,candidate):
    """Source-update boundary: a separately approved fresh manufacture, never an automatic patch."""
    bm,bi,_=package(base); cm,ci,parent=package(candidate)
    need(parent is None and candidate!=base,'FRESH_MANUFACTURE_REQUIRED')
    capsule_studio.authorized_zip(candidate)
    before=source_inventory(base); after=source_inventory(candidate)
    cb=sun.BRIEFS[cm['approval']]
    observed={x['name']:sun.FILES[x['sha256']] for x in cb['sources']}
    report=detect_changes(base,observed)
    need(bool(report['changes']),'NO_SOURCE_CHANGE')
    return {'schema':'sun.maintenance.refresh-gate/1','base':base,'candidate':candidate,'change_report':report,
            'unchanged_members':sorted(p for p in bi.keys()&ci.keys() if bi[p]==ci[p]),
            'changed_members':sorted(p for p in bi.keys()|ci.keys() if bi.get(p)!=ci.get(p)),
            'scope':'full fresh approved manufacture; semantic incremental re-evaluation remains open'}

def pin_in_transaction(c,key):
    """Recheck exact stored bytes under the same local SQLite write reservation as head CAS."""
    def get(ns,k,raw=False):
        r=c.execute('SELECT value FROM kv WHERE namespace=? AND key=?',(ns,k)).fetchone()
        need(r is not None,'PIN_MISSING:'+ns);return r[0] if raw else json.loads(r[0])
    m=get('manifests',key); idx=get('indexes',key); v=get('versions',key)
    need(sun.digest({'manifest':m,'index':idx,'parent':v['parent']})==key,'PIN_IDENTITY')
    for p,h in idx.items():need(sha(get('objects',h,True))==h,'PIN_MEMBER')
    need(get('graphs',key)==json.loads(get('objects',idx['graph.json'],True)),'PIN_GRAPH')
    b=get('approved_briefs',m['approval']);need(sun.digest(b)==m['approval'],'PIN_BRIEF')
    for x in b['sources']:need(sha(get('sources',x['sha256'],True))==x['sha256'],'PIN_SOURCE')
    # Bind the receipt to the original approved plan, not merely to its presence.
    ancestor=key; seen=set()
    while True:
        need(ancestor not in seen and len(seen)<200,'PIN_ANCESTRY');seen.add(ancestor)
        am=get('manifests',ancestor); ai=get('indexes',ancestor); av=get('versions',ancestor)
        need(sun.digest({'manifest':am,'index':ai,'parent':av['parent']})==ancestor and am['approval']==m['approval'],'PIN_ANCESTOR')
        if av['parent'] is None:
            ep=get('objects',ai['endpoint.json'],True);need(sha(ep)==ai['endpoint.json'],'PIN_ENDPOINT')
            need(get('approvals',m['approval'])=={'plan_sha256':sun.digest(json.loads(ep))},'PIN_PLAN_APPROVAL');break
        ancestor=av['parent']
    return m,idx,v

class NativeArchive:
    """Exact CP064 PagedObjects with pinned historical manifests. Single local writer domain."""
    def __init__(self,root): self.root=Path(root)
    def _put(self,lab,raw):
        h=sha(raw); lid='sun/maintenance/'+h
        try: p=lab.obj.get_manifest(lid)
        except KeyError:
            lab.obj.create(lid,raw,meta={'sha256':h,'type':'sun-maintenance-exact'})
            p=lab.obj.get_manifest(lid)
        ref={'logical_id':lid,'manifest_sha':p['manifest_sha'],'size':len(raw),'sha256':h}
        need(self._read(lab,ref)==raw,'NATIVE_REPLAY_MISMATCH')
        return ref
    def _read(self,lab,ref):
        need(ref['logical_id']=='sun/maintenance/'+ref['sha256'],'NATIVE_REF_MISMATCH')
        raw=lab.obj.read_historical(ref['logical_id'],ref['manifest_sha'],0,ref['size'])
        need(sha(raw)==ref['sha256'],'NATIVE_HASH_MISMATCH'); return raw
    def stage(self,key):
        m,idx,parent=package(key)
        with LOCK:
            lab=Lab(self.root,'sun-maintenance')
            try:
                refs={p:self._put(lab,sun.read_member(key,p)) for p in sorted(idx)}
                doc={'schema':'sun.maintenance.archive/1','key':key,'manifest':m,'parent':parent,'index':idx,'refs':refs}
                return self._put(lab,canonical(doc))
            finally: lab.close()
    def read(self,root,path=None,expected_key=None):
        with LOCK:
            lab=Lab(self.root,'sun-maintenance')
            try:
                doc=json.loads(self._read(lab,root)); idx=doc['index']
                need(doc['schema']=='sun.maintenance.archive/1' and sun.digest({'manifest':doc['manifest'],'index':idx,'parent':doc['parent']})==doc['key'],'ARCHIVE_ROOT_MISMATCH')
                need(expected_key is None or doc['key']==expected_key,'WRONG_ARCHIVE_ROOT')
                need(set(doc['refs'])==set(idx),'ARCHIVE_INDEX_MISMATCH')
                if path is not None:
                    need(path in idx,'MISSING_MEMBER'); raw=self._read(lab,doc['refs'][path]);need(sha(raw)==idx[path],'ARCHIVE_MEMBER_MISMATCH');return raw
                for p in idx: need(sha(self._read(lab,doc['refs'][p]))==idx[p],'ARCHIVE_MEMBER_MISMATCH')
                return doc
            finally: lab.close()

class Maintenance:
    def __init__(self,archive=None):
        self.archive=archive or NativeArchive(sun.DB.parent/(sun.DB.name+'.maintenance-asif'))
        with sun.db() as c:
            c.execute('CREATE TABLE IF NOT EXISTS t05_heads (project TEXT PRIMARY KEY, package TEXT NOT NULL, generation INTEGER NOT NULL, epoch INTEGER NOT NULL, archive TEXT NOT NULL)')
            c.execute('CREATE TABLE IF NOT EXISTS t05_ticks (id TEXT PRIMARY KEY, project TEXT NOT NULL, body TEXT NOT NULL, decision TEXT, receipt TEXT)')
            c.execute('CREATE TABLE IF NOT EXISTS t05_history (project TEXT, generation INTEGER, package TEXT, archive TEXT, event TEXT, PRIMARY KEY(project,generation))')
    def _head(self,c,p):
        row=c.execute('SELECT package,generation,epoch,archive FROM t05_heads WHERE project=?',(project_id(p),)).fetchone()
        need(row is not None,'UNKNOWN_PROJECT')
        return dict(package=row[0],generation=row[1],epoch=row[2],archive=json.loads(row[3]))
    def head(self,p):
        with sun.db() as c:return self._head(c,p)
    def initialize(self,p,key):
        project_id(p); capsule_studio.authorized_zip(key); root=self.archive.stage(key)
        self.archive.read(root,expected_key=key)
        with sun.db() as c:
            c.execute('BEGIN IMMEDIATE'); r=c.execute('SELECT package FROM t05_heads WHERE project=?',(p,)).fetchone()
            if r is None:
                pin_in_transaction(c,key)
                c.execute('INSERT INTO t05_heads VALUES (?,?,?,?,?)',(p,key,0,0,canonical(root)))
                c.execute('INSERT INTO t05_history VALUES (?,?,?,?,?)',(p,0,key,canonical(root),'initialize'))
            else: need(r[0]==key,'PROJECT_ALREADY_INITIALIZED')
            return self._head(c,p)
    def _tick(self,p,head,body):
        t={'schema':SCHEMA,'project':p,'base':head['package'],'generation':head['generation'],'epoch':head['epoch'],**body}; tid=ident(t)
        with sun.db() as c:
            c.execute('BEGIN IMMEDIATE'); need(self._head(c,p)==head,'STALE_HEAD')
            c.execute('INSERT OR IGNORE INTO t05_ticks (id,project,body) VALUES (?,?,?)',(tid,p,canonical(t)))
        return {'id':tid,**t}
    def propose_patch(self,p,n,title,body,*,expected=None):
        h=self.head(p); need(expected is None or h['package']==expected,'STALE_HEAD'); need(type(n)==int and isinstance(title,str) and isinstance(body,str),'INVALID_PATCH')
        candidate=sun.patch_page(h['package'],n,title,body)
        gate=patch_gate(h['package'],candidate,n,title,body)
        need(candidate!=h['package'],'NO_CHANGE')
        return self._tick(p,h,{'kind':'patch','candidate':candidate,'patch':{'n':n,'title':title,'body':body},'gate':gate,'action_options':['approve','reject','defer']})
    def propose_refresh(self,p,approved_new_key):
        h=self.head(p);gate=refresh_gate(h['package'],approved_new_key)
        return self._tick(p,h,{'kind':'refresh','candidate':approved_new_key,'gate':gate,'action_options':['approve','reject','defer']})
    def pending(self,p):
        h=self.head(p);out=[]
        with sun.db() as c:
            for tid, in c.execute('SELECT id FROM t05_ticks WHERE project=? AND decision IS NULL ORDER BY id',(p,)):
                t,_,_=self._load(c,tid)
                if (t['base'],t['generation'],t['epoch'])==(h['package'],h['generation'],h['epoch']):out.append({'id':tid,**t})
        return out
    def propose_rollback(self,p,generation):
        h=self.head(p);need(type(generation)==int and 0<=generation<h['generation'],'INVALID_ROLLBACK_GENERATION')
        with sun.db() as c:r=c.execute('SELECT package,archive FROM t05_history WHERE project=? AND generation=?',(p,generation)).fetchone()
        need(r is not None and r[0]!=h['package'],'INVALID_ROLLBACK_TARGET')
        self.archive.read(json.loads(r[1]),expected_key=r[0]); capsule_studio.authorized_zip(r[0])
        return self._tick(p,h,{'kind':'rollback','candidate':r[0],'target_generation':generation,'target_archive':json.loads(r[1]),'action_options':['approve','reject','defer']})
    def _load(self,c,tid):
        row=c.execute('SELECT body,decision,receipt FROM t05_ticks WHERE id=?',(tid,)).fetchone(); need(row is not None,'UNKNOWN_TICK')
        t=json.loads(row[0]); need(ident(t)==tid,'TICK_HASH'); return t,row[1],json.loads(row[2]) if row[2] else None
    def decide(self,tid,expected_candidate,decision):
        """Exact owner decision; trusted local caller only. Replay returns same receipt."""
        need(decision in ('approve','reject','defer'),'INVALID_DECISION')
        with sun.db() as c:t,prior,receipt=self._load(c,tid)
        need(t['candidate']==expected_candidate,'CANDIDATE_MISMATCH')
        if prior is not None:
            need(prior==decision,'DECISION_ALREADY_FINAL');return receipt
        if decision=='defer':return {'tick':tid,'decision':'defer','committed':False}
        root=None; approval=None
        if decision=='approve':
            if t['kind']=='patch':
                need(patch_gate(t['base'],t['candidate'],**t['patch'])==t['gate'],'GATE_MISMATCH')
                approval=capsule_studio.revision_record(t['candidate']);root=self.archive.stage(t['candidate'])
            elif t['kind']=='refresh':
                need(refresh_gate(t['base'],t['candidate'])==t['gate'],'REFRESH_GATE_MISMATCH');root=self.archive.stage(t['candidate'])
            elif t['kind']=='rollback':
                root=t['target_archive'];self.archive.read(root,expected_key=t['candidate']);capsule_studio.authorized_zip(t['candidate'])
            else:raise Rejected('UNKNOWN_TICK_KIND')
            self.archive.read(root,expected_key=t['candidate'])
        with sun.db() as c:
            c.execute('BEGIN IMMEDIATE'); current,prior,receipt=self._load(c,tid)
            need(current==t,'TICK_CHANGED')
            if prior is not None:
                need(prior==decision,'DECISION_ALREADY_FINAL');return receipt
            h=self._head(c,t['project']);need((h['package'],h['generation'],h['epoch'])==(t['base'],t['generation'],t['epoch']),'STALE_OR_REVOKED')
            gen=h['generation']; out={'schema':'sun.maintenance.receipt/1','tick':tid,'decision':decision,'committed':decision=='approve','generation':gen,'package':h['package']}
            if decision=='approve':
                pin_in_transaction(c,t['base']);pin_in_transaction(c,t['candidate'])
                # Same CP008 SQLite transaction for exact revision authorization, authority and history.
                if approval is not None:c.execute('INSERT OR IGNORE INTO kv VALUES (?,?,?)',('revision_approvals',t['candidate'],json.dumps(approval)))
                if approval is not None:
                    actual=c.execute('SELECT value FROM kv WHERE namespace=? AND key=?',('revision_approvals',t['candidate'])).fetchone()
                    need(json.loads(actual[0])==approval,'APPROVAL_CONFLICT')
                gen+=1; updated=c.execute('UPDATE t05_heads SET package=?,generation=?,archive=? WHERE project=? AND package=? AND generation=? AND epoch=?',(t['candidate'],gen,canonical(root),t['project'],t['base'],t['generation'],t['epoch']))
                need(updated.rowcount==1,'CAS_FAILED')
                c.execute('INSERT INTO t05_history VALUES (?,?,?,?,?)',(t['project'],gen,t['candidate'],canonical(root),tid));out.update(generation=gen,package=t['candidate'])
            c.execute('UPDATE t05_ticks SET decision=?,receipt=? WHERE id=?',(decision,canonical(out),tid));return out
    def revoke_pending(self,p,expected_epoch):
        """Trusted owner can invalidate all prior undecided ticks without changing accepted package."""
        need(type(expected_epoch)==int,'INVALID_EPOCH')
        with sun.db() as c:
            c.execute('BEGIN IMMEDIATE'); h=self._head(c,p);need(h['epoch']==expected_epoch,'STALE_EPOCH')
            c.execute('UPDATE t05_heads SET epoch=epoch+1 WHERE project=?',(p,));return self._head(c,p)
    def recover_member(self,p,path,generation=None):
        h=self.head(p)
        if generation is not None:
            need(type(generation)==int and generation>=0,'INVALID_GENERATION')
            with sun.db() as c:r=c.execute('SELECT package,archive FROM t05_history WHERE project=? AND generation=?',(p,generation)).fetchone()
            need(r is not None,'UNKNOWN_GENERATION');h={'package':r[0],'archive':json.loads(r[1])}
        return self.archive.read(h['archive'],path,expected_key=h['package'])
