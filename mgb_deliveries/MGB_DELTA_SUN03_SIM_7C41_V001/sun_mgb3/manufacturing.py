"""CP008 additive lane-3 adapter; actual static manufacture, not universal simulation.
No imported archive execution or network access. RuntimeX records the real local
job in an isolated ephemeral ledger; the stable package receipt omits timings.
"""
from __future__ import annotations
import copy, hashlib, json, re, tempfile, zipfile, sqlite3
from pathlib import Path
from typing import TypedDict

class Residual(TypedDict):
    code: str
    target: str
    expected: str
    observed: str
    severity: str

class ManufacturingError(ValueError):
    def __init__(self, residuals: list[Residual]):
        self.residuals=residuals
        super().__init__('; '.join(f"{r['code']}:{r['target']}" for r in residuals))

RUNTIME_HASHES={'core.py':'89781b015cbe06ff774226b60af27f0b6058df9be7c952e779ce00b534412104','__init__.py':'f0b92fef50dcfb9e0473bab2d44d5faf0a7e588ecb1e2ee2fee9e2d71f207ab4'}
ROOT=Path(__file__).resolve().parent.parent
SCHEMA='sun.mgb3.manufacture/1'
MAX_PAGE=4*1024*1024
MAX_TOTAL=64*1024*1024

def sha(b: bytes)->str:return hashlib.sha256(b).hexdigest()
def digest(obj)->str:return sha(json.dumps(obj,sort_keys=True,ensure_ascii=False,allow_nan=False).encode())
def residual(code,target,expected,observed,severity='BLOCK') -> Residual:
    return dict(code=code,target=target,expected=expected,observed=observed,severity=severity)

def preflight(endpoint: dict, order: list[int]) -> dict:
    """Backward page obligations vs forward source/provider availability."""
    from compiler import PROVIDERS, simulate
    errors=[]
    def fail(c,t,e,o):errors.append(residual(c,t,e,o))
    if not isinstance(endpoint,dict) or endpoint.get('schema')!='sun.endpoint/1':
        return {'schema':SCHEMA,'ready':False,'residuals':[residual('SCHEMA','endpoint','sun.endpoint/1','missing/incompatible')],'bound_pages':0}
    profile=endpoint.get('profile'); pages=endpoint.get('pages')
    if not isinstance(profile,str) or profile not in PROVIDERS:fail('PROVIDER','profile','registered CP008 profile','missing/unknown')
    if not isinstance(pages,list) or not 1<=len(pages)<=1000:
        fail('PAGE_COUNT','pages','1..1000','outside bound or malformed')
        return {'schema':SCHEMA,'ready':False,'residuals':errors,'bound_pages':0}
    if not isinstance(order,(list,tuple)) or any(type(x) is not int for x in order) or sorted(order)!=list(range(len(pages))):
        fail('BACKWARD_CLOSURE','order','every page index exactly once','missing, duplicate or invalid index')
    available=set()
    for k in ('docs','images','tables','projections'):
        xs=endpoint.get(k)
        if not isinstance(xs,list) or any(not isinstance(x,dict) or not isinstance(x.get('id'),str) or not x['id'] for x in xs):
            fail('SOURCE_SHAPE',k,'list of nonempty source IDs','invalid');continue
        ids=[x['id'] for x in xs]
        if len(set(ids))!=len(ids):fail('DUPLICATE_SOURCE',k,'unique IDs within source category','duplicate')
        available.update(ids)
    paths=set();bound=0
    role_sources={'cover':('images',),'portfolio':('images',),'document':('docs',),'editorial':('docs',),'content':('docs',),'overview':('tables',),'table':('tables',),'projection':('projections',),'empty':()}
    for i,p in enumerate(pages):
        n=len(errors);target=f'page:{i}'
        if not isinstance(p,dict):fail('PAGE_SHAPE',target,'object','invalid');continue
        path=p.get('path')
        if not isinstance(path,str) or not re.fullmatch(r'pages/p[0-9]{4}\.html',path):fail('PAGE_PATH',target,'canonical local page path','invalid')
        elif path in paths:fail('DUPLICATE_PATH',target,'unique output path',path)
        else:paths.add(path)
        if not isinstance(p.get('title'),str):fail('PAGE_TITLE',target,'text','invalid')
        role=p.get('role')
        if not isinstance(role,str) or role not in role_sources:fail('ROLE',target,'supported CP008 page role','unknown')
        if not isinstance(profile,str) or p.get('provider')!=PROVIDERS.get(profile):fail('SOCKET',target,'matching CP008 provider','incompatible')
        items=p.get('items')
        if not isinstance(items,list) or any(not isinstance(x,str) for x in items):fail('ITEM_SHAPE',target,'source ID array','invalid')
        else:
            if len(items)!=len(set(items)):fail('DUPLICATE_ITEM',target,'unique source bindings','duplicate')
            missing=set(items)-available
            if missing:fail('UNBOUND_SOURCE',target,'all source IDs available',','.join(sorted(missing)))
            if isinstance(role,str) and role in role_sources:
                role_ids={x['id'] for k in role_sources[role] for x in endpoint.get(k,[]) if isinstance(x,dict) and isinstance(x.get('id'),str)} if all(isinstance(endpoint.get(k),list) for k in role_sources[role]) else set()
                if set(items)-role_ids:fail('SOURCE_ROLE',target,'source type accepted by page role','incompatible')
        if len(errors)==n:bound+=1
    if not errors:
        try:simulate(endpoint);digest(endpoint)
        except (ValueError,TypeError,KeyError,OverflowError) as exc:fail('LOCAL_CONTRACT','endpoint','CP008 binding + finite JSON','invalid:'+type(exc).__name__)
    gaps=endpoint.get('gaps')
    if not isinstance(gaps,list) or any(not isinstance(g,str) for g in gaps):fail('GAP_SHAPE','gaps','list of text obligations','invalid');gaps=[]
    return {'schema':SCHEMA,'ready':not errors,'bound_pages':bound,'residuals':errors+[residual('OPEN_REQUIREMENT','endpoint','native provider or owner-approved static limitation',g,'OPEN') for g in gaps]}

