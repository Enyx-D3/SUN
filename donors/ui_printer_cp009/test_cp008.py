import base64, io, json, shutil, tempfile, threading, unittest
from pathlib import Path
from http.server import ThreadingHTTPServer
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from PIL import Image
from printer_server import Printer,Handler

class ServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory();cls.p=Printer(Path(cls.tmp.name),catalog_url=None)
        cls.s=ThreadingHTTPServer(('127.0.0.1',0),Handler);cls.s.printer=cls.p
        cls.t=threading.Thread(target=cls.s.serve_forever,daemon=True);cls.t.start()
        cls.base=f'http://127.0.0.1:{cls.s.server_port}'
    @classmethod
    def tearDownClass(cls):cls.s.shutdown();cls.s.server_close();cls.p.close();cls.tmp.cleanup()
    def get(self,path):
        with urlopen(self.base+path,timeout=5) as f:
            c=f.read();return json.loads(c) if f.headers.get_content_type()=='application/json' else c
    def post(self,path,body,token=True):
        h={'Content-Type':'application/json'}
        if token:h['X-B2-Token']=self.p.token
        req=Request(self.base+path,json.dumps(body).encode(),headers=h,method='POST')
        with urlopen(req,timeout=5) as f:return json.loads(f.read())
    def png(self,at=(255,255,255,255)):
        im=Image.new('RGBA',(12,8),(240,241,243,255));im.putpixel((3,2),at)
        f=io.BytesIO();im.save(f,format='PNG');return base64.b64encode(f.getvalue()).decode()
    def test_01_health(self):self.assertTrue(self.get('/api/health')['ok'])
    def test_02_live_ui(self):self.assertIn(b'UI Printer',self.get('/'))
    def test_03_no_token(self):
        with self.assertRaises(HTTPError) as c:self.post('/api/timecard/start',{'task':'tap','operator':'QA'},token=False)
        self.assertEqual(c.exception.code,400)
    def test_04_timecard_ordered_and_restart(self):
        r=self.post('/api/timecard/start',{'task':'Search button','operator':'QA'})['run_id']
        with self.assertRaises(HTTPError):self.post('/api/timecard/mark',{'run_id':r,'stage':'final_output'})
        for stage in ['first_feedback','first_useful_output','final_output']:
            self.assertEqual(self.post('/api/timecard/mark',{'run_id':r,'stage':stage})['stage'],stage)
        self.post('/api/timecard/mark',{'run_id':r,'stage':'human_verdict','verdict':'PASS'})
        self.assertEqual(self.get('/api/runs')[0]['manual_verdict'],'PASS')
        # Separate reader to emulate reopening the exact persisted ledger
        from train_timecard import Ledger
        other=Ledger(self.p.path/'timecards.sqlite3')
        try:self.assertTrue(other.report(r)['complete'])
        finally:other.close()
    def test_05_upload_diff_and_receipt(self):
        a=self.post('/api/image/upload',{'name':'ref.png','b64':self.png()})
        b=self.post('/api/image/upload',{'name':'obs.png','b64':self.png((0,20,30,255))})
        d=self.post('/api/compare',{'reference':a['name'],'observed':b['name'],'tolerance':0,'exclusions':[]})
        self.assertEqual(d['pixels_changed'],1)
        self.assertFalse(d['within_tolerance_pass'])
        self.assertTrue((self.p.receipts/d['receipt']).exists())
        self.assertTrue(self.get(d['overlay_url']).startswith(b'\x89PNG'))
    def test_06_mask_specific_pixel(self):
        a=self.post('/api/image/upload',{'name':'base.png','b64':self.png()})
        b=self.post('/api/image/upload',{'name':'update.png','b64':self.png((0,20,30,255))})
        d=self.post('/api/compare',{'reference':a['name'],'observed':b['name'],'tolerance':0,'exclusions':[[3,2,4,3]]})
        self.assertTrue(d['within_tolerance_pass'])
        self.assertEqual(d['pixels_tested'],95)
    def test_07_mismatched_viewport(self):
        a=self.post('/api/image/upload',{'name':'small.png','b64':self.png()})
        img=Image.new('RGBA',(15,11)); f=io.BytesIO();img.save(f,format='PNG')
        b=self.post('/api/image/upload',{'name':'big.png','b64':base64.b64encode(f.getvalue()).decode()})
        with self.assertRaises(HTTPError):self.post('/api/compare',{'reference':a['name'],'observed':b['name']})
    def test_08_no_arbitrary_file_read(self):
        with self.assertRaises(HTTPError):self.get('/api/image/..%2F..%2Fetc%2Fpasswd')
    def test_09_reviews_separate(self):
        result=self.post('/api/review',{'what':'candidate one','score':4,'note':'Readable'})
        self.assertEqual(result['type'],'human_taste_review_not_pixel_verification')
        self.assertEqual(self.get('/api/reviews')[-1]['score'],4)
    def test_10_snapshot_declared(self):self.assertEqual(self.get('/api/catalog')['_source'],'SAVED_SNAPSHOT_NOT_LIVE')
    def test_11_search_not_faked(self):
        with self.assertRaises(HTTPError):self.get('/api/search?q=MassText')
    def test_12_capture_no_internet(self):
        with self.assertRaises(HTTPError):self.post('/api/image/capture',{'url':'https://example.com/','width':1000,'height':600})

if __name__=='__main__': unittest.main()
