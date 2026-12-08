"""Brain2 visual experiment CP001: an independent, deterministic UI-scene adapter.
Not the original H2/H3/H4 simulator. Designed to accept external JSON scene state.
"""
from __future__ import annotations
import json, html, random
from dataclasses import dataclass, asdict
from typing import Any

THEMES = [
    {"accent":"#a893ff","accent2":"#55d8ff","glow":"rgba(157,118,255,.32)","hero":"#1b153a","surface":"#0f1425","ink":"#f6f4ff"},
    {"accent":"#70ffcf","accent2":"#91cbff","glow":"rgba(56,255,180,.25)","hero":"#0e3434","surface":"#0c1c24","ink":"#eefff8"},
    {"accent":"#ffb47c","accent2":"#ff78ba","glow":"rgba(255,147,82,.27)","hero":"#3d1d2e","surface":"#211923","ink":"#fff5eb"},
    {"accent":"#83c9ff","accent2":"#a29aff","glow":"rgba(91,165,255,.27)","hero":"#142c43","surface":"#111b2b","ink":"#ecf7ff"},
]
PROJECTS = ['Quantum Surface','Cortex Laboratory','Spatial Browser','Vision Studio','Neural Canvas','Orbit Protocol','Context Fields','Adaptive Render']


def make_spec(seed: int, archetype: str='cortex') -> dict[str, Any]:
    rng = random.Random(seed)
    base = THEMES[seed % len(THEMES)].copy()
    scales = [42,51,67,84,73,91,68,79,62,88,76,94]
    bars = [min(96,max(20,x+rng.randint(-18,18))) for x in scales]
    return {
        'schema':'brain2.visual.scene.v1', 'seed':seed,'archetype':archetype,
        'theme':base,
        'title':['Your ideas, in motion.','Build beyond the frame.','Design, at the speed of thought.','Turn thought into form.'][seed%4],
        'subtitle':'A living workspace for intelligence, design, and simulation.',
        'active':f'{rng.randint(1200,9899):,}',
        'fps':str(rng.randint(104,176)),
        'latency':str(rng.randint(6,19)),
        'project':PROJECTS[seed % len(PROJECTS)],
        'tasks':str(rng.randint(18,87)),
        'bars':bars,
        'delta':f'+{rng.randint(12,57)}.{rng.randint(0,9)}%',
        'completed':f'{rng.randint(61,98)}%',
    }

