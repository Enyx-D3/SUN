import tempfile, unittest, hashlib, zipfile, json
from pathlib import Path
import sun,capsule_bridge as c
class Capsule(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.dir=Path(self.temp.name);sun.DB=self.dir/'state.sqlite'
        self.b=sun.brief({'intention':'Dashboard'},[]);self.ap=sun.approve(self.b);self.key=sun.manufacture(self.b,self.ap)
    def test_real_export_and_native_selected_replay(self):
        out=self.dir/'out';r=c.export(self.key,out);path=sun.MANIFESTS[self.key]['pages'][0]['path']
        self.assertEqual(r['source_zip_sha256'],c.sha((out/'source.zip').read_bytes()))
        self.assertEqual(r['suitcase_sha256'],c.sha((out/'package.asif').read_bytes()))
        rr=c.replay(out/'package.asif',r['trusted_index_sha256'],path)
        self.assertEqual(rr['bytes'],len(sun.read_member(self.key,path)));self.assertEqual(rr['membersReplayed'],1)
        self.assertRaises(ValueError,c.replay,out/'package.asif','0'*64,path)
        self.assertRaises(FileExistsError,c.export,self.key,out)
        self.assertEqual(sun.VERSIONS[self.key]['parent'],None)
    def test_reject_import_even_with_copied_approval(self):
        m=sun.MANIFESTS[self.key];imported=sun.save_package(m,{'fake.html':b'fake'})
        self.assertRaises(ValueError,c.export,imported,self.dir/'out')
    def test_reject_revision_without_new_approval(self):
        child=sun.patch_page(self.key,0,'New','Changed');self.assertRaises(ValueError,c.export,child,self.dir/'out')
    def test_reject_changed_stored_member(self):
        path=sun.MANIFESTS[self.key]['pages'][0]['path'];h=sun.INDEXES[self.key][path];sun.OBJECTS[h]=b'changed'
        self.assertRaises(ValueError,c.export,self.key,self.dir/'out')
    def test_reject_missing_approval_or_key(self):
        sun.APPROVALS[self.ap]={};self.assertRaises(ValueError,c.export,self.key,self.dir/'out');self.assertRaises(ValueError,c.export,'missing',self.dir/'out')
if __name__=='__main__':unittest.main(verbosity=2)
