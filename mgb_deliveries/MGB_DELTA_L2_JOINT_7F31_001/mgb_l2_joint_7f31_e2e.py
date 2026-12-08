"""Run after optional patch, against a temporary DB only."""
import tempfile,pathlib,json,sun
with tempfile.TemporaryDirectory() as d:
 sun.DB=pathlib.Path(d)/'state.sqlite'; f=sun.inspect_file('real.md',b'# Real\n\nActual source.'); b=sun.brief({'intention':'Read source'},[f]); r=sun.approve(b); k=sun.manufacture(b,r); j=json.loads(sun.read_member(k,'mgb_l2_joint_7f31.json')); assert j['status']=='bounded_static_pass'; assert j['shadow_checks'][0]['residual']==0; assert b'Actual source.' in sun.read_member(k,'pages/p0000.html'); assert j['graph_root']==sun.MANIFESTS[k]['plan_root']; print('PASS approved manufacture persists native joint receipt and exact source page')
 try: sun.manufacture(b,'invalid'); raise AssertionError('approval bypass')
 except ValueError: print('PASS invalid approval denied')
