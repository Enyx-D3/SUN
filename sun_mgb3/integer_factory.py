"""Bounded native Codefactory CP004 -> Code Runner v0.4.0 seam.
Only validated integer-DAG IR and numeric fixtures enter the recovered emitter.
No arbitrary source code, imported archive execution, package installs or deployment.
The product is a standalone, fixture-bound JS verifier, not a browser app or API.
"""
from __future__ import annotations
import hashlib, importlib.util, json, re, sys, tempfile, threading
from pathlib import Path
from .manufacturing import ManufacturingError, residual, digest, sha

MOD=65521
SCHEMA='brain2.graphos.ir.v1'
PORT='sun.mgb3.integer_factory/1'
VENDOR=Path(__file__).resolve().parent/'vendor'
PINNED={
 'codefactory/cp003_graphos_factory_job.py':'b11282b1c029cfff206dea0c96036529fec9c67d364ab68e21b304342a9a6387',
 'codefactory/cp004_emit_js.py':'5c77621062c84c595cedab36a2faaaad21e196d1a2dc0c3a0060eb8716286405',
 'brain2_runner/__init__.py':'e364931a8afff672985ee99f795e6d8b20ff33c55d71d757ec211ec6689b3c19',
 'brain2_runner/policy.py':'e6bbaad91450d71d57bc97747ad343872627d685fe0171e1a5ab1f4bb73c4a1c',
 'brain2_runner/receipts.py':'501bb6f8c126f76a20621a41014351bbe4dcbb20d48060ba476f636389234f9f',
 'brain2_runner/runner.py':'cd178e5965c2648bb82fe91796cbb747fd21d789e67e5c0b00e36a8c665ec461'}
LOCK=threading.Lock()
ARITY={'add':2,'sub':2,'mul':2,'xor':2,'min':2,'max':2,'lt':2,'select':3}

def fail(code,target,expected,observed):raise ManufacturingError([residual(code,target,expected,observed)])

def validate(graph,cases):
    if not isinstance(graph,dict) or set(graph)!={'schema','nodes','outputs'} or graph['schema']!=SCHEMA:fail('IR_SCHEMA','graph',SCHEMA,'incompatible')
    nodes=graph['nodes']; outputs=graph['outputs']
    if not isinstance(nodes,list) or not 1<=len(nodes)<=1000:fail('IR_NODE_BUDGET','nodes','1..1000','invalid')
    seen=set();width=0
    for i,n in enumerate(nodes):
        target=f'node:{i}'
        if not isinstance(n,dict) or not isinstance(n.get('id'),str) or not re.fullmatch(r'[A-Za-z][A-Za-z0-9_]{0,39}',n['id']) or n['id'] in seen:fail('IR_ID',target,'unique bounded identifier','invalid')
        op=n.get('op')
        if not isinstance(op,str):fail('IR_OP',target,'known operation','invalid')
        if op=='const':
            if set(n)!={'id','op','value'} or type(n['value']) is not int or not 0<=n['value']<MOD:fail('IR_CONSTANT',target,'integer 0..65520','invalid')
        elif op=='input':
            if set(n)!={'id','op','index'} or type(n['index']) is not int or not 0<=n['index']<32:fail('IR_INPUT',target,'integer index 0..31','invalid')
            width=max(width,n['index']+1)
        elif op in ARITY:
            if set(n)!={'id','op','args'} or not isinstance(n['args'],list) or len(n['args'])!=ARITY[op] or any(not isinstance(a,str) or a not in seen for a in n['args']):fail('IR_EDGE',target,'backward-only references and exact arity','incompatible')
        else:fail('IR_OP',target,'allowed arithmetic/selection op','unknown')
        seen.add(n['id'])
    if not isinstance(outputs,list) or not 1<=len(outputs)<=32 or any(not isinstance(x,str) or x not in seen for x in outputs):fail('IR_OUTPUT','outputs','1..32 resolved IDs','invalid')
    if not isinstance(cases,list) or not 1<=len(cases)<=256:fail('FIXTURE_BUDGET','cases','1..256','invalid')
    for i,row in enumerate(cases):
        if not isinstance(row,list) or len(row)!=width or any(type(x) is not int or not 0<=x<2**64 for x in row):fail('FIXTURE_TYPE',f'case:{i}',f'{width} uint64 values','invalid')
    return width

def independent(graph,row):
    """Small separate exact oracle; does not invoke recovered optimizer or emitter."""
    v={}
    for n in graph['nodes']:
        o=n['op']; name=n['id']
        if o=='const': value=n['value']
        elif o=='input':value=row[n['index']]%65521
        else:
            a,b,*tail=[v[x] for x in n['args']]
            if o=='add':value=(a+b)%65521
            elif o=='sub':value=(a-b)%65521
            elif o=='mul':value=(a*b)%65521
            elif o=='xor':value=(a^b)%65521
            elif o=='min':value=a if a<b else b
            elif o=='max':value=a if a>b else b
            elif o=='lt':value=1 if a<b else 0
            elif o=='select':value=b if a!=0 else tail[0]
            else:raise ValueError(o)
        v[name]=value
    return [v[x] for x in graph['outputs']]

