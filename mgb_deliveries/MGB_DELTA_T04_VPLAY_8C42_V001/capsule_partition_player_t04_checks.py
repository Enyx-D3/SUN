import tempfile,threading,unittest,urllib.request,urllib.error
from pathlib import Path
from unittest.mock import patch
from playwright.sync_api import sync_playwright
import sun,capsule_partition_t04 as p,capsule_partition_player_t04 as player
class Player(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.tmp=tempfile.TemporaryDirectory();sun.DB=Path(cls.tmp.name)/'sun.db';files=[sun.inspect_file(f'Chapter-{i}.txt',f'Exact text {i}'.encode()) for i in range(3)];b=sun.brief({'intention':'Reader'},files,profile='reader');cls.key=sun.manufacture(b,sun.approve(b));cls.bundle=Path(cls.tmp.name)/'p.zip';cls.receipt=p.create(cls.key,cls.bundle);cls.server=player.server(cls.bundle,cls.receipt['index_sha256'],0);cls.thread=threading.Thread(target=cls.server.serve_forever,daemon=True);cls.thread.start();cls.url=f'http://127.0.0.1:{cls.server.server_port}'
 @classmethod
 def tearDownClass(cls):cls.server.shutdown();cls.server.server_close();cls.thread.join();cls.tmp.cleanup()
 def test_http(self):
  with urllib.request.urlopen(self.url+'/page?n=1') as r:self.assertIn('sandbox',r.headers['Content-Security-Policy']);self.assertIn(b'Exact text 1',r.read())
  for q in ('-1','9999','0&n=1','0&x=1'):
   with self.assertRaises(urllib.error.HTTPError):urllib.request.urlopen(self.url+'/page?n='+q)
 def test_offline_desktop_and_mobile_controls(self):
  with sync_playwright() as w:
   browser=w.chromium.launch(executable_path='/usr/bin/chromium',headless=True,args=['--no-sandbox']);
   try:
    for width,height in [(1365,900),(390,844)]:
     with self.subTest(width=width):
      page=browser.new_page(viewport={'width':width,'height':height});requests=[];page.on('request',lambda r:requests.append(r.url));page.set_content(player.ui(p.index(self.bundle,self.receipt['index_sha256'])).decode());self.assertTrue(page.locator('#desk').is_hidden());self.assertTrue(page.locator('#frame').is_hidden());self.assertFalse(any('/page?' in r for r in requests));page.locator('#sun').click();page.locator('#q').fill('Chapter-1');self.assertEqual(page.locator('#sel option').count(),1);self.assertFalse(any('/page?' in r for r in requests));page.locator('#play').click();self.assertEqual(page.locator('#frame').get_attribute('src'),'/page?n=1');self.assertEqual(page.locator('#frame').get_attribute('sandbox'),'');page.locator('#sun').click();page.locator('#next').click();self.assertEqual(page.locator('#frame').get_attribute('src'),'/page?n=2');self.assertTrue(page.evaluate('document.documentElement.scrollWidth<=innerWidth'));page.close();raw=p.page(self.bundle,self.receipt['index_sha256'],1);static=browser.new_page(viewport={'width':width,'height':height},java_script_enabled=False);static.set_content(raw.decode());self.assertTrue(static.get_by_text('Exact text 1').is_visible());static.close()
   finally:browser.close()
if __name__=='__main__':unittest.main(verbosity=2)
