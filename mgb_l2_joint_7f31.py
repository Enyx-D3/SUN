"""SUN CP008 additive typed joint bridge. A009/A012 provisional matcher;
original Seren7 CP001 registry and shadow runner reused, no effectful calls.
"""
from __future__ import annotations
import copy, hashlib, json, re
from dataclasses import dataclass, asdict
from pathlib import Path
from html.parser import HTMLParser
from donors.shadow_joint_cp001.engine import Joint, JointRegistry, ShadowRunner, EvidenceLevel
from compiler import PROVIDERS
from graph_bridge import backward_order

SCHEMA = 'sun.mgb.joint/1'
class JointResidual(ValueError):
    def __init__(self, residuals):
        self.residuals = residuals
        super().__init__(json.dumps(residuals, sort_keys=True))

def digest(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest()

@dataclass(frozen=True)
class Passport:
    provider: str
    profile: str
    input_type: str = 'sun.endpoint/1'
    output_type: str = 'sun.static-html/1'
    effect: str = 'read-only'
    qualification: str = 'bounded-local'
    artifact_sha256: str = ''

def local_passports():
    source = Path(__file__).with_name('compiler.py').read_bytes()
    h = hashlib.sha256(source).hexdigest()
    return tuple(Passport(p, k, artifact_sha256=h) for k,p in sorted(PROVIDERS.items()))

def reconcile(endpoint, graph, passports=None):
    """Pure candidate binding; every missing or incompatible obligation is explicit."""
    if not isinstance(endpoint, dict) or endpoint.get('schema') != 'sun.endpoint/1':
        raise JointResidual([{'code':'endpoint_schema'}])
    pages = endpoint.get('pages'); profile = endpoint.get('profile')
    if not isinstance(pages,list) or not 1 <= len(pages) <= 1000 or profile not in PROVIDERS:
        raise JointResidual([{'code':'endpoint_shape'}])
    if any(not isinstance(p,dict) or not isinstance(p.get('path'),str) or not re.fullmatch(r'pages/p[0-9]{4}\.html',p['path']) or not isinstance(p.get('items'),list) or not all(isinstance(i,str) for i in p['items']) for p in pages):
        raise JointResidual([{'code':'page_shape'}])
    if len({p['path'] for p in pages}) != len(pages):
        raise JointResidual([{'code':'duplicate_path'}])
    try:
        order = backward_order(graph)
        from donors.r1_graphos import snapshot_from_dict
        snap = snapshot_from_dict(graph['snapshot'])
        if snap.root != graph['root']: raise ValueError('root mismatch')
        nodes = {n.id:n for n in snap.nodes}
        if sorted(order) != list(range(len(pages))): raise ValueError('incomplete reachability')
        incoming={n.id:set() for n in snap.nodes}
        for edge in snap.edges: incoming[edge.dst].add(edge.src)
        for i,p in enumerate(pages):
            pid=f'page:{i}'; a=nodes[pid].attrs
            if any(a.get(k)!=p.get(k) for k in ('path','role','provider','items')): raise ValueError('page binding mismatch')
            required={'joint:'+str(p.get('provider'))}|{'source:'+s for s in p['items']}|{'brief:'+k for k in endpoint.get('fields',{})}
            if incoming[pid]!=required or pid not in incoming['endpoint']: raise ValueError('edge obligation mismatch')
    except (ValueError,KeyError,TypeError,AttributeError) as ex:
        raise JointResidual([{'code':'graph_mismatch','detail':str(ex)}]) from ex
    sources={x['id'] for k in ('docs','images','tables','projections') for x in endpoint.get(k,[]) }
    passports=local_passports() if passports is None else tuple(passports)
    trusted={p.provider:p for p in local_passports()}
    residuals=[]; bindings=[]
    for i in order:
        p=pages[i]; provider=p.get('provider'); path=p['path']
        matching=[x for x in passports if isinstance(x,Passport) and x.provider==provider and x.profile==profile and x==trusted.get(provider)]
        if provider!=PROVIDERS[profile] or len(matching)!=1:
            residuals.append({'code':'provider_missing_or_incompatible','page':path,'provider':provider})
        else: bindings.append({'page':path,'index':i,'passport':asdict(matching[0]),'sources':p['items'][:]})
        for s in sorted(set(p['items'])-sources): residuals.append({'code':'missing_source','page':path,'source':s})
    if residuals: raise JointResidual(residuals)
    return {'schema':SCHEMA,'endpoint_sha256':digest(endpoint),'graph_root':graph['root'],'bindings':bindings,'open_requirements':copy.deepcopy(endpoint.get('gaps',[])),'scope':'provisional exact local matcher, not native Perfect Glove'}

class _Shape(HTMLParser):
    def __init__(self): super().__init__(); self.main=0; self.heading=0; self.bad=0
    def handle_starttag(self,tag,attrs):
        self.main += tag=='main'; self.heading += tag=='h1'
        self.bad += tag in {'script','iframe','object','embed','form','base'} or any(k.lower().startswith('on') for k,v in attrs)

def _observe(raw):
    p=_Shape(); p.feed(raw.decode('utf-8')); p.close()
    return {'main':p.main,'heading_present':p.heading>=1,'forbidden':p.bad}

def run(endpoint, graph, passports=None, *, renderer=None):
    """Opt-in CP008 workforce adapter; read-only render, native joint shadow gate.
    No arbitrary provider execution, no commit, no approval bypass. Caller owns approval.
    """
    plan=reconcile(endpoint,graph,passports)
    from workforce import run as native_workforce
    members, receipt=(renderer or native_workforce)(endpoint,[b['index'] for b in plan['bindings']])
    expected={b['page'] for b in plan['bindings']}
    if set(members)!=expected: raise JointResidual([{'code':'output_members_mismatch'}])
    registry=JointRegistry(); shadow=ShadowRunner(); ids={}
    for n,b in enumerate(plan['bindings']):
        jid=f'J-SUN-{n:04d}'; ids[jid]=b['page']
        registry.add(Joint(jid,'Static output contract',lambda i,d:_observe(i['html']),input_contract=('html',)))
    checks=[]; failures=[]
    for jid in registry.schedule():
        path=ids[jid]
        r=shadow.run(registry.joints[jid],{'html':members[path]},expected={'main':1,'heading_present':True,'forbidden':0},evidence_level=EvidenceLevel.HOST_EXECUTED)
        # Native Factory.execute forwards RESIDUAL outputs. Fail closed here.
        if r.outcome!='PASS' or r.residual!=0:
            failures.append({'code':'shadow_residual','page':path,'outcome':r.outcome,'failure_class':r.failure_class,'actual':r.actual})
        else: checks.append({'page':path,'joint_id':jid,'evidence_level':r.evidence_level.value,'residual':r.residual,'sha256':hashlib.sha256(members[path]).hexdigest()})
    if failures: raise JointResidual(failures)
    return members,{**plan,'workforce':receipt,'shadow_checks':checks,'status':'bounded_static_pass','effect_count':0}