STYLE = r'''
:root{--accent:#a893ff;--accent2:#55d8ff;--glow:rgba(157,118,255,.32);--hero:#1b153a;--surface:#0f1425;--ink:#f6f4ff}
*{box-sizing:border-box}html,body{margin:0;min-height:100%;}body{font-family:Arial,Helvetica,sans-serif;background:#080c18;color:var(--ink);font-size:14px;-webkit-font-smoothing:antialiased}
.app{display:grid;grid-template-columns:224px minmax(0,1fr);min-height:100vh;max-width:100%;overflow:hidden}
.sidebar{padding:30px 19px;display:flex;flex-direction:column;border-right:1px solid rgba(255,255,255,.08);background:#0b0f1d;min-width:0}
.brand{display:flex;align-items:center;gap:10px;margin:0 0 49px;padding:0 12px;color:#fff;font-size:17px;letter-spacing:-.4px;font-weight:800}
.brandmark{width:31px;height:31px;position:relative;border-radius:11px;background:linear-gradient(135deg,var(--accent),var(--accent2));box-shadow:0 0 24px var(--glow)}.brandmark:after{content:'✦';position:absolute;left:9px;top:6px;color:#151526;font-size:16px}
.side-label{margin:0 12px 13px;text-transform:uppercase;letter-spacing:2px;font-size:9px;color:#70758a;font-weight:700}
.nav{display:flex;align-items:center;gap:12px;padding:13px 14px;color:#9699ab;border-radius:12px;font-size:12px;font-weight:600;margin-bottom:5px}.nav.active{color:#f9f6ff;background:linear-gradient(90deg,rgba(151,124,245,.25),rgba(151,124,245,.06));box-shadow:inset 3px 0 0 var(--accent)}.nav-icon{font-size:17px;min-width:20px}
.side-bottom{margin-top:auto;border-radius:17px;padding:17px;background:linear-gradient(160deg,#20203d,#11172b);border:1px solid rgba(255,255,255,.07)}.side-bottom small{font-size:10px;color:#a4a8ba}.side-bottom h4{margin:9px 0 8px;font-size:14px}.mini-meter{height:5px;border-radius:8px;background:#303851;margin-top:12px;overflow:hidden}.mini-meter:after{content:'';display:block;width:74%;height:100%;background:var(--accent)}
.main{padding:26px 35px 34px;min-width:0;overflow:hidden}.top{display:flex;justify-content:space-between;align-items:center;gap:14px;margin-bottom:25px;min-width:0}.breadcrumb{color:#9297ad;font-size:12px}.breadcrumb b{color:#eef0ff}.toolbar{display:flex;align-items:center;gap:10px}.search{border:1px solid rgba(255,255,255,.1);border-radius:11px;padding:10px 16px;color:#8c91a9;font-size:11px;min-width:210px}.topbtn{border:1px solid rgba(255,255,255,.1);width:34px;height:34px;border-radius:11px;display:grid;place-items:center;background:#11172b}.avatar{width:34px;height:34px;border-radius:11px;display:grid;place-items:center;color:#111622;background:linear-gradient(135deg,#ffd6b9,#b89cff);font-weight:800;font-size:11px}
.heading{display:flex;justify-content:space-between;align-items:end;margin-bottom:20px}.eyebrow{font-size:10px;letter-spacing:2.5px;text-transform:uppercase;color:var(--accent);font-weight:800}.heading h1{font-size:28px;letter-spacing:-1.1px;margin:9px 0 7px;line-height:1.14}.muted{color:#8990a5;font-size:12px;margin:0}.outline{border:1px solid rgba(255,255,255,.15);padding:11px 14px;border-radius:10px;background:#141a2c;color:#cfd3e6;font-size:11px}
.hero{height:242px;background:radial-gradient(ellipse at 80% 55%,var(--glow) 0%,transparent 38%),linear-gradient(115deg,var(--hero),#111529 78%);border:1px solid rgba(255,255,255,.1);border-radius:22px;position:relative;overflow:hidden;padding:32px;margin-bottom:19px}.hero-copy{position:relative;z-index:2;max-width:420px}.pill{display:inline-block;font-size:9px;letter-spacing:1.5px;border:1px solid rgba(255,255,255,.17);padding:8px 12px;border-radius:18px;background:rgba(255,255,255,.06);color:#ded9ff}.hero h2{font-size:27px;line-height:1.14;letter-spacing:-.8px;margin:17px 0 9px}.hero p{font-size:11px;line-height:1.6;max-width:330px;color:#acaec3}.cta{display:inline-block;padding:12px 16px;margin-top:6px;border-radius:10px;background:var(--accent);color:#0c0d1b;font-size:11px;font-weight:800}.hero-world{position:absolute;right:5.5%;top:-55px;width:370px;height:340px;filter:drop-shadow(0 0 34px var(--glow));transform:rotate(-23deg)}.ring{position:absolute;inset:18%;border:1px solid var(--accent);border-radius:50%;box-shadow:inset 0 0 28px var(--glow),0 0 40px var(--glow)}.ring.a{transform:rotateY(64deg);border-width:2px}.ring.b{transform:rotateX(66deg);border-color:var(--accent2)}.ring.c{inset:8%;border-color:rgba(240,236,255,.33);transform:rotateZ(25deg) rotateX(61deg)}.orb{position:absolute;inset:38%;border-radius:50%;background:radial-gradient(circle at 28% 27%,#e8faff,var(--accent) 25%,#463d8e 71%,#1b1838);box-shadow:0 0 20px 8px var(--glow)}.star{position:absolute;color:var(--accent2);font-size:16px}.star.one{top:20%;left:20%}.star.two{bottom:20%;right:15%}.star.three{top:48%;right:4%}
.metrics{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:14px;margin-bottom:18px}.tile{min-width:0;background:#111729;border:1px solid rgba(255,255,255,.085);border-radius:17px;padding:17px 18px;min-height:108px}.tile-top{display:flex;justify-content:space-between;align-items:center;margin-bottom:16px}.tile-top span{color:#9da2b7;font-size:10px}.tile-icon{font-size:13px;color:var(--accent2)}.stat-value{font-size:25px;letter-spacing:-.6px;font-weight:800}.stat-note{font-size:9px;color:#8e99ac;margin-top:7px}.stat-note em{color:#72eac0;font-style:normal}
.lower{display:grid;grid-template-columns:minmax(0,1.35fr) minmax(0,.85fr);gap:17px}.panel{min-width:0;overflow:hidden;border:1px solid rgba(255,255,255,.09);background:#111729;border-radius:17px;padding:19px}.panelhead{display:flex;align-items:center;justify-content:space-between;margin-bottom:14px}.panelhead h3{margin:0;font-size:14px;letter-spacing:-.1px}.panelhead small{color:#898da8;font-size:10px}.bars{height:124px;display:flex;align-items:end;justify-content:space-between;gap:10px;padding:4px 7px 0;position:relative;border-bottom:1px solid rgba(255,255,255,.12);background:repeating-linear-gradient(to top,rgba(255,255,255,.037) 0 1px,transparent 1px 30px)}.bar{flex:1;height:40%;min-width:0;max-width:30px;background:linear-gradient(to top,var(--accent),var(--accent2));border-radius:6px 6px 0 0;opacity:.9}.axis{display:flex;justify-content:space-between;color:#858aa5;font-size:9px;margin-top:11px;padding:0 4px}.projectrow{display:flex;gap:11px;align-items:center;padding:11px 0;border-top:1px solid rgba(255,255,255,.07)}.projecticon{border-radius:10px;background:#30284e;width:33px;height:33px;display:grid;place-items:center;color:var(--accent)}.projectname{font-size:11px;font-weight:bold}.projectsub{font-size:9px;color:#83899d;margin-top:4px}.status{margin-left:auto;color:#7ee5c1;background:rgba(50,195,148,.12);font-size:9px;padding:6px 8px;border-radius:18px}.foot{padding-top:14px;text-align:right;font-size:9px;color:#565d78}
@media(max-width:950px){.app{grid-template-columns:72px minmax(0,1fr)}.sidebar{padding:25px 12px}.brand{font-size:0;padding:0;margin:0 auto 40px}.side-label,.nav-text,.side-bottom{display:none}.nav{justify-content:center;padding:13px 8px}.nav-icon{font-size:19px}.main{padding:22px}.hero-world{right:-90px;opacity:.75}.search{min-width:120px}}
@media(max-width:600px){.app{display:block}.sidebar{position:static;display:flex;flex-direction:row;align-items:center;padding:9px 15px;border-right:0;border-bottom:1px solid #292c43}.brand{margin:0 auto 0 0}.sidebar .nav{display:none}.main{padding:19px 15px}.top{margin-bottom:25px}.search{display:none}.heading h1{font-size:23px}.outline{display:none}.hero{height:245px;padding:22px}.hero h2{font-size:24px;max-width:270px}.hero p{max-width:230px}.hero-world{opacity:.34;right:-185px;top:-5px}.metrics{grid-template-columns:repeat(2,minmax(0,1fr));gap:10px}.tile{padding:14px;min-height:97px}.stat-value{font-size:23px}.lower{grid-template-columns:minmax(0,1fr)}.foot{text-align:center}}
'''