def verify_outputs(endpoint,members,worker_receipt):
    from workforce import inspect_render, digest as worker_digest
    from compiler import simulate
    expected={p['path'] for p in endpoint['pages']}
    if set(members)!=expected:raise ManufacturingError([residual('OUTPUT_SET','assemble','exact planned paths','missing/extra members')])
    if any(not isinstance(b,bytes) or len(b)>MAX_PAGE for b in members.values()) or sum(map(len,members.values()))>MAX_TOTAL:
        raise ManufacturingError([residual('OUTPUT_BUDGET','assemble','bounded byte members','invalid/oversize')])
    hashes={}
    for name,raw in sorted(members.items()):
        try:hashes[name]=inspect_render(raw)
        except (ValueError,UnicodeError) as exc:raise ManufacturingError([residual('OUTPUT_STRUCTURE',name,'CP008 static render contract',str(exc))]) from exc
    try:
        steps=worker_receipt['steps'];root=worker_digest(hashes)
        if steps[0]['task']!='bind' or steps[-1]['task']!='assemble' or steps[-1]['result']!={'page_count':len(members),'content_root':root}:raise ValueError('assemble mismatch')
        if any(s['receipt_sha256']!=worker_digest(s['result']) for s in steps):raise ValueError('step digest mismatch')
        groups={}
        for p in endpoint['pages']:
            groups.setdefault('render:'+p['role'],{})[p['path']]=hashes[p['path']]
        expected_steps={'bind':simulate(endpoint),'assemble':{'page_count':len(members),'content_root':root}}
        expected_steps.update({k:{'page_count':len(v),'content_root':worker_digest(v)} for k,v in groups.items()})
        if len(steps)!=len(expected_steps) or {s['task']:s['result'] for s in steps}!=expected_steps:raise ValueError('bind or render group mismatch')
    except (KeyError,TypeError,IndexError,ValueError) as exc:raise ManufacturingError([residual('OUTPUT_RECEIPT','assemble','matching CP008 step hashes and content root','invalid')]) from exc
    return hashes

