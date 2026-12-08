import copy,json,random
from unittest.mock import patch
from pathlib import Path
import pytest
import sun,workforce
from sun_mgb3 import manufacturing as m,integer_factory as f

@pytest.fixture
def plan(tmp_path,monkeypatch):
    monkeypatch.setattr(sun,'DB',tmp_path/'state.sqlite')
    src=sun.inspect_file('notes.md',b'# Notes\n\nA source-backed example.')
    csv=sun.inspect_file('sales.csv',b'week,units\n1,20\n2,35\n')
    b=sun.brief({'intention':'Dashboard'},[src,csv]); ep=sun.validated_endpoint(b)
    return b,ep,list(range(len(ep['pages'])))

def codes(exc):return {r['code'] for r in exc.value.residuals}

def test_real_native_and_repeat(plan):
    b,ep,order=plan; approval=sun.approve(b); a=sun.manufacture(b,approval); c=sun.manufacture(b,approval)
    assert a==c; w=json.loads(sun.read_member(a,'workforce.json'))['manufacturing'];n=w['native_runtime']
    assert n['status']=='NATIVE_JOB_RECORDED' and n['project_state']=='completed' and n['observations']==1 and n['in_flight_jobs']==0
    assert w['page_hashes']=={p['path']:m.sha(sun.read_member(a,p['path'])) for p in ep['pages']}
    assert len(sun.MANIFESTS[a]['pages'])==len(order)

def test_missing_runtime(plan):
    _,ep,o=plan
    with patch.object(m,'_runtime_start',side_effect=FileNotFoundError):
        members,w=m.run(ep,o)
    assert members and w['manufacturing']['native_runtime']['status']=='LOCAL_ONLY'
    assert any(r['code']=='NATIVE_LEDGER' and r['severity']=='OPEN' for r in w['manufacturing']['residuals'])

@pytest.mark.parametrize('mut,code',[
    (lambda e,o:e.update(schema='wrong'),'SCHEMA'),
    (lambda e,o:e.update(pages=[]),'PAGE_COUNT'),
    (lambda e,o:e.update(pages=e['pages']*1001),'PAGE_COUNT'),
    (lambda e,o:o.append(o[0]),'BACKWARD_CLOSURE'),
    (lambda e,o:o.__setitem__(0,True),'BACKWARD_CLOSURE'),
    (lambda e,o:e['pages'][1].update(path=e['pages'][0]['path']),'DUPLICATE_PATH'),
    (lambda e,o:e['pages'][0].update(provider='missing'),'SOCKET'),
    (lambda e,o:e['pages'][0].update(items=['missing']),'UNBOUND_SOURCE'),
    (lambda e,o:e['pages'][0].update(role='document',items=[e['tables'][0]['id']+'x']),'SOURCE_ROLE'),
    (lambda e,o:e['pages'][0].update(path='../x.html'),'PAGE_PATH'),
    (lambda e,o:e.update(profile='unknown'),'PROVIDER'),
])
def test_invalid_preflight(plan,mut,code):
    _,ep,o=plan;mut(ep,o)
    with pytest.raises(m.ManufacturingError) as exc:m.run(ep,o)
    assert code in codes(exc)

def test_render_receipt_forged(plan):
    _,ep,o=plan; original=workforce.run
    def forge(*a):
        members,w=original(*a);s=w['steps'][1];s['result']['content_root']='0'*64;s['receipt_sha256']=workforce.digest(s['result']);return members,w
    with patch.object(workforce,'run',side_effect=forge),pytest.raises(m.ManufacturingError) as exc:m.run(ep,o)
    assert 'OUTPUT_RECEIPT' in codes(exc)

def test_output_missing(plan):
    _,ep,o=plan; original=workforce.run
    def drop(*a):
        members,w=original(*a);members.pop(next(iter(members)));return members,w
    with patch.object(workforce,'run',side_effect=drop),pytest.raises(m.ManufacturingError) as exc:m.run(ep,o)
    assert 'OUTPUT_SET' in codes(exc)

def test_output_budget(plan):
    _,ep,o=plan; members,w=workforce.run(ep,o);members[next(iter(members))]=b'x'*(m.MAX_PAGE+1)
    with pytest.raises(m.ManufacturingError) as exc:m.verify_outputs(ep,members,w)
    assert 'OUTPUT_BUDGET' in codes(exc)

