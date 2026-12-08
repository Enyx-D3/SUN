from pathlib import Path
from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    browser=p.chromium.launch(executable_path='/usr/bin/chromium',headless=True,args=['--no-sandbox','--disable-dev-shm-usage'])
    page=browser.new_page(viewport={'width':390,'height':844});page.set_default_timeout(4000)
    errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
    page.set_content(Path('examples/dashboard.html').read_text())
    assert page.locator('#desk').is_hidden() and page.locator('#frame').is_hidden() and page.locator('#sun').is_visible()
    print('PASS blank opening with sun only')
    page.locator('#sun').click();page.locator('#play').click();page.frame_locator('#frame').get_by_text('Supplied datasets',exact=True).wait_for();print('PASS explicit Play mounts dashboard')
    page.locator('#sun').click();page.locator('#q').fill('91');assert page.locator('#sel option').count()==1;page.locator('#play').click();page.frame_locator('#frame').get_by_text('91',exact=True).wait_for();print('PASS content search selects actual CSV value')
    page.locator('#sun').click();page.locator('#q').fill('no-such-fixture');assert page.locator('#play').is_disabled();print('PASS no matching page prevents Play')
    assert not errors,errors
    browser.close()
