import unittest,tempfile
from pathlib import Path
import sun,visual_studio as v
class Visual(unittest.TestCase):
 def setUp(self):
  t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup);sun.DB=Path(t.name)/'sun.db';b=sun.brief({'intention':'Dashboard'},[]);self.root=sun.manufacture(b,sun.approve(b))
 def test_native_scene(self):
  r=v.calibration(1,'SUN calibration','#67e8f9');self.assertEqual(r['solver']['final_residual'],{});raw=v.calibration_html(r['id']);self.assertIn(b'SUN calibration',raw);self.assertIn(b'illustrative data',raw);self.assertEqual(v.calibration(1,'SUN calibration','#67e8f9')['id'],r['id'])
 def test_invalid_goal(self):self.assertRaises(ValueError,v.calibration,1,'Title','nothex')
 def test_real_page_capture(self):
  child=sun.patch_page(self.root,0,'New title','New content');r=v.compare_revisions(self.root,child,0,'mobile');self.assertEqual(r['viewport'],[390,844]);self.assertNotEqual(r['parent_sha256'],r['child_sha256']);self.assertNotEqual(r['comparison']['reference_sha256'],r['comparison']['observed_sha256']);self.assertEqual(r['comparison']['human_verdict'],'NOT_REVIEWED');self.assertRaises(ValueError,v.compare_revisions,child,self.root,0,'mobile')
if __name__=='__main__':unittest.main(verbosity=2)