def load_native_runtime():
    base=Path(__file__).parent/'vendor'/'runtimex'
    for name,expected in RUNTIME_HASHES.items():
        if sha((base/name).read_bytes())!=expected:raise ValueError('RuntimeX donor digest mismatch')
    from .vendor.runtimex.core import RuntimeX
    return RuntimeX

def _runtime_start(tmp:Path):
    RuntimeX=load_native_runtime()
    # Pin the real local provider files; this archive is registered, never run.
    archive=tmp/'SUN_CP008_STATIC_BUILD.zip'
    with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED) as z:
        for name in ('compiler.py','workforce.py','donors/spiral/vendor/sdk_graph_accuracy_v23/graph_planner.py'):
            z.write(ROOT/name,name)
    engine=RuntimeX(tmp/'runtime.sqlite')
    try:
        reg=engine.ingest_local_zip(archive);aid=reg['archive_id']
        engine.bind_adapter(aid);engine.start_project('SUN_SHADOW',mode='builder');engine.begin_job('static-render','SUN_SHADOW',aid,'build',worker='sun_cp008_static_renderer')
    except Exception:
        engine.close();raise
    return engine

def run(endpoint:dict,order:list[int]):
    """Same tuple interface as workforce.run; safe additive hook after owner approval.
    A missing native ledger does not block the already-supported local rendering.
    A bad scaffold, failed renderer or incorrect output never produces a candidate.
    """
    try:
        from workforce import run as local_run
        plan=preflight(endpoint,order)
    except ImportError as exc:raise ManufacturingError([residual('MISSING_LOCAL_PROVIDER','workforce','CP008 compiler and renderer','unavailable')]) from exc
    if not plan['ready']:raise ManufacturingError(plan['residuals'])
    endpoint=copy.deepcopy(endpoint);order=list(order)
    native={'status':'LOCAL_ONLY','scope':'Native RuntimeX ledger not attached; CP008 renderer still used'}
    extras=[]
    with tempfile.TemporaryDirectory(prefix='sun-mgb3-') as t:
        engine=None
        try:
            try:engine=_runtime_start(Path(t))
            except (OSError,ImportError,ValueError,RuntimeError,sqlite3.Error) as exc:
                extras.append(residual('NATIVE_LEDGER','RuntimeX','hash-pinned CP003 ready',type(exc).__name__,'OPEN'))
            try:
                members,workforce=local_run(endpoint,order)
                hashes=verify_outputs(endpoint,members,workforce)
            except Exception as exc:
                if engine is not None:
                    try:engine.end_job('static-render',quality=0,success=False)
                    except Exception:pass # Preserve the original blocking error.
                if isinstance(exc,ManufacturingError):raise
                raise ManufacturingError([residual('RENDER_FAILURE','workforce','completed local render',type(exc).__name__)]) from exc
            if engine is not None:
                # Binary contract result is not visual/semantic quality. No calibration.
                try:
                    engine.end_job('static-render',quality=1,success=True)
                    engine.end_project('SUN_SHADOW');s=engine.status('SUN_SHADOW')
                    if s['observations']!=1 or s['in_flight_jobs']!=0 or s['state']!='completed':raise ValueError('unexpected ledger state')
                    native={'status':'NATIVE_JOB_RECORDED','source':'RuntimeX CP003 core','project_state':s['state'],'observations':s['observations'],'in_flight_jobs':s['in_flight_jobs'],'bound_adapters':s['bound_adapter_count'],'scope':'Actual local static-render job, ephemeral ledger; quality=structural pass only'}
                except (OSError,ValueError,RuntimeError,sqlite3.Error) as exc:extras.append(residual('NATIVE_LEDGER','RuntimeX completion','one completed actual observation',type(exc).__name__,'OPEN'))
        finally:
            if engine is not None:engine.close()
    result={'schema':SCHEMA,'candidate_status':'STATIC_CANDIDATE','plan_sha256':digest(endpoint),'order':order,'page_hashes':hashes,'content_root':digest(hashes),'native_runtime':native,'residuals':plan['residuals']+extras,'scope':'Actual static HTML manufacture. No general coding simulator, visual quality score, dynamic application capability or external effects.'}
    result['receipt_sha256']=digest(result)
    workforce={**workforce,'manufacturing':result}
    return members,workforce
