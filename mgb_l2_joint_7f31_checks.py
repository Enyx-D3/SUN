import copy, unittest
from dataclasses import replace
from unittest.mock import patch
import compiler, graph_bridge, workforce
from mgb_l2_joint_7f31 import *

class Checks(unittest.TestCase):
    def setUp(self):
        import hashlib
        raw=b'# Exact source\n\nA sample document.'; h=hashlib.sha256(raw).hexdigest()
        self.b={'profile':'reader','fields':{'intention':{'value':'Read source','origin':'owner'}},'sources':[{'name':'notes.md','sha256':h}]}
        self.ep=compiler.compile_endpoint(self.b,{h:raw}); self.g=graph_bridge.plan(self.b,self.ep['pages'],self.ep)
    def test_actual(self):
        m,r=run(self.ep,self.g); self.assertIn(b'Exact source',m['pages/p0000.html']); self.assertEqual(r['shadow_checks'][0]['residual'],0)
        self.assertEqual(r['shadow_checks'][0]['evidence_level'],'HOST_EXECUTED')
    def test_missing_provider(self):
        with self.assertRaisesRegex(JointResidual,'provider_missing'): reconcile(self.ep,self.g,[])
    def test_incompatible(self):
        for change in ({'output_type':'other/2'},{'effect':'write'},{'qualification':'design'},{'artifact_sha256':'0'*64}):
            with self.subTest(change=change),self.assertRaises(JointResidual): reconcile(self.ep,self.g,[replace(p,**change) for p in local_passports()])
    def test_duplicate_passport(self):
        with self.assertRaises(JointResidual): reconcile(self.ep,self.g,local_passports()*2)
    def test_source_missing(self):
        e=copy.deepcopy(self.ep); e['docs']=[]
        with self.assertRaisesRegex(JointResidual,'missing_source'): reconcile(e,self.g)
    def test_invalid_schema(self):
        with self.assertRaises(JointResidual): reconcile({},self.g)
    def test_stale_root(self):
        g=copy.deepcopy(self.g); g['root']='0'*64
        with self.assertRaisesRegex(JointResidual,'graph_mismatch'): reconcile(self.ep,g)
    def test_graph_mismatch(self):
        e=copy.deepcopy(self.ep); e['pages'][0]['role']='cover'
        with self.assertRaisesRegex(JointResidual,'graph_mismatch'): reconcile(e,self.g)
    def test_missing_graph_edge(self):
        from donors.r1_graphos import snapshot_from_dict,GraphSnapshot
        s=snapshot_from_dict(self.g['snapshot']); g=graph_bridge.pack(GraphSnapshot(s.frame_id,s.coordinate,s.nodes,tuple(e for e in s.edges if ':provider' not in e.id)))
        with self.assertRaisesRegex(JointResidual,'edge obligation'): reconcile(self.ep,g)
    def test_bad_output(self):
        with patch.object(workforce,'run',return_value=({'pages/p0000.html':b'<main></main>'},{})),self.assertRaisesRegex(JointResidual,'shadow_residual'): run(self.ep,self.g)
    def test_missing_output(self):
        with patch.object(workforce,'run',return_value=({},{})),self.assertRaisesRegex(JointResidual,'output_members'): run(self.ep,self.g)
    def test_repeated_no_mutation(self):
        orig=copy.deepcopy((self.ep,self.g)); a,x=run(self.ep,self.g); b,y=run(self.ep,self.g)
        self.assertEqual(a,b); self.assertEqual(x['shadow_checks'],y['shadow_checks']); self.assertEqual(orig,(self.ep,self.g)); self.assertEqual(x['effect_count'],0)
    def test_duplicate_path(self):
        e=copy.deepcopy(self.ep); e['pages']*=2
        with self.assertRaisesRegex(JointResidual,'duplicate_path'): reconcile(e,self.g)
    def test_all_profiles(self):
        for profile in ('editorial','dashboard','reader','html-import','business'):
            with self.subTest(profile=profile):
                b=copy.deepcopy(self.b); b['profile']=profile; raw=b'# Exact source\n\nA sample document.'
                e=compiler.compile_endpoint(b,{b['sources'][0]['sha256']:raw}); g=graph_bridge.plan(b,e['pages'],e)
                m,r=run(e,g); self.assertEqual(len(m),len(e['pages'])); self.assertEqual(len(r['shadow_checks']),len(m))
if __name__=='__main__':unittest.main(verbosity=2)
