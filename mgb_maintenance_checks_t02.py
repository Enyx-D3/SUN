import io,json,unittest,tempfile,zipfile,concurrent.futures,subprocess,sys
from pathlib import Path
import sun
from mgb_maintenance_t02 import Maintenance
class Tests(unittest.TestCase):
 def setUp(self):
  self.t=tempfile.TemporaryDirectory();self.addCleanup(self.t.cleanup);self.path=Path(self.t.name);sun.DB=self.path/'sun.db';b=sun.brief({'intention':'Business website'},[]);self.root=sun.manufacture(b,sun.approve(b));self.m=Maintenance(self.path/'living','p1');self.m.initialize(self.root)
 def stage(self,id='a',title='Revision',body='new content'):return self.m.stage_patch(self.root,0,title,body,id)
 def approve(self,p):return self.m.decide(p['id'],p['pin'],'approve')
 def test_exact_patch_and_export(self):
  p=self.stage();self.assertEqual(self.m.head()['revision'],self.root);self.assertRaises(ValueError,self.m.export_current,p['candidate']);self.approve(p);raw=self.m.export_current(p['candidate']);z=zipfile.ZipFile(io.BytesIO(raw));page=sun.MANIFESTS[p['candidate']]['pages'][0]['path'];self.assertIn(b'new content',z.read(page));self.assertNotIn(b'new content',sun.read_member(self.root,page));self.assertEqual(self.m.head()['sequence'],1)
 def test_competing_proposals(self):
  p=self.stage('a');q=self.stage('b','Another');self.approve(p);self.assertRaises(ValueError,self.approve,q);self.assertEqual(self.m.head()['revision'],p['candidate'])
 def test_revoke(self):
  p=self.stage();self.m.revoke_pending(0);self.assertRaises(ValueError,self.approve,p);self.assertEqual(self.m.head()['revision'],self.root)
 def test_repeated(self):
  p=self.stage();self.assertEqual(p,self.stage());r=self.approve(p);self.assertEqual(r,self.approve(p));self.assertEqual(self.m.head()['sequence'],1);self.assertRaises(ValueError,self.m.decide,p['id'],p['pin'],'reject')
 def test_invalid(self):
  self.assertRaises(ValueError,self.m.stage_patch,self.root,True,'x','y','a');self.assertRaises(ValueError,self.m.stage_patch,self.root,999,'x','y','a');p=self.stage();self.assertRaises(ValueError,self.m.decide,'a','0'*64,'approve');self.assertRaises(ValueError,self.stage,'a','changed')
 def test_reject(self):
  p=self.stage();self.m.decide('a',p['pin'],'reject');self.assertRaises(ValueError,self.approve,p);self.assertEqual(self.m.head()['revision'],self.root)
 def test_rollback(self):
  p=self.stage();self.approve(p);q=self.m.stage_rollback(p['candidate'],self.root,'rollback');self.approve(q);self.assertEqual(self.m.head()['revision'],self.root);self.assertEqual(self.m.head()['sequence'],2);self.assertTrue(self.m.export_current(self.root))
 def test_restart_flush_native(self):
  p=self.stage();self.approve(p);self.assertEqual(Maintenance(self.path/'living','p1').head()['revision'],p['candidate']);seg=self.m.flush();self.assertTrue((self.path/'living'/seg['path']).exists());self.assertEqual(Maintenance(self.path/'living','p1').head()['revision'],p['candidate'])
 def test_tamper_candidate(self):
  p=self.stage();idx=sun.INDEXES[p['candidate']];path=sun.MANIFESTS[p['candidate']]['pages'][0]['path'];sun.OBJECTS[idx[path]]=b'tampered';self.assertRaises(ValueError,self.approve,p);self.assertEqual(self.m.head()['revision'],self.root)
 def test_missing_dependency(self):
  p=self.stage();with_db=sun.db()
  with with_db as c:c.execute('DELETE FROM kv WHERE namespace=? AND key=?',('graphs',p['candidate']))
  self.assertRaises(ValueError,self.approve,p);self.assertEqual(self.m.head()['revision'],self.root)
 def test_concurrent_cas(self):
  p=self.stage('a');q=self.stage('b','Another');
  def attempt(x):
   try:return self.approve(x)
   except ValueError:return None
  with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(attempt,[p,q]))
  self.assertEqual(sum(x is not None for x in results),1);self.assertEqual(self.m.head()['sequence'],1)
 def test_project_isolation(self):
  self.assertRaises(ValueError,Maintenance(self.path/'living','p2').head);self.assertRaises(ValueError,self.m.stage_rollback,self.root,'0'*64,'bad')
 def test_torn_wal(self):
  with (self.path/'living'/'WAL.jsonl').open('ab') as f:f.write(b'{bad\n')
  self.assertRaises(ValueError,self.m.head)
 def test_unchanged_pages(self):
  p=self.stage();base=sun.INDEXES[self.root];child=sun.INDEXES[p['candidate']];page=sun.MANIFESTS[self.root]['pages'][0]['path'];self.assertTrue(all(base[k]==child[k] for k in base if k not in {page,'graph.json','endpoint.json'}))
 def test_source_change_impact(self):
  a=sun.inspect_file('a.md',b'alpha');b=sun.inspect_file('b.md',b'beta');brief=sun.brief({'intention':'Reader'},[a,b],profile='reader');root=sun.manufacture(brief,sun.approve(brief));m=Maintenance(self.path/'living','sources');m.initialize(root)
  new=sun.inspect_file('a.md',b'new alpha');r=m.assess_sources(root,[new,b]);self.assertEqual(r['modified'],['a.md']);self.assertTrue(r['affected_pages']);self.assertTrue(r['source_changes_require_new_brief_approval']);self.assertFalse(r['full_replan_required']);self.assertEqual(m.head()['revision'],root)
  c=sun.inspect_file('c.md',b'gamma');self.assertTrue(m.assess_sources(root,[a,b,c])['full_replan_required']);self.assertFalse(m.assess_sources(root,[a,b])['source_changes_require_new_brief_approval']);self.assertRaises(ValueError,m.assess_sources,root,[a,a])
if __name__=='__main__':unittest.main(verbosity=2)
