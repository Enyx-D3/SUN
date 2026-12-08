"""CP002 experimental simulator interfaces. NOT the original H2/H3/H4 executable.
H2/H4 forward-state surrogate and CPU 2D Gaussian-splat candidate. Explicit gates prevent
misrepresenting the provenance of either as a recovered native subsystem.
"""
import copy, hashlib, json, math, re
from pathlib import Path
from PIL import Image
import numpy as np
from .visual_engine import make_spec

PROVENANCE = {"h2_h4":"CP002 local deterministic forward-state surrogate, NOT original H2/H4 simulator", "h3":"CP002 CPU 2D Gaussian compositor, NOT native H3 GPU Gaussian renderer"}

def canonical(v): return json.dumps(v,sort_keys=True,separators=(',',':'),ensure_ascii=True)
def state_hash(spec): return hashlib.sha256(canonical(spec).encode()).hexdigest()

def validate(s):
    if not isinstance(s,dict) or s.get('schema')!='brain2.visual.scene.v1': raise ValueError('unrecognized schema')
    if not isinstance(s.get('bars'),list) or len(s['bars'])!=12 or any(type(x) is not int or x<0 or x>100 for x in s['bars']):raise ValueError('invalid bars')
    for k in ('title','subtitle','project'):
        if not isinstance(s.get(k),str) or len(s[k])>200:raise ValueError('invalid '+k)
    for k in ('active','fps','latency','delta','completed'):
        if not isinstance(s.get(k),str) or len(s[k])>50:raise ValueError('invalid '+k)
    if not isinstance(s.get('theme'),dict):raise ValueError('invalid theme')
    for k in ('accent','accent2','glow','hero','surface','ink'):
        if not isinstance(s['theme'].get(k),str) or not re.fullmatch(r'[#\w.,()%\s+-]{1,80}',s['theme'][k]):raise ValueError('invalid theme '+k)
    return s

def forward(base, actions):
    """Deterministic transaction + replay audit; reject unknown fields before changing state."""
    current=copy.deepcopy(validate(base)); receipts=[]
    allowed={'title','subtitle','project','active','fps','latency','delta','completed','theme.accent','theme.accent2','theme.glow','theme.hero','theme.surface','theme.ink'}
    for i,a in enumerate(actions):
        field=a.get('field');value=a.get('value')
        if field not in allowed:raise ValueError('field denied: '+str(field))
        before=state_hash(current)
        if field.startswith('theme.'):
            current['theme'][field.split('.')[1]]=value
        else: current[field]=value
        validate(current)
        receipts.append({'step':i,'field':field,'from':before,'to':state_hash(current),'value':value})
    fresh=copy.deepcopy(base)
    for a in actions:
        if a['field'].startswith('theme.'):fresh['theme'][a['field'][6:]]=a['value']
        else:fresh[a['field']]=a['value']
    if state_hash(current)!=state_hash(fresh):raise AssertionError('replay hash divergence')
    return current,receipts

def gaussian_splat_png(outfile,seed=0,width=560,height=280):
    """Reference CPU alpha-over compositor with depth-ordered elliptical Gaussian blobs."""
    import time
    st=time.perf_counter();rng=np.random.default_rng(seed);yy,xx=np.mgrid[:height,:width]
    canvas=np.zeros((height,width,3),dtype=np.float32);canvas[:]=[9.,13.,29.]
    splats=[]
    for i in range(28):
        x=float(rng.uniform(.08,.93)*width); y=float(rng.uniform(.02,1.1)*height)
        sx=float(rng.uniform(10,100));sy=float(rng.uniform(8,43));ang=float(rng.uniform(0,math.pi))
        color=np.array([rng.uniform(75,245),rng.uniform(90,225),rng.uniform(130,255)],dtype=np.float32)
        ca,sa=math.cos(ang),math.sin(ang);dx=xx-x;dy=yy-y
        dist=((ca*dx+sa*dy)/sx)**2+((-sa*dx+ca*dy)/sy)**2
        alpha=(np.exp(-.5*dist)*rng.uniform(.08,.65)).astype(np.float32)
        canvas=canvas*(1-alpha[...,None])+color[None,None,:]*alpha[...,None]
        splats.append({'x':round(x,2),'y':round(y,2),'sx':round(sx,2),'sy':round(sy,2)})
    img=Image.fromarray(np.uint8(np.clip(canvas,0,255)),'RGB');outfile=Path(outfile);outfile.parent.mkdir(parents=True,exist_ok=True);img.save(outfile)
    return {'provenance':PROVENANCE['h3'],'splats':len(splats),'size':[width,height],'elapsed_ms':round((time.perf_counter()-st)*1000,3),'sha256':hashlib.sha256(outfile.read_bytes()).hexdigest(),'output':str(outfile)}