def _load_file(alias,path):
    spec=importlib.util.spec_from_file_location(alias,path)
    mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod);return mod

def _load():
    for name,h in PINNED.items():
        try: actual=sha((VENDOR/name).read_bytes())
        except OSError as exc:fail('MISSING_DONOR',name,'pinned recovered source',type(exc).__name__)
        if actual!=h:fail('DONOR_DIGEST',name,h,actual)
    with LOCK:
        core=_load_file('sun_cp004_native_core',VENDOR/'codefactory/cp003_graphos_factory_job.py')
        # The unchanged donor imports its sibling by an absolute module name.
        # Restore host namespace immediately after loading.
        name='cp003_graphos_factory_job';old=sys.modules.get(name);sys.modules[name]=core
        try: emitter=_load_file('sun_cp004_native_emitter',VENDOR/'codefactory/cp004_emit_js.py')
        finally:
            if old is None:sys.modules.pop(name,None)
            else:sys.modules[name]=old
    from .vendor.brain2_runner.runner import RunSpec,run_job,RunnerError
    from .vendor.brain2_runner.policy import Limits
    return core,emitter,RunSpec,run_job,RunnerError,Limits

def manufacture(graph:dict,cases:list[list[int]])->dict:
    """Return candidate source bytes + stable receipt + full actual runner receipt.
    On unavailable runner or failed verification raise typed residual; no accepted artifact.
    """
    validate(graph,cases)
    core,emitter,RunSpec,run_job,RunnerError,Limits=_load()
    core.graph_validate(graph); optimized=core.optimize(graph);core.graph_validate(optimized)
    expected=[independent(graph,row) for row in cases]
    if any(core.reference(graph,row)!=truth or core.reference(optimized,row)!=truth for row,truth in zip(cases,expected)):
        fail('IR_MATH_RESIDUAL','optimizer','exact independent oracle','native reference mismatch')
    source=emitter.emit_source(optimized,cases,expected);raw=source.encode()
    if len(raw)>2*1024*1024:fail('CODE_BUDGET','emitter','<=2 MiB','oversize')
    # Actual native v0.4 runner, offline namespace, no packages; no fallback that weakens policy.
    with tempfile.TemporaryDirectory(prefix='sun-codefactory-') as tmp:
        try:result=run_job(RunSpec(language='javascript',code=source,policy='INTERNAL_OFFLINE',packages=(),limits=Limits(timeout_s=12,cpu_s=8,memory_mb=4096,output_kb=32,file_mb=8)),base_dir=Path(tmp))
        except (RunnerError,OSError,ValueError) as exc:fail('RUNNER_UNAVAILABLE','runner','native offline execution',type(exc).__name__)
        if not result['ok']:fail('RUNNER_FAILED','runner','native offline zero exit',f"exit={result['exit_code']}; timeout={result['timed_out']}; {result['stderr'][-500:]}")
        receipt_raw=Path(result['receipt_path']).read_bytes();runner_receipt=json.loads(receipt_raw)
        from .vendor.brain2_runner.receipts import canonical_json
        body=runner_receipt.get('receipt',{})
        envelope_hash=sha(canonical_json(body))
        if body.get('code_sha256')!=sha(raw) or envelope_hash!=runner_receipt.get('receipt_sha256') or envelope_hash!=result.get('receipt_sha256'):
            fail('RUNNER_IDENTITY','runner','exact generated source and native receipt SHA256','mismatch')
        try: observed=json.loads(result['stdout'])
        except ValueError:fail('RUNNER_OUTPUT','runner','verified result JSON','invalid')
        independent_hash=sha(''.join(' '.join(str(n) for n in row)+'\n' for row in expected).encode())
        if observed!={'status':'PASS_SCOPED_JS_BIGINT','cases':len(cases),'outputs':len(graph['outputs']),'stdout_equivalence_sha256':independent_hash}:fail('EXECUTION_RESIDUAL','output','exact independent oracle and fixture count','mismatch')
    stable={'schema':PORT,'status':'PASS_SCOPED_INTEGER_DAG','graph_sha256':digest(graph),'fixture_sha256':digest(cases),'source_sha256':sha(raw),'output_sha256':independent_hash,'cases':len(cases),'outputs':len(graph['outputs']),'original_nodes':len(graph['nodes']),'optimized_nodes':len(optimized['nodes']),'source':'Codefactory CP004 native optimizer + emitter; native In-House Code Runner v0.4.0','scope':'Fixture-bound JS BigInt integer graph; no web app generation, browser execution, or untrusted-code sandbox claim'}
    stable['receipt_sha256']=digest(stable)
    return {'source':raw,'receipt':stable,'runner_receipt':runner_receipt,'runner_receipt_sha256':sha(receipt_raw),'runner_receipt_bytes':receipt_raw}
