import tempfile,pathlib,threading
from playwright.sync_api import sync_playwright
import sun
with tempfile.TemporaryDirectory() as d:
 sun.DB=pathlib.Path(d)/'state.db'
 server=sun.ThreadingHTTPServer(('127.0.0.1',0),sun.Handler);threading.Thread(target=server.serve_forever,daemon=True).start()
 try:
  with sync_playwright() as p:
   browser=p.chromium.launch(executable_path='/usr/bin/chromium',headless=True,args=['--no-sandbox','--disable-dev-shm-usage']);page=browser.new_page(viewport={'width':390,'height':844});page.set_default_timeout(5000);errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
   page.goto(f'http://127.0.0.1:{server.server_port}');assert page.locator('#studio').is_hidden();assert page.locator('#sun').is_visible();print('PASS blank opening at 390px',flush=True)
   page.locator('#sun').click();page.locator('#intention').fill('Fashion editorial concept');page.locator('#play').click();page.wait_for_function("!document.querySelector('#approve').disabled");page.locator('#approve').click();page.wait_for_function("!document.querySelector('#make').disabled");page.locator('#make').click();page.wait_for_function("!document.querySelector('#player').hidden");print('PASS browser intake approval playback',flush=True)
   page.locator('[data-view=cal]').click();page.locator('[data-choice=A]').click();assert page.locator('#count').inner_text()=='1';page.reload();page.locator('#sun').click();page.locator('[data-view=cal]').click();assert page.locator('#count').inner_text()=='1';print('PASS calibration persists across reload',flush=True)
   for w in [390,960,1440]:
    page.set_viewport_size({'width':w,'height':900});assert page.evaluate('document.documentElement.scrollWidth<=innerWidth');print('PASS layout width',w,flush=True)
   assert not errors,errors;print('PASS no uncaught JS errors',flush=True);browser.close()
 finally:server.shutdown();server.server_close()
