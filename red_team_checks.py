"""Targeted same-author tests of the CP003 regressions and CP004 contracts."""
import tempfile,pathlib,io,zipfile,hashlib,json,base64
import sun
from offline import make
from asif_bridge import archive
R=pathlib.Path(__file__).parent
OUT=R/'examples';OUT.mkdir(exist_ok=True)
results=[]
def check(name,cond):
    if not cond:raise AssertionError(name)
    results.append(name);print('PASS',name)
with tempfile.TemporaryDirectory() as d:
 sun.DB=pathlib.Path(d)/'state.sqlite'
 common=sun.inspect_file('studio.md',b'# Studio\nAn approved source paragraph.')
 def build(intent,sources,profile='auto',prefs=None,content='Present supplied source'):
    b=sun.brief({'intention':intent,'content':content},sources,profile,prefs); h=sun.approve(b); k=sun.manufacture(b,h);return b,h,k
 b,h,f=build('Create a luxury modeling agency portfolio',[common]);_,_,g=build('Engineering dashboard',[common]);
 check('CP003 identical-output regression: different endpoint profiles and actual HTML',sun.MANIFESTS[f]['kind']=='editorial' and sun.MANIFESTS[g]['kind']=='dashboard' and sun.read_member(f,'pages/p0000.html')!=sun.read_member(g,'pages/p0000.html'))
 check('graph planned first and observed bytes bound',sun.GRAPHS[f]['snapshot']['parent_root']==sun.MANIFESTS[f]['plan_root'] and all(n['attrs']['content_sha256']==hashlib.sha256(sun.read_member(f,n['attrs']['path'])).hexdigest() for n in sun.GRAPHS[f]['snapshot']['nodes'] if n['kind']=='artifact'))
 k1=sun.patch_page(f,0,'Same title','Body one');k2=sun.patch_page(f,0,'Same title','Body two');check('same-title different-body graph collision fixed',sun.GRAPHS[k1]['root']!=sun.GRAPHS[k2]['root']);check('parent version unchanged',sun.read_member(f,'pages/p0000.html')!=sun.read_member(k1,'pages/p0000.html') and sun.VERSIONS[k1]['parent']==f)
 check('one page content changed; graph and endpoint metadata updated',sum(sun.INDEXES[f][p]!=sun.INDEXES[k1][p] for p in sun.INDEXES[f] if p.startswith('pages/'))==1 and json.loads(sun.read_member(k1,'endpoint.json'))['pages'][0]['owner_override'])
 csv=sun.inspect_file('metrics.csv',b'week,units\n1,45\n2,91\n');_,_,dash=build('Manufacturing dashboard',[csv]);check('real source rows and actual counts',b'<td>91</td>' in sun.read_member(dash,'pages/p0001.html') and b'<strong>2</strong>' in sun.read_member(dash,'pages/p0000.html'))
 hsrc=sun.inspect_file('site.html',b'<html><head><title>Old</title></head><body><h1>Actual page</h1><script>not-run()</script><img src="https://example.com/x" onerror="x()"><p onclick="x()">Safe copy</p></body></html>');_,_,imp=build('Replay the existing HTML',[hsrc]);p=sun.read_member(imp,'pages/p0000.html');check('HTML input classified as static projection with real text',sun.MANIFESTS[imp]['kind']=='html-import' and b'Actual page' in p and b'Safe copy' in p and b'not-run()' not in p and b'onclick' not in p and b'example.com/x' not in p)
 _,_,a=build('Fashion portfolio',[common],prefs={'type':'serif'});_,_,b2=build('Fashion portfolio',[common],prefs={'type':'sans'});check('preference influences actual heading CSS',b'Georgia,serif' in sun.read_member(a,'pages/p0000.html') and b'system-ui,sans-serif;letter-spacing' in sun.read_member(b2,'pages/p0000.html'))
 _,_,dynamic=build('Business website with booking and checkout',[common]);check('unsupported dynamic actions explicitly disclosed',any('dynamic' in x for x in sun.MANIFESTS[dynamic]['gaps']))
 try:sun.manufacture(b,'incorrect');raise AssertionError('approval bypass')
 except ValueError:check('exact approval enforced',True)
 result=archive(pathlib.Path(d)/'asif','studio.md',b'source');check('recovered ASIF archive still works',result['sha256']==hashlib.sha256(b'source').hexdigest())
 # Real 1000-page manufactured reader with GraphOS, not prebuilt import.
 buf=io.BytesIO()
 with zipfile.ZipFile(buf,'w',zipfile.ZIP_DEFLATED) as z:
    for i in range(1000):z.writestr(f'doc{i:04d}.txt',f'Actual synthetic fixture page {i}.')
 src=sun.inspect_file('thousand.zip',buf.getvalue());_,_,big=build('Read 1000 documents',[src],profile='reader');new=sun.patch_page(big,500,'Revised','Corrected page')
 check('1000 manufactured graph-backed pages, one changed page content object',len(sun.MANIFESTS[big]['pages'])==1000 and sum(sun.INDEXES[big][p]!=sun.INDEXES[new][p] for p in sun.INDEXES[big] if p.startswith('pages/'))==1 and sun.GRAPHS[big]['root']!=sun.GRAPHS[new]['root'])
 check('ZIP export and manifest',len(sun.package_manifest(sun.export_package(new))['pages'])==1000)
 for label,key in [('editorial',f),('dashboard',dash),('html-projection',imp),('reader-1000',big)]:
    (OUT/(label+'.html')).write_bytes(make(sun.MANIFESTS[key],lambda path:sun.read_member(key,path)))
    if label!='reader-1000':(OUT/(label+'.zip')).write_bytes(sun.export_package(key))
 check('single HTML payload with lazy sandboxed page mount',b'srcdoc=' in (OUT/'dashboard.html').read_bytes() and b'iframe hidden id=frame sandbox' in (OUT/'dashboard.html').read_bytes())
print(f'{len(results)}/{len(results)} targeted checks passed')
