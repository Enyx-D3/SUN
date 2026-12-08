import hashlib,io,tempfile,unittest
from pathlib import Path
from PIL import Image
import sun,visual_bridge

def png(color,size=(16,16)):
    b=io.BytesIO();Image.new('RGB',size,color).save(b,format='PNG');return b.getvalue()
class Bridge(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        sun.DB=Path(self.tmp.name)/'state.sqlite'
        b=sun.brief({'intention':'Dashboard'},[]);self.key=sun.manufacture(b,sun.approve(b));self.path=sun.MANIFESTS[self.key]['pages'][0]['path'];self.before=sun.read_member(self.key,self.path);self.sha=hashlib.sha256(self.before).hexdigest()
    def compare(self,a,b):return visual_bridge.compare_page(self.key,0,self.sha,a,b)
    def test_equal_exact_native_replay(self):
        a=png('white');r=self.compare(a,a);self.assertTrue(r['native']['comparison']['exact_pass']);self.assertTrue(r['native']['reference']['asif']['exact_replay']);self.assertEqual(r['functional_verdict'],'NOT_EVALUATED');self.assertEqual(sun.Store('visual_receipts')[r['id']]['page_sha256'],self.sha)
    def test_changed_pixels_parent_preserved(self):
        r=self.compare(png('white'),png('black'));self.assertEqual(r['native']['comparison']['pixels_changed'],256);self.assertFalse(r['native']['comparison']['exact_pass']);self.assertEqual(sun.read_member(self.key,self.path),self.before)
    def test_stale_revision_rejected(self):
        revised=sun.patch_page(self.key,0,'New','Changed');a=png('white');self.assertRaises(ValueError,visual_bridge.compare_page,revised,0,self.sha,a,a)
    def test_dimension_mismatch(self):self.assertRaises(ValueError,self.compare,png('white'),png('white',(17,16)))
    def test_invalid_page_and_png(self):
        a=png('white');self.assertRaises(ValueError,visual_bridge.compare_page,self.key,-1,self.sha,a,a);self.assertRaises(ValueError,self.compare,b'not a png',a)
    def test_imported_package_rejected(self):
        imported=sun.save_package({'schema':'sun.package/1','pages':[{'title':'x','path':'x.html'}]}, {'x.html':b'<h1>x</h1>'});a=png('white');self.assertRaises(ValueError,visual_bridge.compare_page,imported,0,hashlib.sha256(b'<h1>x</h1>').hexdigest(),a,a)
if __name__=='__main__':unittest.main(verbosity=2)
