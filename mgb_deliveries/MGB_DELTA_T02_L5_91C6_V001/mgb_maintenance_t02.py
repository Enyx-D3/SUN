"""SUN CP008 additive A008/A220 maintenance port. Reuses P1 compatibility store.
Trusted local owner caller only: no remote authentication or shared Tick transport.
Do not expose these calls to unauthenticated HTTP. Linux single-host lock wrapper.
"""
from contextlib import contextmanager
from pathlib import Path
import hashlib, json, fcntl, re
import sun, capsule_studio as capsule
from donors.living_p1.asif.living_store import LivingASIFStore

SCHEMA='sun.mgb.maintenance/1'
HEX=re.compile(r'[0-9a-f]{64}\Z')
IDENT=re.compile(r'[A-Za-z0-9_-]{1,80}\Z')
def require(ok,message):
    if not ok: raise ValueError(message)
def ident(x):
    require(isinstance(x,str) and IDENT.fullmatch(x),'Invalid project/request identity');return x
def revision(x):
    require(isinstance(x,str) and HEX.fullmatch(x),'Invalid revision');return x
def put(k,v):return {'kind':'put','key':k,'value':v}

class Maintenance:
    def __init__(self,root,project):
        self.root=Path(root).resolve();self.root.mkdir(parents=True,exist_ok=True)
        self.prefix='sun:'+ident(project)+':'
    @contextmanager
    def _store(self):
        # Serialize cooperating local processes, reopen donor after locking.
        with (self.root/'.sun-maintenance.lock').open('a+b') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX)
            wal=self.root/'WAL.jsonl'
            # The donor tolerates a torn tail on read but appending after it is unsafe.
            # Fail closed until operator recovery; do not silently discard bytes.
            if wal.exists() and wal.stat().st_size:
                with wal.open('rb') as f:
                    f.seek(-1,2);require(f.read()==b'\n','Torn WAL tail; repair required before write')
                    f.seek(0)
                    for line in f:
                        if line.strip(): json.loads(line)  # reject even newline-terminated malformed final record
            yield LivingASIFStore(self.root)
    def _key(self,k):return self.prefix+k
    def _get(self,s,k):return s.get(self._key(k))
    def _put(self,k,v):return put(self._key(k),v)
    def _head(self,s):
        h=self._get(s,'head');require(h is not None,'Project not initialized');return h
    def _record(self,s,rev):
        r=self._get(s,'accepted:'+revision(rev));require(r is not None,'Revision not accepted in this project');return r
    def initialize(self,root_revision):
        root_revision=revision(root_revision);capsule.lineage(root_revision)
        m,idx,parent=capsule.snapshot(root_revision);require(parent is None,'Initialize only from approved original')
        with self._store() as s:
            old=self._get(s,'head')
            if old is not None:
                require(old['root']==root_revision,'Project already initialized with different root');return old
            head={'schema':SCHEMA,'root':root_revision,'revision':root_revision,'epoch':0,'sequence':0}
            s.commit([self._put('head',head),self._put('accepted:'+root_revision,{'revision':root_revision,'index':sun.digest(idx),'sequence':0})]);return head
    def head(self):
        with self._store() as s:return self._head(s)
    def stage_patch(self,expected,page,title,body,request_id):
        request_id=ident(request_id);expected=revision(expected)
        require(type(page) is int and isinstance(title,str) and isinstance(body,str),'Invalid patch input')
        spec={'base':expected,'page':page,'title':title,'body_sha256':hashlib.sha256(body.encode()).hexdigest()}
        with self._store() as s:
            h=self._head(s);existing=self._get(s,'proposal:'+request_id)
            if existing is not None:
                require(existing['kind']=='patch' and existing.get('spec')==spec,'Request ID reused with different patch');return existing
            require(h['revision']==expected,'Stale base')
            capsule.lineage(expected)
            child=sun.patch_page(expected,page,title,body)
            cm,ci,parent=capsule.snapshot(child);pm,pi,_=capsule.snapshot(expected)
            path=pm['pages'][page]['path']; changed=sorted(k for k in ci if ci[k]!=pi.get(k))
            require(parent==expected and set(ci)==set(pi) and set(changed)<={path,'graph.json','endpoint.json'},'Scope mismatch')
            require(all(cm['pages'][i]==p for i,p in enumerate(pm['pages']) if i!=page),'Unrelated page changed')
            capsule.lineage(child)
            proposal={'schema':SCHEMA,'id':request_id,'kind':'patch','base':expected,'candidate':child,'epoch':h['epoch'],'sequence':h['sequence'],'spec':spec,'changed_members':changed,'candidate_index':sun.digest(ci),'status':'pending'}
            proposal['pin']=sun.digest(proposal)
            s.commit([self._put('proposal:'+request_id,proposal)]);return proposal
    def stage_rollback(self,expected,target,request_id):
        expected=revision(expected);target=revision(target);request_id=ident(request_id)
        with self._store() as s:
            h=self._head(s);old=self._get(s,'proposal:'+request_id)
            if old is not None:
                require(old['kind']=='rollback' and old['base']==expected and old['candidate']==target,'Request ID conflict');return old
            require(h['revision']==expected and expected!=target,'Stale base or no-op rollback')
            r=self._record(s,target);m,idx,_=capsule.snapshot(target);capsule.lineage(target)
            require(sun.digest(idx)==r['index'],'Accepted target mismatch')
            p={'schema':SCHEMA,'id':request_id,'kind':'rollback','base':expected,'candidate':target,'epoch':h['epoch'],'sequence':h['sequence'],'candidate_index':sun.digest(idx),'status':'pending'};p['pin']=sun.digest(p)
            s.commit([self._put('proposal:'+request_id,p)]);return p
    def decide(self,request_id,pin,decision):
        """Explicit owner decision via trusted caller; durable idempotent result."""
        request_id=ident(request_id);revision(pin);require(decision in ('approve','reject'),'Unknown decision')
        with self._store() as s:
            p=self._get(s,'proposal:'+request_id);require(p is not None and p['pin']==pin,'Exact proposal pin required')
            require(sun.digest({k:v for k,v in p.items() if k!='pin'})==pin,'Proposal integrity mismatch')
            prior=self._get(s,'decision:'+request_id)
            if prior is not None:
                require(prior['decision']==decision and prior['pin']==pin,'Conflicting repeated decision');return prior
            h=self._head(s);require((h['revision'],h['epoch'],h['sequence'])==(p['base'],p['epoch'],p['sequence']),'Stale or revoked proposal')
            record={'schema':SCHEMA,'id':request_id,'pin':pin,'decision':decision,'kind':p['kind'],'candidate':p['candidate'],'base':p['base'],'epoch':h['epoch'],'sequence':h['sequence']}
            ops=[]
            if decision=='approve':
                _,idx,_=capsule.snapshot(p['candidate']);capsule.lineage(p['candidate']);require(sun.digest(idx)==p['candidate_index'],'Candidate integrity mismatch')
                if p['kind']=='rollback':self._record(s,p['candidate'])
                h={**h,'revision':p['candidate'],'sequence':h['sequence']+1};record['sequence']=h['sequence']
                ops.extend([self._put('head',h),self._put('accepted:'+p['candidate'],{'revision':p['candidate'],'index':p['candidate_index'],'sequence':h['sequence']})])
            ops.append(self._put('decision:'+request_id,record));s.commit(ops);return record
    def revoke_pending(self,expected_epoch):
        require(type(expected_epoch) is int,'Invalid epoch')
        with self._store() as s:
            h=self._head(s);require(h['epoch']==expected_epoch,'Stale epoch');h={**h,'epoch':h['epoch']+1};s.commit([self._put('head',h)]);return h
    def export_current(self,expected):
        """Only this port enforces the accepted head; CP008 legacy routes remain separate."""
        with self._store() as s:
            h=self._head(s);require(h['revision']==revision(expected),'Expected accepted head required')
            r=self._record(s,expected);_,idx,parent=capsule.snapshot(expected);require(sun.digest(idx)==r['index'],'Accepted index mismatch')
            # Project approval already durable; mirror exact CP008 receipt idempotently.
            if parent is not None:capsule.approve_revision(expected,expected)
            return capsule.authorized_zip(expected)
    def assess_sources(self,expected,new_sources):
        """Read-only full source inventory comparison; never promotes new content."""
        from donors.r1_graphos import snapshot_from_dict,dependency_blast_radius
        require(isinstance(new_sources,list) and len(new_sources)<=100,'Invalid source inventory')
        def inventory(items):
            out={}
            for item in items:
                require(isinstance(item,dict),'Invalid source item')
                name=item.get('name');h=item.get('sha256')
                require(isinstance(name,str) and sun.valid_name(name) and '/' not in name,'Invalid source name')
                revision(h);require(name not in out,'Ambiguous duplicate source name')
                require(h in sun.FILES and hashlib.sha256(sun.FILES[h]).hexdigest()==h,'Missing or mismatched source bytes')
                out[name]=h
            return out
        with self._store() as s:
            head=self._head(s);require(head['revision']==revision(expected),'Stale base')
            m,_,_=capsule.snapshot(expected);capsule.lineage(expected)
            old=inventory(sun.BRIEFS[m['approval']]['sources']);new=inventory(new_sources)
            added=sorted(new.keys()-old.keys());removed=sorted(old.keys()-new.keys());modified=sorted(k for k in old.keys()&new.keys() if old[k]!=new[k])
            hashes={old[k] for k in removed+modified};g=snapshot_from_dict(sun.GRAPHS[expected]['snapshot'])
            starts=tuple(n.id for n in g.nodes if n.kind=='source' and n.attrs.get('parent_sha256') in hashes)
            impact=dependency_blast_radius(g,starts);affected=set(impact['affected_nodes'])
            # Additions or unrepresented old sources require fresh endpoint planning.
            mapped={n.attrs.get('parent_sha256') for n in g.nodes if n.id in starts}
            full=bool(added or hashes-mapped)
            return {'schema':SCHEMA,'base':expected,'added':added,'removed':removed,'modified':modified,'affected_pages':sorted(n.attrs['path'] for n in g.nodes if n.id in affected and n.kind=='artifact'),'full_replan_required':full,'source_changes_require_new_brief_approval':bool(added or removed or modified),'scope':'existing graph impact only; no automatic regeneration or source authorization'}
    def flush(self):
        with self._store() as s:return s.flush()
