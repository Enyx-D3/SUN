"""B2 UI Printer CP002 image pipeline: actual Chromium capture, CP007 strict geometry and CP001 local mask enhancement."""
from __future__ import annotations
import json, hashlib, time, io
from pathlib import Path
from PIL import Image, ImageChops,ImageDraw
from playwright.sync_api import sync_playwright
from .visual_engine import build_html,make_spec
from .simulator_bridge import validate,forward,state_hash
from .train_timecard import compare_ui
from .brain2_masked_enhance import enhance_region

def file_sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def browser_path():
    import shutil
    return shutil.which('chromium') or shutil.which('google-chrome') or '/usr/bin/chromium'

def capture(spec,path,device='desktop',png=True):
    validate(spec)
    w,h=(1200,800) if device=='desktop' else (390,844) if device=='mobile' else (768,1000)
    dest=Path(path);dest.parent.mkdir(parents=True,exist_ok=True)
    now=time.perf_counter();html=build_html(spec)
    with sync_playwright() as p:
        b=p.chromium.launch(headless=True,executable_path=browser_path(),args=['--no-sandbox','--disable-dev-shm-usage','--disable-gpu','--hide-scrollbars'])
        context=b.new_context(viewport={'width':w,'height':h},device_scale_factor=1,reduced_motion='reduce')
        page=context.new_page();page.set_content(html,wait_until='load')
        layout=page.evaluate('''()=>({width:innerWidth,scrollWidth:document.documentElement.scrollWidth,header:document.querySelector('#main-title').textContent,
            targets:[...document.querySelectorAll('button,.cta')].map(e=>{const r=e.getBoundingClientRect();return {text:e.textContent.trim(),width:r.width,height:r.height}}),
            overflowElements:[...document.querySelectorAll('.main,.tile,.panel')].filter(e=>e.scrollWidth>e.clientWidth+2&&getComputedStyle(e).overflowX!=='hidden').length})''')
        if layout['scrollWidth']>w+2 or layout['overflowElements']:raise ValueError('horizontal layout overflow')
        if layout['header']!=spec['title']:raise ValueError('semantic mismatch')
        page.screenshot(path=str(dest),type='png',animations='disabled')
        b.close()
    return {'image':str(dest),'sha256':file_sha(dest),'width':w,'height':h,'elapsed_ms':round((time.perf_counter()-now)*1000,2),'layout':layout,'input_sha256':state_hash(spec),'engine':'Chromium PIL-backed screenshot capture, NOT native H3'}

def strict_compare(ref,obs,tolerance=0):
    a=Image.open(ref).convert('RGBA');b=Image.open(obs).convert('RGBA')
    if a.size!=b.size:raise ValueError('image size mismatch')
    exact=(a.tobytes()==b.tobytes())  # RGBA getbbox can miss RGB-only changes when alpha diff is zero
    diff=ImageChops.difference(a.convert('RGB'),b.convert('RGB')).convert('L')
    hist=diff.histogram();changed=sum(hist[1:]);w,h=a.size
    result={'reference_sha256':file_sha(ref),'observed_sha256':file_sha(obs),'pixels_changed':changed,'pixels_total':w*h,'fraction_changed':round(changed/(w*h),8),'strict_pixel_equal':exact,'max_luminance_difference':max([i for i,v in enumerate(hist) if v] or [0]),'visual_tolerance_001pct_pass':changed/(w*h)<=.0001,'type':'strict natural-size pixel comparison, no exclusions'}
    return result

def enhanced_masked(source,output,box):
    src=Image.open(source).convert('RGBA');w,h=src.size
    x0,y0,x1,y1=[int(k) for k in box]
    if not (0<=x0<x1<=w and 0<=y0<y1<=h):raise ValueError('invalid mask rectangle')
    m=Image.new('L',src.size,0);ImageDraw.Draw(m).rectangle((x0,y0,x1-1,y1-1),fill=255)
    result,receipt=enhance_region(src,m)
    Path(output).parent.mkdir(parents=True,exist_ok=True);result.save(output)
    receipt.update({'image':str(output),'sha256':file_sha(output),'source_sha256':file_sha(source),'box':[x0,y0,x1,y1],'engine':'recovered CP001 masked PIL enhancement, not PhotoCraft Rust'})
    return receipt
