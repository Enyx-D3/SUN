"""New direct-editor → canonical ASIF → comparator integration tests."""
import base64,io,json,tempfile,threading,unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request,urlopen
from http.server import ThreadingHTTPServer
from PIL import Image
from printer_server import Printer,Handler

class EditorIntegration(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.temp=tempfile.TemporaryDirectory(prefix='ui_cp009_')
  cls.printer=Printer(Path(cls.temp.name))
  cls.server=ThreadingHTTPServer(('127.0.0.1',0),Handler);cls.server.printer=cls.printer
  cls.thread=threading.Thread(target=cls.server.serve_forever,daemon=True);cls.thread.start()
  cls.base='http://127.0.0.1:'+str(cls.server.server_port)
 @classmethod
 def tearDownClass(cls):
  cls.server.shutdown();cls.server.server_close();cls.printer.close();cls.temp.cleanup()
 def req(self,url,body=None,token=True):
  h={}
  if body is not None:
   h['Content-Type']='application/json'
   if token:h['X-B2-Token']=self.printer.token
  r=Request(self.base+url,data=json.dumps(body).encode() if body is not None else None,headers=h,method='POST' if body is not None else 'GET')
  with urlopen(r,timeout=8) as f:
   raw=f.read();return json.loads(raw) if f.headers.get_content_type()=='application/json' else raw
 def png(self,change=False):
  image=Image.new('RGBA',(23,19),(246,249,252,255))
  if change:image.putpixel((8,7),(255,0,130,255))
  b=io.BytesIO();image.save(b,format='PNG');return base64.b64encode(b.getvalue()).decode()
 def upload(self,change=False):return self.req('/api/image/upload',{'name':'fixture.png','b64':self.png(change)})
 def test_01_editor_is_local_file(self):
  data=self.req('/editor?source=valid.png');self.assertIn(b'Local Editing Carriage',data);self.assertIn(b'/api/editor/commit',data)
 def test_02_upload_is_exact_ASIF(self):
  item=self.upload();self.assertTrue(item['asif']['exact_replay']);self.assertEqual(self.printer.vault.read(item['asif']['logical_id']),base64.b64decode(self.png()))
 def test_03_complete_edit_and_comparison(self):
  source=self.upload();res=self.req('/api/editor/commit',{'source':source['name'],'b64':self.png(True),'note':'Annotate failure'});
  self.assertTrue(res['edited']['asif']['exact_replay']);self.assertEqual(res['comparison']['pixels_changed'],1)
  self.assertNotEqual(source['name'],res['edited']['name']);self.assertTrue((self.printer.receipts/res['journal']).exists())
  self.assertEqual(res['comparison']['reference'],source['name']);self.assertEqual(res['comparison']['observed'],res['edited']['name'])
  self.assertEqual(res['journal_asif']['sha256'],self.printer.vault.lab.verify(res['journal_asif']['logical_id'])['sha256'])
  self.__class__.result=res;self.__class__.original=source
 def test_04_original_unchanged(self):
  self.assertEqual(self.printer.vault.read(self.original['asif']['logical_id']),base64.b64decode(self.png()))
  self.assertEqual((self.printer.images/self.original['name']).read_bytes(),base64.b64decode(self.png()))
 def test_05_overlay_in_ASIF(self):
  r=self.result['comparison']; self.assertTrue(r['asif_overlay']['exact_replay'])
  self.assertEqual(self.printer.vault.read(r['asif_overlay']['logical_id']),(self.printer.images/r['overlay']).read_bytes())
 def test_06_diff_receipt_in_ASIF(self):
  r=self.result['comparison'];self.assertEqual(self.printer.vault.read(r['asif_receipt']['logical_id']),(self.printer.receipts/r['receipt']).read_bytes())
 def test_07_editor_journal_in_ASIF(self):
  r=self.result; j=json.loads(self.printer.vault.read(r['journal_asif']['logical_id']))
  self.assertEqual(j['source'],self.original['name']);self.assertEqual(j['human_verdict'],'NOT_YET_REVIEWED')
 def test_08_restart_persists(self):
  from asif_bridge import EvidenceVault
  v=EvidenceVault(self.printer.path/'asif_lab')
  try:self.assertEqual(v.read(self.result['edited']['asif']['logical_id']),base64.b64decode(self.png(True)))
  finally:v.close()
 def test_09_edits_query(self):
  records=self.req('/api/edits');self.assertTrue(records);self.assertEqual(records[0]['receipt'],self.result['journal'])
 def test_10_editor_rejects_unauthorized(self):
  with self.assertRaises(HTTPError) as err:self.req('/api/editor/commit',{'source':self.original['name'],'b64':self.png()},token=False)
  self.assertEqual(err.exception.code,400)
 def test_11_editor_rejects_unknown_source(self):
  with self.assertRaises(HTTPError):self.req('/api/editor/commit',{'source':'absent.png','b64':self.png()})
 def test_12_editor_rejects_invalid_png(self):
  with self.assertRaises(HTTPError):self.req('/api/editor/commit',{'source':self.original['name'],'b64':base64.b64encode(b'not png').decode()})
 def test_13_health_storage_truth(self):self.assertEqual(self.req('/api/health')['storage'],'canonical_CP064_ASIF')
 def test_14_edited_record_has_exact_virtual_mapping(self):
  assert self.result['edited']['asif']['virtual']['start']>=0
 def test_16_dimension_change_is_recorded_but_not_pixel_verifiable(self):
  other=Image.new('RGBA',(31,20),(250,250,250,255));out=io.BytesIO();other.save(out,format='PNG')
  r=self.req('/api/editor/commit',{'source':self.original['name'],'b64':base64.b64encode(out.getvalue()).decode()})
  self.assertTrue(r['edited']['asif']['exact_replay'])
  self.assertEqual(r['comparison']['status'],'NOT_COMPARABLE_DIMENSIONS')
  self.assertFalse(r['comparison']['within_tolerance_pass'])
 def test_15_source_search_not_misrepresented(self):
  with self.assertRaises(HTTPError):self.req('/api/search?q=Test')

if __name__=='__main__':unittest.main()