def test_failed_render_preserves_state(plan):
    b,ep,o=plan;ap=sun.approve(b);root=sun.manufacture(b,ap);old=sun.export_package(root)
    with patch.object(workforce,'run',side_effect=RuntimeError('injected')):
        with pytest.raises(m.ManufacturingError) as exc:sun.manufacture(b,ap)
    assert 'RENDER_FAILURE' in codes(exc) and sun.export_package(root)==old

def test_stale_approval(plan):
    b,_,_=plan;ap=sun.approve(b);b['fields']['intention']['value']='Different intent'
    with pytest.raises(ValueError,match='Approved exact brief'):sun.manufacture(b,ap)

def test_open_dynamic_obligations(plan):
    _,ep,o=plan;ep['gaps'].append('Dynamic checkout provider unavailable')
    _,w=m.run(ep,o);assert any(x['severity']=='OPEN' and x['code']=='OPEN_REQUIREMENT' for x in w['manufacturing']['residuals'])

def graph_cases():
    nodes=[{'id':'a','op':'input','index':0},{'id':'b','op':'input','index':1},{'id':'z','op':'const','value':0}]
    for op in f.ARITY:
        nodes.append({'id':'op_'+op,'op':op,'args':['a','b']+(['z'] if op=='select' else [])})
    nodes.append({'id':'dead','op':'add','args':['a','z']})
    graph={'schema':f.SCHEMA,'nodes':nodes,'outputs':['op_'+op for op in f.ARITY]}
    rng=random.Random(712026);cases=[[0,0],[65520,65520],[2**64-1,2**64-1],[65521,1],[1,65520]]+[[rng.randrange(2**64),rng.randrange(2**64)] for _ in range(251)]
    return graph,cases

def test_factory_all_ops_and_repeat():
    g,c=graph_cases();a=f.manufacture(g,c);b=f.manufacture(g,c)
    assert a['receipt']==b['receipt'] and a['source']==b['source']
    assert a['receipt']['cases']==256 and a['receipt']['outputs']==8
    assert a['receipt']['optimized_nodes']<a['receipt']['original_nodes']
    assert a['runner_receipt']['receipt']['sandbox']['network_backend']=='LINUX_USER+NET_NAMESPACE'
    assert f.independent(g,[65520,1])==[0,65519,65520,0,1,65520,0,1]

@pytest.mark.parametrize('mut,code',[
    (lambda g,c:g.update(schema='wrong'),'IR_SCHEMA'),
    (lambda g,c:g['nodes'][0].update(index=True),'IR_INPUT'),
    (lambda g,c:g['nodes'][2].update(value=65521),'IR_CONSTANT'),
    (lambda g,c:g['nodes'][3].update(args=['future','a']),'IR_EDGE'),
    (lambda g,c:g['nodes'][3].update(id='a'),'IR_ID'),
    (lambda g,c:g['nodes'][3].update(op='exec'),'IR_OP'),
    (lambda g,c:g.update(outputs=['absent']),'IR_OUTPUT'),
    (lambda g,c:c[0].__setitem__(0,2**64),'FIXTURE_TYPE'),
    (lambda g,c:c[0].__setitem__(0,True),'FIXTURE_TYPE'),
    (lambda g,c:c.append([0,0]),'FIXTURE_BUDGET'),
])
def test_factory_invalid(mut,code):
    g,c=graph_cases();mut(g,c)
    with pytest.raises(m.ManufacturingError) as exc:f.manufacture(g,c)
    assert code in codes(exc)

def test_factory_missing_donor():
    g,c=graph_cases()
    with patch.object(f,'VENDOR',Path('/nonexistent-sun-donor')),pytest.raises(m.ManufacturingError) as exc:f.manufacture(g,c)
    assert 'MISSING_DONOR' in codes(exc)

def test_factory_math_residual():
    g,c=graph_cases();core,emitter,*other=f._load();core.reference=lambda *a:[-1]
    with patch.object(f,'_load',return_value=(core,emitter,*other)),pytest.raises(m.ManufacturingError) as exc:f.manufacture(g,c)
    assert 'IR_MATH_RESIDUAL' in codes(exc)
