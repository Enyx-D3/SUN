import unittest,tempfile,json,threading,urllib.request,urllib.error,zipfile,io
from pathlib import Path
import sun,capsule_studio,mgb_local_studio as studio
from maintenance_t05 import Maintenance

class Integration(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup);old=sun.DB;self.addCleanup(setattr,sun,'DB',old);sun.DB=Path(t.name)/'state.sqlite'
        f=sun.inspect_file('evidence.txt',b'Exact orchard evidence.');b=sun.brief({'intention':'Read source'},[f]);self.key=sun.manufacture(b,sun.approve(b))
        self.project='sun-test';self.page=sun.MANIFESTS[self.key]['pages'][0]['path']
    def test_composed_manufacture(self):
        j=json.loads(sun.read_member(self.key,'mgb_l2_joint_7f31.json'));w=json.loads(sun.read_member(self.key,'workforce.json'))
        self.assertEqual(j['status'],'bounded_static_pass');self.assertEqual(w['manufacturing']['native_runtime']['status'],'NATIVE_JOB_RECORDED')
        self.assertEqual(j['shadow_checks'][0]['sha256'],w['manufacturing']['page_hashes'][self.page]);self.assertEqual(j['shadow_checks'][0]['sha256'],sun.INDEXES[self.key][self.page])
    def test_authority_and_partition_http(self):
        srv=sun.ThreadingHTTPServer(('127.0.0.1',0),sun.Handler);threading.Thread(target=srv.serve_forever,daemon=True).start();self.addCleanup(srv.server_close);self.addCleanup(srv.shutdown);base=f'http://127.0.0.1:{srv.server_port}'
        def post(path,d,token=sun.TOKEN):
            req=urllib.request.Request(base+path,data=json.dumps(d).encode(),headers={'X-SUN-Token':token,'Content-Type':'application/json'})
            with urllib.request.urlopen(req) as r:return json.load(r)
        def deny(path,d,code=400,token=sun.TOKEN):
            with self.assertRaises(urllib.error.HTTPError) as x:post(path,d,token)
            self.assertEqual(x.exception.code,code)
        deny('/maintenance-initialize',{'project':self.project,'id':self.key},403,'bad');h=post('/maintenance-initialize',{'project':self.project,'id':self.key})['head'];self.assertEqual(h['package'],self.key)
        t=post('/maintenance-patch',{'project':self.project,'expected':self.key,'n':0,'title':'Revised','body':'Exact owner revision'})
        k=t['candidate'];deny('/revision-approve',{'id':k,'expected':k});deny('/partition-create',{'id':k});deny('/maintenance-decide',{'project':'other','tick':t['id'],'candidate':k,'decision':'approve'});deny('/maintenance-decide',{'project':self.project,'tick':t['id'],'candidate':self.key,'decision':'approve'})
        result=post('/maintenance-decide',{'project':self.project,'tick':t['id'],'candidate':k,'decision':'approve'});self.assertTrue(result['committed']);self.assertEqual(post('/maintenance-status',{'project':self.project})['head']['package'],k)
        r=post('/partition-create',{'id':k});self.assertEqual(r['package_key'],k)
        with urllib.request.urlopen(base+'/partition-page?id='+r['id']+'&n=0') as resp:self.assertIn('sandbox',resp.headers['Content-Security-Policy']);self.assertEqual(resp.read(),sun.read_member(k,self.page))
        with urllib.request.urlopen(base+'/partition-download?id='+r['id']) as resp:self.assertIn('index.json',zipfile.ZipFile(io.BytesIO(resp.read())).namelist())
        x=post('/maintenance-rollback',{'project':self.project,'generation':0});post('/maintenance-decide',{'project':self.project,'tick':x['id'],'candidate':self.key,'decision':'approve'});self.assertEqual(Maintenance().head(self.project)['package'],self.key);self.assertEqual(Maintenance().recover_member(self.project,self.page,1),sun.read_member(k,self.page))
        self.assertIn(b'Exact orchard',sun.read_member(self.key,self.page))
    def test_legacy_unmanaged_compatibility(self):
        k=sun.patch_page(self.key,0,'Standalone','Standalone body');capsule_studio.approve_revision(k,k);r=studio.partition_create(k);self.assertEqual(studio.partition_page(r['id'],0),sun.read_member(k,self.page))
    def test_managed_stale_and_sibling(self):
        studio.dispatch('/maintenance-initialize',{'project':self.project,'id':self.key});m=Maintenance();t=m.propose_patch(self.project,0,'A','A');s=m.propose_patch(self.project,0,'B','B');m.decide(t['id'],t['candidate'],'approve')
        self.assertRaises(ValueError,capsule_studio.approve_revision,s['candidate'],s['candidate']);self.assertRaises(ValueError,studio.dispatch,'/maintenance-patch',{'project':self.project,'expected':self.key,'n':0,'title':'C','body':'C'});self.assertRaises(ValueError,m.decide,s['id'],s['candidate'],'approve')
    def test_partition_receipt_integrity(self):
        r=studio.partition_create(self.key);_,p=studio.stored(r['id']);raw=p.read_bytes();p.write_bytes(raw[:-1]);self.assertRaises(ValueError,studio.partition_page,r['id'],0);self.assertRaises(ValueError,studio.partition_download,r['id'])
if __name__=='__main__':unittest.main(verbosity=2)
