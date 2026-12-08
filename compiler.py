"""Bounded SUN endpoint compiler. Local adapters, not the native A001/A108/Perfect Glove compiler."""
from __future__ import annotations
import base64,csv,html,io,json,re,zipfile,hashlib
from pathlib import PurePosixPath
from html.parser import HTMLParser
from collections import Counter
PROFILES=('auto','editorial','dashboard','reader','html-import','business')
PROVIDERS={'editorial':'editorial-layout/1','dashboard':'table-layout/1','reader':'literal-reader/1','html-import':'safe-html-projection/1','business':'business-layout/1'}
E=html.escape
MAX_SOURCE=1024*1024
MAX_IMAGES=12

def sha(b):return hashlib.sha256(b).hexdigest()
def choose_profile(b):
    explicit=b.get('profile','auto')
    if explicit not in PROFILES:raise ValueError('Unknown output profile')
    if explicit!='auto':return explicit
    intention=b['fields']['intention']['value'].lower()
    if re.search(r'\b(dashboard|analytics|metrics|spreadsheet|data table)\b',intention):return 'dashboard'
    if re.search(r'\b(fashion|modeling|modelling|editorial|portfolio|photography|magazine|luxury)\b',intention):return 'editorial'
    if re.search(r'\b(business|agency|landing page|company|service website)\b',intention):return 'business'
    if any(x['name'].lower().endswith(('.html','.htm')) or any(y['name'].lower().endswith(('.html','.htm')) for y in x.get('entries',[])) for x in b['sources']):return 'html-import'
    return 'reader' if b['sources'] else 'business'

def source_parts(b,files):
    for s in b['sources']:
        raw=files[s['sha256']]; name=s['name']
        if name.lower().endswith('.zip'):
            with zipfile.ZipFile(io.BytesIO(raw)) as z:
                for i in z.infolist():
                    if not i.is_dir():yield i.filename,z.read(i),s['sha256']
        else:yield name,raw,s['sha256']

def image_type(raw):
    if raw.startswith(b'\x89PNG\r\n\x1a\n'):return 'image/png'
    if raw.startswith(b'\xff\xd8\xff'):return 'image/jpeg'
    if raw[:4]==b'RIFF' and raw[8:12]==b'WEBP':return 'image/webp'
    return None

class SafeProjection(HTMLParser):
    """Structural text projection, never a faithful executable HTML import."""
    allowed={'h1','h2','h3','h4','p','ul','ol','li','strong','em','b','i','blockquote','pre','code','table','thead','tbody','tr','th','td','section','article','div','br','hr','dl','dt','dd','details','summary'}
    suppressed={'script','style','iframe','object','embed','svg','math','template','noscript','head'}
    def __init__(self):super().__init__(convert_charrefs=True);self.out=[];self.hidden=[];self.stack=[]
    def handle_starttag(self,tag,attrs):
        if tag in self.suppressed:self.hidden.append(tag);return
        if self.hidden:return
        if tag in self.allowed:
            self.out.append('<'+tag+'>')
            if tag not in {'br','hr'}:self.stack.append(tag)
    def handle_endtag(self,tag):
        if self.hidden:
            if tag==self.hidden[-1]:self.hidden.pop()
            return
        if tag in self.stack:
            while self.stack:
                x=self.stack.pop();self.out.append('</'+x+'>')
                if x==tag:break
    def handle_data(self,data):
        if not self.hidden:self.out.append(E(data))
    def result(self):return ''.join(self.out)+''.join('</'+x+'>' for x in reversed(self.stack))

