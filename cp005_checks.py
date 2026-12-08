import tempfile,pathlib,json,hashlib,zipfile,io
import sun
from offline import make

def check(label,value):
    assert value,label;print('PASS',label)
with tempfile.TemporaryDirectory() as tmp:
    sun.DB=pathlib.Path(tmp)/'state.sqlite'
    def build(intent, sources,prefs=None):
        b=sun.brief({'intention':intent},sources,preferences=prefs);return sun.manufacture(b,sun.approve(b))
    a=sun.inspect_file('notes.md',b'# March report\n\nExclusive orchid evidence.\n- item one\n```\n<script>bad()</script>\n```');z=sun.inspect_file('metrics.csv',b'week,units\n1,45\n2,91\n');b=sun.inspect_file('notes.md',b'Confidential cactus evidence.')
    k=build('Read source notes',[a]);other=build('Read other source',[b]);d=build('Dashboard',[z],{'density':'dense'});ds=build('Dashboard',[z],{'density':'sparse'})
    check('Native planner produced actual bind/render/assemble receipts', [x['task'] for x in json.loads(sun.read_member(d,'workforce.json'))['steps']][0]=='bind' and json.loads(sun.read_member(d,'workforce.json'))['steps'][-1]['task']=='assemble')
    check('Source Markdown has structured heading and escaped literal code',b'<h2>March report</h2>' in sun.read_member(k,'pages/p0000.html') and b'&lt;script&gt;bad()' in sun.read_member(k,'pages/p0000.html'))
    check('Fifth calibration axis affects actual table layout',b'padding:8px;vertical-align' in sun.read_member(d,'pages/p0000.html') and b'padding:16px;vertical-align' in sun.read_member(ds,'pages/p0000.html'))
    r=sun.source_search(k,'orchid');hit=r['results'][0];raw=sun.FILES[a['sha256']];check('Native exact evidence coordinates match original bytes',r['returned']==1 and hit['verified_against_asif'] and raw[hit['byte_start']:hit['byte_start']+hit['byte_length']].decode()==hit['text'])
    check('Search never crosses approved source scope',sun.source_search(other,'orchid')['returned']==0 and sun.source_search(k,'cactus')['returned']==0)
    check('Same source path in different approvals remains distinct',sun.source_search(other,'cactus')['returned']==1 and sun.source_search(k,'orchid')['returned']==1)
    buf=io.BytesIO()
    with zipfile.ZipFile(buf,'w') as zz:zz.writestr('inside/brief.txt','Archive evidence tulip.');zz.writestr('inside/second.txt','Other content')
    src=sun.inspect_file('docs.zip',buf.getvalue());v=build('Read archive',[src]);r=sun.source_search(v,'tulip');check('ZIP member retrieval preserves parent SHA and member path',r['results'][0]['path']=='inside/brief.txt' and r['results'][0]['parent_sha256']==src['sha256'])
    rev=sun.patch_page(k,0,'Changed title','Owner update');check('Original approved source remains searchable after page replacement',sun.source_search(rev,'orchid')['returned']==1)
    check('Duplicate source attachment does not generate duplicate pages',len(sun.MANIFESTS[build('Read sources',[a,a])]['pages'])==1)
    check('Portable player starts without mounted content and has full content search',b'iframe hidden id=frame' in make(sun.MANIFESTS[d],lambda p:sun.read_member(d,p)) and b"p.title+' '+p.text" in make(sun.MANIFESTS[d],lambda p:sun.read_member(d,p)))
print('10/10 new focused checks passed')
