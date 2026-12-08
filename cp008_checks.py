import unittest,tempfile,io,zipfile,json,threading,urllib.request,urllib.error
from pathlib import Path
import sun,capsule_studio as c
class Studio(unittest.TestCase):
 def setUp(self):
  self.t=tempfile.TemporaryDirectory();self.addCleanup(self.t.cleanup);sun.DB=Path(self.t.name)/'sun.db';b=sun.brief({'intention':'Dashboard'},[]);self.root=sun.manufacture(b,sun.approve(b))
 def test_original_native_play(self):
  r=c.create(self.root);p=sun.MANIFESTS[self.root]['pages'][0]['path'];self.assertEqual(c.page(r['id'],0),sun.read_member(self.root,p));z=zipfile.ZipFile(io.BytesIO(c.download(r['id'])));self.assertEqual(c.sha(z.read('package.asif')),r['suitcase_sha256'])
 def test_revision_authority(self):
  k=sun.patch_page(self.root,0,'Revision','New body');self.assertRaises(ValueError,c.create,k);self.assertRaises(ValueError,c.approve_revision,k,self.root);c.approve_revision(k,k);r=c.create(k);self.assertIn(b'New body',c.page(r['id'],0));self.assertNotIn(b'New body',sun.read_member(self.root,sun.MANIFESTS[self.root]['pages'][0]['path']));child=sun.patch_page(k,0,'Second','More');self.assertRaises(ValueError,c.create,child)
 def test_import_rejected(self):
  m=sun.MANIFESTS[self.root];k=sun.save_package(m,{'fake.html':b'fake'});self.assertRaises(ValueError,c.create,k)
 def test_tamper(self):
  r=c.create(self.root);sun.Store('capsule_bytes',True)[r['id']]=b'wrong';self.assertRaises(ValueError,c.page,r['id'],0)
 def test_http(self):
  srv=sun.ThreadingHTTPServer(('127.0.0.1',0),sun.Handler);t=threading.Thread(target=srv.serve_forever,daemon=True);t.start();self.addCleanup(srv.server_close);self.addCleanup(srv.shutdown);url=f'http://127.0.0.1:{srv.server_port}'
  k=sun.patch_page(self.root,0,'Revision','HTTP exact body')
  def post(path,d,token=sun.TOKEN):
   return urllib.request.urlopen(urllib.request.Request(url+path,data=json.dumps(d).encode(),headers={'X-SUN-Token':token,'Content-Type':'application/json'}))
  with self.assertRaises(urllib.error.HTTPError) as err:post('/revision-approve',{'id':k,'expected':k},'wrong')
  self.assertEqual(err.exception.code,403)
  with post('/revision-approve',{'id':k,'expected':k}) as resp:self.assertEqual(json.load(resp)['revision'],k)
  with post('/capsule-create',{'id':k}) as resp:r=json.load(resp)
  with urllib.request.urlopen(url+'/capsule-page?id='+r['id']+'&n=0') as resp:self.assertIn('sandbox',resp.headers['Content-Security-Policy']);self.assertIn(b'HTTP exact body',resp.read())
  with urllib.request.urlopen(url+'/capsule-download?id='+r['id']) as resp:self.assertIn('package.asif',zipfile.ZipFile(io.BytesIO(resp.read())).namelist())
if __name__=='__main__':unittest.main(verbosity=2)