HTML = '''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Brain2 Visual Studio CP001</title><style>__STYLE__</style></head>
<body><div class="app"><aside class="sidebar"><div class="brand"><span class="brandmark"></span>BRAIN2 <span style="font-weight:300;color:#898ca7">STUDIO</span></div><div class="side-label">Workspace</div>
<div class="nav active"><span class="nav-icon">◈</span><span class="nav-text">Overview</span></div><div class="nav"><span class="nav-icon">⌘</span><span class="nav-text">My simulations</span></div><div class="nav"><span class="nav-icon">▣</span><span class="nav-text">Visual lab</span></div><div class="nav"><span class="nav-icon">◇</span><span class="nav-text">Assets & library</span></div><div class="nav"><span class="nav-icon">◉</span><span class="nav-text">Cortex engine</span></div><p class="side-label" style="margin-top:30px">System</p><div class="nav"><span class="nav-icon">⚙</span><span class="nav-text">Settings</span></div>
<div class="side-bottom"><small>YOUR WORKSPACE</small><h4>Infinite possibility.</h4><small>Explore beyond the limits of static pixels.</small><div class="mini-meter"></div></div></aside><main class="main">
<div class="top"><span class="breadcrumb">Workspace <span style="opacity:.5">/</span> <b>Overview</b></span><div class="toolbar"><div class="search">⌕ &nbsp; Search your universe...</div><div class="topbtn">♧</div><div class="avatar">A</div></div></div>
<div class="heading"><div><div class="eyebrow">● DETERMINISTIC SCENE RENDERER</div><h1>Good morning, creator <span style="color:var(--accent)">✳</span></h1><p class="muted">Here is what is happening across your creative universe.</p></div><button class="outline">↗ &nbsp; Share workspace</button></div>
<section class="hero"><div class="hero-copy"><span class="pill">✦ &nbsp; INTRODUCING VISUAL WORLDS</span><h2 id="main-title">Your ideas, in motion.</h2><p id="main-sub">A living workspace for intelligence, design, and simulation.</p><span class="cta">✦ &nbsp; Launch a simulation &nbsp; ↗</span></div><div class="hero-world" aria-hidden="true"><div class="ring a"></div><div class="ring b"></div><div class="ring c"></div><div class="orb"></div><div class="star one">✦</div><div class="star two">✧</div><div class="star three">✧</div></div></section>
<section class="metrics"><div class="tile"><div class="tile-top"><span>Active world states</span><b class="tile-icon">◉</b></div><div class="stat-value" id="metric-active">2,835</div><div class="stat-note"><em id="metric-delta">+25.6%</em> &nbsp; from last run</div></div>
<div class="tile"><div class="tile-top"><span>Render throughput</span><b class="tile-icon">◧</b></div><div class="stat-value"><span id="metric-fps">134</span><span style="font-size:12px;color:#8d98ab"> FPS*</span></div><div class="stat-note">Illustrative scene field*</div></div>
<div class="tile"><div class="tile-top"><span>Target response</span><b class="tile-icon">⌁</b></div><div class="stat-value"><span id="metric-latency">12</span><span style="font-size:12px;color:#8d98ab"> ms*</span></div><div class="stat-note">Illustrative scene field*</div></div>
<div class="tile"><div class="tile-top"><span>Completed projects</span><b class="tile-icon">✓</b></div><div class="stat-value" id="metric-completed">89%</div><div class="stat-note">Illustrative scene field*</div></div></section>
<section class="lower"><div class="panel"><div class="panelhead"><h3>World activity</h3><small>Last 12 intervals &nbsp; ▾</small></div><div class="bars">__BARS__</div><div class="axis"><span>00:00</span><span>04:00</span><span>08:00</span><span>12:00</span><span>16:00</span><span>20:00</span></div></div>
<div class="panel"><div class="panelhead"><h3>Recent experiments</h3><small>View all &nbsp; ↗</small></div><div class="projectrow"><div class="projecticon">✦</div><div><div class="projectname" id="project-name">Quantum Surface</div><div class="projectsub">UI simulation · v0.1</div></div><span class="status">Active</span></div><div class="projectrow"><div class="projecticon" style="background:#1b3b42;color:#70dbed">◉</div><div><div class="projectname">Spatial memory mesh</div><div class="projectsub">Scene reconstruction · v0.3</div></div><span class="status">Ready</span></div></div></section>
<div class="foot">BRAIN2 VISUAL EXPERIMENT · CP001 · All dashboard statistics are synthetic</div></main></div>
<script>window.patchSpec=function(s){if(!s || s.schema!=="brain2.visual.scene.v1")throw Error('Invalid schema');const t=s.theme;for(const k of ['accent','accent2','glow','hero','surface','ink'])document.documentElement.style.setProperty('--'+k,t[k]);const put=(id,v)=>document.getElementById(id).textContent=String(v);put('main-title',s.title);put('main-sub',s.subtitle);put('metric-active',s.active);put('metric-delta',s.delta);put('metric-fps',s.fps);put('metric-latency',s.latency);put('metric-completed',s.completed);put('project-name',s.project);const b=document.querySelectorAll('.bar');if(b.length!==s.bars.length)throw Error('Bar shape mismatch');s.bars.forEach((v,i)=>{b[i].style.height=String(v)+'%'});return true;};window.patchSpec(__SCENE__);</script></body></html>'''

def build_html(spec: dict[str,Any]) -> str:
    if spec.get('schema') != 'brain2.visual.scene.v1' or len(spec.get('bars',[])) != 12:
        raise ValueError('Bad Brain2 visual scene')
    bars=''.join(f'<div class="bar" data-idx="{i}"></div>' for i in range(12))
    safe_json=json.dumps(spec,sort_keys=True,ensure_ascii=True).replace('<','\\u003c').replace('>','\\u003e').replace('&','\\u0026')
    return HTML.replace('__STYLE__', STYLE).replace('__BARS__',bars).replace('__SCENE__',safe_json)

if __name__ == '__main__':
    import argparse
    parser=argparse.ArgumentParser(); parser.add_argument('--seed',type=int,default=0);parser.add_argument('--output',default='preview.html')
    a=parser.parse_args()
    from pathlib import Path
    Path(a.output).write_text(build_html(make_spec(a.seed)),encoding='utf-8')
    print('wrote',a.output)
