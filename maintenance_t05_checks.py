import unittest,tempfile,threading,json,hashlib
from pathlib import Path
import sun,capsule_studio
from maintenance_t05 import Maintenance,NativeArchive,Rejected,detect_changes,patch_gate
class Tests(unittest.TestCase):
 def setUp(self):
  self.t=tempfile.TemporaryDirectory();self.addCleanup(self.t.cleanup);self.old=sun.DB;self.addCleanup(setattr,sun,'DB',self.old);sun.DB=Path(self.t.name)/'sun.db'
  self.src=sun.inspect_file('source.txt',b'Original evidence');b=sun.brief({'intention':'Dashboard'},[self.src]);self.key=sun.manufacture(b,sun.approve(b));self.m=Maintenance();self.h=self.m.initialize('one',self.key);self.path=sun.MANIFESTS[self.key]['pages'][0]['path']
 def patch(self,title='Revision',body='Updated text'):return self.m.propose_patch('one',0,title,body)
 def approve(self,t):return self.m.decide(t['id'],t['candidate'],'approve')
 def test_native_exact_and_reopen(self):
  self.assertEqual(self.m.recover_member('one',self.path),sun.read_member(self.key,self.path)); self.assertEqual(Maintenance().head('one'),self.h)
  self.assertTrue((sun.DB.parent/(sun.DB.name+'.maintenance-asif')/'asif'/'journal.sqlite').is_file())
 def test_approval_scope_and_replay(self):
  t=self.patch();self.assertEqual(self.m.head('one'),self.h);self.assertNotIn(t['candidate'],sun.Store('revision_approvals'));self.assertRaises(ValueError,capsule_studio.authorized_zip,t['candidate']);r=self.approve(t);self.assertEqual(self.approve(t),r);self.assertEqual(r['generation'],1);self.assertEqual(self.m.head('one')['package'],t['candidate']);self.assertIn(b'Updated text',self.m.recover_member('one',self.path));self.assertEqual(self.m.recover_member('one',self.path,0),sun.read_member(self.key,self.path));self.assertTrue(capsule_studio.authorized_zip(t['candidate']))
 def test_reject_defer_and_exact_decision(self):
  t=self.patch();self.assertRaises(Rejected,self.m.decide,t['id'],self.key,'approve');self.assertFalse(self.m.decide(t['id'],t['candidate'],'defer')['committed']);self.assertFalse(self.m.decide(t['id'],t['candidate'],'reject')['committed']);self.assertRaises(Rejected,self.approve,t);self.assertEqual(self.m.head('one'),self.h)
 def test_stale_and_revoked(self):
  a=self.patch('A');b=self.patch('B');self.approve(a);self.assertRaises(Rejected,self.approve,b);self.assertNotIn(b['candidate'],sun.Store('revision_approvals'));c=self.patch('C');self.m.revoke_pending('one',0);self.assertRaises(Rejected,self.approve,c);self.assertRaises(Rejected,self.m.revoke_pending,'one',0)
 def test_concurrent(self):
  a=self.patch('A');b=self.patch('B');results=[];bar=threading.Barrier(2)
  def work(t):
   bar.wait()
   try:results.append(self.approve(t)['committed'])
   except Rejected:results.append(False)
  threads=[threading.Thread(target=work,args=(t,)) for t in [a,b]]
  for th in threads:th.start()
  for th in threads:th.join()
  self.assertEqual(sorted(results),[False,True]);self.assertEqual(self.m.head('one')['generation'],1)
 def test_rollback_lineage(self):
  t=self.patch();self.approve(t);r=self.m.propose_rollback('one',0);self.assertEqual(self.m.head('one')['package'],t['candidate']);self.assertEqual(self.approve(r)['package'],self.key);self.assertEqual(self.m.head('one')['generation'],2);self.assertIn(b'Updated text',self.m.recover_member('one',self.path,1));self.assertRaises(Rejected,self.m.propose_rollback,'one',2)
 def test_source_change_and_boundaries(self):
  self.assertFalse(detect_changes(self.key,{'source.txt':b'Original evidence'})['requires_rebrief']);d=detect_changes(self.key,{'source.txt':b'New evidence','added.md':b'New'});self.assertEqual([x['kind'] for x in d['changes']],['added','modified']);self.assertTrue(d['requires_rebrief']);self.assertEqual(detect_changes(self.key,{})['changes'][0]['kind'],'removed');self.assertRaises(Rejected,detect_changes,self.key,{'../bad':b'x'});self.assertEqual(self.m.head('one'),self.h)
 def test_invalid_inputs(self):
  for n in [-1,True,999]:self.assertRaises(ValueError,self.m.propose_patch,'one',n,'T','B')
  self.assertRaises(ValueError,self.m.propose_patch,'one',0,'','B');self.assertRaises(Rejected,self.m.head,'unknown');self.assertRaises(Rejected,self.m.initialize,'../bad',self.key)
 def test_gate_wrong_output(self):
  t=self.patch();self.assertRaises(Rejected,patch_gate,self.key,t['candidate'],0,'Revision','Wrong body');idx=sun.INDEXES[t['candidate']];sun.OBJECTS[idx[self.path]]=b'corrupt';self.assertRaises(ValueError,self.approve,t);self.assertEqual(self.m.head('one'),self.h)
 def test_tick_tampering(self):
  t=self.patch();with_body=dict(t);with_body.pop('id');with_body['candidate']=self.key
  with sun.db() as c:c.execute('UPDATE t05_ticks SET body=? WHERE id=?',(json.dumps(with_body),t['id']))
  self.assertRaises(Rejected,self.approve,t);self.assertEqual(self.m.head('one'),self.h)
 def test_missing_native_and_failed_commit(self):
  t=self.patch()
  class Missing:
   def stage(self,key):raise RuntimeError('missing native dependency')
  missing=Maintenance(Missing());self.assertRaises(RuntimeError,missing.decide,t['id'],t['candidate'],'approve');self.assertEqual(self.m.head('one'),self.h);self.assertNotIn(t['candidate'],sun.Store('revision_approvals'));self.assertTrue(self.approve(t)['committed'])
 def test_native_archive_recovery_independent_of_sun_member(self):
  raw=sun.read_member(self.key,self.path);sun.OBJECTS[sun.INDEXES[self.key][self.path]]=b'corrupt';self.assertEqual(self.m.recover_member('one',self.path),raw)
 def test_transaction_rollback_on_conflicting_receipt(self):
  t=self.patch();sun.Store('revision_approvals')[t['candidate']]={'bad':1};self.assertRaises(Rejected,self.approve,t);self.assertEqual(self.m.head('one'),self.h)
 def test_refresh_requires_separate_approved_root_and_tick(self):
  src=sun.inspect_file('source.txt',b'Replacement evidence');b=sun.brief({'intention':'Dashboard'},[src]);key=sun.manufacture(b,sun.approve(b));t=self.m.propose_refresh('one',key);self.assertEqual(t['gate']['change_report']['changes'][0]['kind'],'modified');self.assertEqual(self.m.head('one'),self.h);self.assertEqual(self.m.pending('one'),[t]);self.assertTrue(self.approve(t)['committed']);self.assertEqual(self.m.pending('one'),[]);self.assertEqual(self.m.head('one')['package'],key);self.assertEqual(self.approve(self.m.propose_rollback('one',0))['package'],self.key)
 def test_refresh_reject_same_source_and_patch(self):
  b=sun.brief({'intention':'Other Dashboard'},[self.src]);key=sun.manufacture(b,sun.approve(b));self.assertRaises(Rejected,self.m.propose_refresh,'one',key);t=self.patch();self.assertRaises(Rejected,self.m.propose_refresh,'one',t['candidate'])
 def test_changed_member_during_stage(self):
  t=self.patch();archive=self.m.archive
  class Race:
   def stage(inner,key):
    root=archive.stage(key);sun.OBJECTS[sun.INDEXES[key][self.path]]=b'bad';return root
   def read(inner,*args,**kw):return archive.read(*args,**kw)
  self.assertRaises(Rejected,Maintenance(Race()).decide,t['id'],t['candidate'],'approve');self.assertEqual(self.m.head('one'),self.h);self.assertNotIn(t['candidate'],sun.Store('revision_approvals'))
 def test_no_cross_project_rollback(self):
  self.m.initialize('two',self.key);t=self.patch();self.approve(t);self.assertRaises(Rejected,self.m.propose_rollback,'two',1);self.assertEqual(self.m.head('two')['generation'],0)
 def test_pending_filters_stale_and_revoked(self):
  a=self.patch('A');b=self.patch('B');self.assertEqual(len(self.m.pending('one')),2);self.approve(a);self.assertEqual(self.m.pending('one'),[]);c=self.patch('C');self.assertEqual(self.m.pending('one'),[c]);self.m.revoke_pending('one',0);self.assertEqual(self.m.pending('one'),[])
 def test_wrong_native_archive_ref(self):
  t=self.patch();archive=self.m.archive;old=self.h['archive']
  class Wrong:
   def stage(inner,key):return old
   def read(inner,*args,**kw):return archive.read(*args,**kw)
  self.assertRaises(Rejected,Maintenance(Wrong()).decide,t['id'],t['candidate'],'approve');self.assertEqual(self.m.head('one'),self.h)
 def test_scope_multiple_pages(self):
  a=sun.inspect_file('a.txt',b'First');b=sun.inspect_file('b.txt',b'Second');brief=sun.brief({'intention':'Read source documents'},[a,b],profile='reader');key=sun.manufacture(brief,sun.approve(brief));self.m.initialize('reader',key);before=sun.INDEXES[key];pages=sun.MANIFESTS[key]['pages'];self.assertGreater(len(pages),1);t=self.m.propose_patch('reader',0,'New','Scoped');self.approve(t);after=sun.INDEXES[t['candidate']];self.assertEqual(set(before),set(after));self.assertTrue(all(before[p['path']]==after[p['path']] for p in pages[1:]));self.assertLessEqual(set(t['gate']['changed_members']),{pages[0]['path'],'graph.json','endpoint.json'})
 def test_native_corruption_fails_closed(self):
  root=self.h['archive'];doc=self.m.archive.read(root);ref=doc['refs'][self.path];store=sun.DB.parent/(sun.DB.name+'.maintenance-asif')/'asif'/'blobs';(store/ref['manifest_sha']).write_bytes(b'broken');self.assertRaises(ValueError,self.m.recover_member,'one',self.path);self.assertEqual(self.m.head('one'),self.h)
if __name__=='__main__':unittest.main(verbosity=2)
