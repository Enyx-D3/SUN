"""Bounded native donor visual calibration and actual static-page capture."""
import hashlib,io,json,tempfile
from pathlib import Path
import sun,visual_bridge,capsule_studio
from donors.visual_cp002.engine.visual_engine import make_spec,build_html
from donors.visual_cp002.engine.mrs_zero_llm import DeterministicMRS
from donors.visual_cp002.engine.simulator_bridge import state_hash

def calibration(seed,headline,accent):
    if type(seed)is not int or not 0<=seed<=10000 or not isinstance(headline,str) or not 1<=len(headline)<=120:raise ValueError('Invalid calibration stimulus')
    import re
    if not isinstance(accent,str) or not re.fullmatch(r'#[0-9a-fA-F]{6}',accent):raise ValueError('Expected hex accent')
    base=make_spec(seed);goal={'title':headline,'subtitle':'Synthetic visual calibration only — illustrative data, not measured results.','theme.accent':accent,'min_contrast':4.5}
    result=DeterministicMRS().solve(base,goal)
    if result['status']!='PASS' or result['final_residual']:raise ValueError('Unresolved visual goal')
    raw=build_html(result['scene']).encode();rid=hashlib.sha256(raw).hexdigest()
    receipt={'id':rid,'scene_sha256':state_hash(result['scene']),'html_sha256':rid,'scope':'Synthetic donor dashboard calibration, not general web manufacturing','goal':goal,'solver':{k:v for k,v in result.items() if k!='scene'}}
    sun.Store('calibration_html',True)[rid]=raw;sun.Store('calibration_receipts')[rid]=receipt;return receipt

def calibration_html(rid):
    raw=sun.Store('calibration_html',True)[rid]
    if hashlib.sha256(raw).hexdigest()!=rid:raise ValueError('Calibration identity mismatch')
    return raw

def capture(raw,viewport):
    if viewport not in ('mobile','desktop'):raise ValueError('Unsupported viewport')
    from playwright.sync_api import sync_playwright
    from donors.visual_cp002.engine.printer_core import browser_path
    w,h=(390,844) if viewport=='mobile' else (1200,800)
    with sync_playwright() as p:
        browser=p.chromium.launch(headless=True,executable_path=browser_path(),args=['--disable-dev-shm-usage','--disable-gpu','--hide-scrollbars'])
        try:
            ctx=browser.new_context(viewport={'width':w,'height':h},device_scale_factor=1,java_script_enabled=False,offline=True,reduced_motion='reduce')
            ctx.route('**/*',lambda route:route.abort());page=ctx.new_page();page.set_content(raw.decode('utf8'),wait_until='load',timeout=10000)
            return page.screenshot(type='png',animations='disabled',timeout=10000),{'viewport':[w,h]}
        finally:browser.close()

def compare_revisions(parent,child,n,viewport):
    pm,pi,_=capsule_studio.snapshot(parent);cm,ci,actual_parent=capsule_studio.snapshot(child)
    if actual_parent!=parent or not 0<=n<len(cm['pages']) or cm['pages'][n]['path']!=pm['pages'][n]['path']:raise ValueError('Direct parent and same page required')
    path=cm['pages'][n]['path'];before,layout=capture(sun.read_member(parent,path),viewport);after,_=capture(sun.read_member(child,path),viewport)
    result=visual_bridge.compare_page(child,n,ci[path],before,after)
    # Separate receipt augments, not rewrites, the existing native evidence record.
    record={'schema':'sun.visual.capture/1','parent':parent,'child':child,'page':path,'parent_sha256':pi[path],'child_sha256':ci[path],'viewport':layout['viewport'],'native_comparison_id':result['id'],'scope':'actual exact static page bytes, offline browser capture; no human/functional certification'}
    rid=sun.digest(record);sun.Store('capture_receipts')[rid]=record;return {'id':rid,**record,'comparison':result}
