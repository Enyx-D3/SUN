import io,json,tempfile,time,unittest,zipfile
from pathlib import Path
from unittest.mock import patch
import sun,capsule_studio,capsule_partition_t04 as p
from donors.capsule_support.capsule_export import convert
class Partition(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.tmp=tempfile.TemporaryDirectory();cls.base=Path(cls.tmp.name);sun.DB=cls.base/'sun.db'
  files=[sun.inspect_file(f'chapter{i}.txt',(f'Chapter {i}: '+('word '*160000)).encode()) for i in range(9)]
  b=sun.brief({'intention':'Large reader'},files,profile='reader');cls.key=sun.manufacture(b,sun.approve(b));cls.raw=capsule_studio.authorized_zip(cls.key)
  cls.bundle=cls.base/'partition.zip';t=time.perf_counter();cls.result=p.create(cls.key,cls.bundle);cls.pin=cls.result['index_sha256'];cls.idx=p.index(cls.bundle,cls.pin)
  print('LARGE REAL MANUFACTURE',json.dumps({**cls.result,'build_seconds':round(time.perf_counter()-t,3)},sort_keys=True),flush=True)
 @classmethod
 def tearDownClass(cls):cls.tmp.cleanup()
 def test_01_native_limit(self):
  self.assertGreater(self.result['raw_bytes'],6*1048576);self.assertGreater(self.result['parts'],1)
  with zipfile.ZipFile(io.BytesIO(self.raw)) as src:
   b=io.BytesIO()
   with zipfile.ZipFile(b,'w',zipfile.ZIP_STORED) as z:
    for name in src.namelist():z.writestr(name,src.read(name))
  with self.assertRaisesRegex(ValueError,'six MiB'):convert(b.getvalue())
 def test_02_exact_all_members(self):
  with zipfile.ZipFile(io.BytesIO(self.raw)) as z:
   self.assertEqual(set(z.namelist()),set(self.idx['members']))
   for name in z.namelist():self.assertEqual(p.member(self.bundle,self.pin,name),z.read(name))
 def test_03_selected_only(self):
  n=len(self.idx['pages'])-1;name=self.idx['pages'][n];part=self.idx['parts'][self.idx['members'][name]['part']]['name'];calls=[];orig=zipfile.ZipFile.read
  def track(z,name,*a,**kw):calls.append(name);return orig(z,name,*a,**kw)
  t=time.perf_counter()
  with patch.object(zipfile.ZipFile,'read',track):actual=p.page(self.bundle,self.pin,n)
  self.assertEqual(actual,sun.read_member(self.key,name));self.assertEqual(calls,['index.json',part]);print('SELECTED',len(actual),'bytes;',round(time.perf_counter()-t,3),'seconds;',calls,flush=True)
 def test_04_invalid_pin_and_page(self):
  for pin in ('','x','0'*64):self.assertRaises(ValueError,p.page,self.bundle,pin,0)
  for n in (-1,True,1.0,len(self.idx['pages'])):self.assertRaises(ValueError,p.page,self.bundle,self.pin,n)
 def test_05_tamper(self):
  name=self.idx['pages'][0];part=self.idx['parts'][self.idx['members'][name]['part']]['name'];target=self.base/'tamper.zip'
  with zipfile.ZipFile(self.bundle) as src,zipfile.ZipFile(target,'w') as out:
   for path in src.namelist():
    b=src.read(path)
    if path==part:b=bytes([b[0]^1])+b[1:]
    out.writestr(path,b)
  self.assertRaisesRegex(ValueError,'Partition digest',p.page,target,self.pin,0)
  other=next(i for i,path in enumerate(self.idx['pages']) if self.idx['members'][path]['part']!=self.idx['members'][name]['part'])
  self.assertEqual(p.page(target,self.pin,other),sun.read_member(self.key,self.idx['pages'][other]))
 def test_06_repeat_and_state(self):
  before=sun.INDEXES[self.key];self.assertEqual(p.page(self.bundle,self.pin,0),p.page(self.bundle,self.pin,0));self.assertEqual(sun.INDEXES[self.key],before)
  prior=self.bundle.stat().st_size;self.assertRaises(FileExistsError,p.create,self.key,self.bundle);self.assertEqual(self.bundle.stat().st_size,prior)
 def test_07_revision(self):
  b=sun.brief({'intention':'Dashboard'},[]);root=sun.manufacture(b,sun.approve(b));child=sun.patch_page(root,0,'Changed','exact body');target=self.base/'revision.zip'
  self.assertRaises(ValueError,p.create,child,target);self.assertFalse(target.exists());capsule_studio.approve_revision(child,child);r=p.create(child,target);self.assertIn(b'exact body',p.page(target,r['index_sha256'],0));self.assertNotIn(b'exact body',sun.read_member(root,sun.MANIFESTS[root]['pages'][0]['path']))
 def test_08_missing_dependency(self):
  b=sun.brief({'intention':'Dashboard'},[]);key=sun.manufacture(b,sun.approve(b));target=self.base/'missing.zip'
  with patch.object(p.capsule_bridge,'replay',side_effect=FileNotFoundError('node')):self.assertRaises(FileNotFoundError,p.create,key,target)
  self.assertFalse(target.exists())
 def test_09_wrong_native_receipt(self):
  b=sun.brief({'intention':'Dashboard'},[]);key=sun.manufacture(b,sun.approve(b));target=self.base/'wrong.zip'
  with patch.object(p.capsule_bridge,'replay',return_value={'integrity':'PASS','sourceZip':'wrong'}):self.assertRaises(ValueError,p.create,key,target)
  self.assertFalse(target.exists())
 def test_10_invalid_target(self):
  for t in (0,True,6*1048576):self.assertRaises(ValueError,p.create,self.key,self.base/'bad.zip',target=t)
 def test_11_import_not_authorized(self):
  key=sun.save_package({'schema':'sun.package/1','pages':[{'path':'a.html'}]}, {'a.html':b'x'})
  self.assertRaises(ValueError,p.create,key,self.base/'import.zip')
if __name__=='__main__':unittest.main(verbosity=2)