def compile_endpoint(b,files):
    profile=choose_profile(b); fields={k:v['value'] for k,v in b['fields'].items()}; docs=[]; images=[]; tables=[]; projections=[]; gaps=[]; inventory=[]
    seen_ids=set()
    for name,raw,origin in source_parts(b,files):
        ext=PurePosixPath(name).suffix.lower(); ref={'name':name,'sha256':sha(raw),'parent_sha256':origin,'bytes':len(raw),'id':sha((origin+'\0'+name).encode())}
        if ref['id'] in seen_ids:continue
        seen_ids.add(ref['id']);inventory.append(ref)
        if ext in {'.png','.jpg','.jpeg','.webp'} and image_type(raw) and len(raw)<=MAX_SOURCE and len(images)<MAX_IMAGES:
            images.append({**ref,'data':'data:'+image_type(raw)+';base64,'+base64.b64encode(raw).decode()});continue
        if ext not in {'.txt','.md','.csv','.json','.html','.htm'} or len(raw)>MAX_SOURCE:
            gaps.append('No supported bounded extraction for '+name);continue
        try:t=raw.decode('utf-8-sig')
        except UnicodeDecodeError:gaps.append('Non-UTF-8 source: '+name);continue
        if ext in {'.html','.htm'}:
            parser=SafeProjection();parser.feed(t);projections.append({**ref,'body':parser.result()});continue
        docs.append({**ref,'text':t})
        if ext=='.csv':
            try:
                rows=list(csv.reader(io.StringIO(t)))
                if rows and len(rows)<=5001 and len(rows[0])<=50 and len(rows[0]) and all(len(r)==len(rows[0]) for r in rows):tables.append({**ref,'columns':rows[0],'rows':rows[1:]})
                else:gaps.append('CSV shape or size unsupported: '+name)
            except csv.Error:gaps.append('Invalid CSV: '+name)
    title=fields['intention'].strip().splitlines()[0][:160];title=re.sub(r'^(?:create|build|make|design)\s+(?:a\s+|an\s+)?','',title,flags=re.I).strip() or 'Untitled experience'
    pref=b.get('preferences',{}); style={'type':'serif' if profile=='editorial' else 'sans','space':'spacious' if profile=='editorial' else 'compact','color':'warm' if profile=='editorial' else 'cool','composition':'left','density':'sparse' if profile=='editorial' else 'dense'}
    for k,v in pref.items():
        if k in style and v in {'type':{'serif','sans'},'space':{'spacious','compact'},'color':{'warm','cool'},'composition':{'left','center'},'density':{'sparse','dense'}}[k]:style[k]=v
    pages=[]
    def add(role,title,items):
        pages.append({'role':role,'title':title[:200],'path':'pages/p%04d.html'%len(pages),'items':items,'provider':PROVIDERS[profile]})
    if profile=='editorial':
        add('cover',title,[images[0]['id']] if images else []);
        for j in range(0,max(1,len(images)),2):add('portfolio','Portfolio'+(' / '+str(j//2+1) if len(images)>2 else ''),[x['id'] for x in images[j:j+2]])
        for d in docs:add('editorial',d['name'],[d['id']])
        if not docs:add('editorial','Editorial / supplied material',[])
        if not images:gaps.append('Portfolio imagery not supplied; no fictional models or photography created.')
    elif profile=='dashboard':
        add('overview',title,[x['id'] for x in tables]);
        for t in tables:add('table',t['name'],[t['id']])
        if not tables:gaps.append('No supported CSV table supplied; no fabricated data or KPIs.')
        for d in docs:
            if d['id'] not in {t['id'] for t in tables}:add('document',d['name'],[d['id']])
    elif profile=='html-import':
        for p in projections:add('projection',p['name'],[p['id']])
        if not projections:add('empty',title,[]);gaps.append('No readable HTML source supplied.')
        gaps.append('HTML import is a safe static structural projection; original CSS, scripts, external links and active forms are not replayed.')
    elif profile=='reader':
        for d in docs:add('document',d['name'],[d['id']])
        for p in projections:add('projection',p['name'],[p['id']])
        for j in range(0,len(images),2):add('portfolio','Images / '+str(j//2+1),[x['id'] for x in images[j:j+2]])
        if not pages:add('empty',title,[]);gaps.append('No supported readable source content.')
    else:
        add('cover',title,[images[0]['id']] if images else [])
        for d in docs:add('content',d['name'],[d['id']])
        if not docs:add('content','Information',[])
        for j in range(0,len(images),2):add('portfolio','Gallery / '+str(j//2+1),[x['id'] for x in images[j:j+2]])
        if not docs:gaps.append('Approved factual website copy not supplied; content remains a concept.')
    if re.search(r'\b(booking|payments?|checkout|login|authentication|database|live data|e-commerce|ecommerce|interactive|contact form)\b',' '.join(fields.values()),re.I):gaps.append('Requested dynamic functionality requires an unconnected manufacturing provider; no fake working control is rendered.')
    if not docs and profile=='editorial':gaps.append('No verified editorial copy supplied.')
    return {'schema':'sun.endpoint/1','profile':profile,'title':title,'style':style,'fields':fields,'pages':pages,'inventory':inventory,'gaps':gaps,'docs':docs,'images':images,'tables':tables,'projections':projections,'provider_scope':'local typed profile matcher; not native Perfect Glove or VisualTarget'}

def css(plan):
    s=plan['style']; warm=s['color']=='warm'; bg='#faf8f4' if warm else '#f5f8fa'; ink='#24201e' if warm else '#172b3a'; accent='#8b5c43' if warm else '#176b79'; density='8px' if s.get('density')=='dense' else '16px'; head='Georgia,serif' if s['type']=='serif' else 'system-ui,sans-serif'; pad='clamp(24px,7vw,100px)' if s['space']=='spacious' else 'clamp(16px,4vw,48px)'
    return f'''*{{box-sizing:border-box}}body{{margin:0;background:{bg};color:{ink};font:16px/1.55 system-ui,sans-serif;overflow-wrap:anywhere}}main{{padding:{pad};max-width:1440px;margin:auto}}header{{border-bottom:1px solid #a7a7a7;padding-bottom:16px;display:flex;justify-content:space-between;gap:10px;align-items:center}}.brand{{letter-spacing:.19em;font-size:11px;text-transform:uppercase}}h1{{font:clamp(36px,7vw,100px)/1.04 {head};letter-spacing:-.045em;margin:40px 0 18px;text-align:{s['composition']}}}h2{{font:clamp(24px,4vw,44px)/1.1 {head}}}.eyebrow{{color:{accent};font-size:12px;text-transform:uppercase;letter-spacing:.15em}}.lead{{font-size:clamp(17px,2.4vw,25px);max-width:65ch}}.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,230px),1fr));gap:{'12px' if s.get('density')=='dense' else '30px'}}}figure{{margin:0}}img{{width:100%;height:auto;display:block;max-height:600px;object-fit:contain;background:#e8e6e0}}figcaption,small{{font-size:12px;color:#575b61}}article{{max-width:80ch;white-space:pre-wrap}}.tablewrap{{overflow:auto}}table{{border-collapse:collapse;width:100%;font-size:14px}}th,td{{text-align:left;border-bottom:1px solid #c4cbd0;padding:{density};vertical-align:top}}th{{background:#e3eaeb}}.stat{{border-top:1px solid #9caeb5;padding:15px 0}}.stat strong{{font-size:clamp(30px,5vw,56px);display:block;line-height:1.15}}footer{{border-top:1px solid #acacac;margin-top:48px;padding-top:14px;font-size:12px}}.note{{border-left:3px solid {accent};padding:12px 16px;background:#ffffff80}}.hero{{min-height:28vh;display:flex;flex-direction:column;justify-content:center}}@media(max-width:500px){{header{{align-items:flex-start}}h1{{margin-top:24px}}th,td{{padding:8px}}}}'''

def document_body(d):
    if not d['name'].lower().endswith('.md'):return '<article>'+E(d['text'])+'</article>'
    out=[]; paragraph=[]; code=[]; fenced=False
    def flush():
        if paragraph:out.append('<p>'+E(' '.join(paragraph))+'</p>');paragraph.clear()
    for line in d['text'].splitlines():
        if line.startswith('```'):
            flush()
            if fenced:out.append('<pre><code>'+E('\n'.join(code))+'</code></pre>');code.clear()
            fenced=not fenced;continue
        if fenced:code.append(line);continue
        h=re.match(r'^(#{1,5})\s+(.+)$',line)
        if h:
            flush();level=min(6,len(h[1])+1);out.append(f'<h{level}>'+E(h[2])+f'</h{level}>')
        elif not line.strip():flush()
        elif re.match(r'^[-*]\s+',line):flush();out.append('<p>• '+E(line[2:])+'</p>')
        else:paragraph.append(line)
    flush()
    if code:out.append('<pre><code>'+E('\n'.join(code))+'</code></pre>')
    return '<article>'+''.join(out)+'</article>'

def render_page(plan,page,override=None):
    p=page; role=p['role']; body=[]; by=lambda xs:[x for x in xs if x['id'] in p['items']]
    if override is not None:body.append('<article>'+E(override)+'</article>')
    elif role=='cover':
        body.append('<div class="hero"><p class="lead">'+E('Explore the supplied collection.' if plan['inventory'] else 'Concept edition — source content pending.')+'</p></div>')
        if by(plan['images']):
            x=by(plan['images'])[0];body.append('<figure><img src="'+x['data']+'" alt="'+E(x['name'],quote=True)+'"><figcaption>'+E(x['name'])+'</figcaption></figure>')
    elif role=='portfolio':
        body.append('<div class="grid">'+''.join('<figure><img src="'+x['data']+'" alt="'+E(x['name'],quote=True)+'"><figcaption>'+E(x['name'])+'</figcaption></figure>' for x in by(plan['images']))+'</div>')
        if not by(plan['images']):body.append('<p class="note">No source imagery supplied.</p>')
    elif role in {'document','editorial','content'}:
        for d in by(plan['docs']):body.append('<h2>'+E(d['name'])+'</h2>'+document_body(d))
        if not by(plan['docs']):body.append('<p class="note">Approved content not supplied.</p>')
    elif role=='overview':
        ts=by(plan['tables']);body.append('<div class="grid"><div class="stat"><small>Supplied datasets</small><strong>'+str(len(ts))+'</strong></div><div class="stat"><small>Data rows</small><strong>'+str(sum(len(t['rows']) for t in ts))+'</strong></div></div>')
        for t in ts:body.append('<h2>'+E(t['name'])+'</h2><p>'+str(len(t['rows']))+' rows · '+str(len(t['columns']))+' fields</p>')
    elif role=='table':
        for t in by(plan['tables']):body.append('<div class="tablewrap"><table><thead><tr>'+''.join('<th scope="col">'+E(x)+'</th>' for x in t['columns'])+'</tr></thead><tbody>'+''.join('<tr>'+''.join('<td>'+E(x)+'</td>' for x in row)+'</tr>' for row in t['rows'])+'</tbody></table></div>')
    elif role=='projection':
        body.extend(x['body'] for x in by(plan['projections']));body.append('<p class="note">Static structural projection of imported HTML.</p>')
    else:body.append('<p class="note">No supported content available.</p>')
    if role in {'cover','overview','empty'} and plan['gaps']:body.append('<aside class="note"><strong>Open requirements</strong><ul>'+''.join('<li>'+E(g)+'</li>' for g in plan['gaps'])+'</ul></aside>')
    return ('<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'; img-src data:; base-uri \'none\'; form-action \'none\'"><title>'+E(p['title'])+'</title><style>'+css(plan)+'</style></head><body><main><header><span class="brand">'+E(plan['profile'])+' / experience</span><small>'+E(role)+'</small></header><h1>'+E(p['title'])+'</h1>'+''.join(body)+'<footer>Source-backed bounded static experience · SUN</footer></main></body></html>').encode()

def public_plan(p):
    return {k:v for k,v in p.items() if k not in {'docs','images','tables','projections'}}

def simulate(p):
    # Actual contract check, not the recovered synthetic arithmetic simulator.
    available={x['id'] for k in ('docs','images','tables','projections') for x in p[k]}
    if not p['pages'] or len(p['pages'])>1000:raise ValueError('Page plan exceeds supported range')
    for x in p['pages']:
        if x['provider']!=PROVIDERS[p['profile']] or not set(x['items'])<=available:raise ValueError('Unbound local joint')
    return {'bound_pages':len(p['pages']),'open_requirements':p['gaps'],'scope':'local typed input binding; not native executable simulator'}
