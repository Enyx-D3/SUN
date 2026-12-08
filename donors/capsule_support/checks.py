import tempfile, pathlib, subprocess, json, hashlib, io, zipfile, base64, sys
from capsule_export import convert,sha,fnv,MAGIC,INDEX
P=pathlib.Path(__file__).parent
BASE=pathlib.Path(sys.argv[1] if len(sys.argv)>1 else '/mnt/data/SUN_CP005')
def check(label,condition):
    assert condition,label
    print('PASS',label,flush=True)
def run(p,h,member=None):
    return subprocess.run(['node',str(P/'replay.cjs'),str(p),h]+([member] if member else []),capture_output=True,text=True)
with tempfile.TemporaryDirectory() as d:
 d=pathlib.Path(d)
 for name in ['dashboard','editorial','html-projection']:
    orig=(BASE/'examples'/f'{name}.zip').read_bytes();out,h=convert(orig);p=d/'input.asif';p.write_bytes(out);r=run(p,h)
    with zipfile.ZipFile(io.BytesIO(orig)) as z: n=len([i for i in z.infolist() if not i.is_dir()]);page=json.loads(z.read('manifest.json'))['pages'][0]['path']
    check(name+' complete original member SHA256 replay',r.returncode==0 and json.loads(r.stdout)['membersReplayed']==n)
    r=run(p,h,page);check(name+' selected page SHA256 replay',r.returncode==0 and json.loads(r.stdout)['membersReplayed']==1)
 check('wrong trusted index rejected',run(p,'0'*64).returncode!=0)
 db=json.loads(out[len(MAGIC):]);ext=db['nodes']['/content/'+page]['extents'][0];b=bytearray(base64.b64decode(ext['data']));b[-1]^=1;ext['data']=base64.b64encode(b).decode();ext['fnv32']=fnv(b);p.write_text(MAGIC+json.dumps(db));check('changed local bytes rejected even with refreshed FNV',run(p,h,page).returncode!=0)
 # Exercise real CP005 manufacture and revision export, not an imported package.
 sys.path.insert(0,str(BASE));import sun
 sun.DB=d/'state.sqlite';src=sun.inspect_file('note.md',b'# Source\nExact approved data.');brief=sun.brief({'intention':'Read notes'},[src]);key=sun.manufacture(brief,sun.approve(brief));parent=sun.export_package(key);rev=sun.patch_page(key,0,'Changed','New approved local page content');child=sun.export_package(rev)
 for label,raw in [('parent',parent),('child',child)]:
    suitcase,digest=convert(raw);p=d/f'{label}.asif';p.write_bytes(suitcase);check(label+' complete replay',run(p,digest).returncode==0)
 check('parent content unchanged after revision export',sun.export_package(key)==parent and child!=parent)
 # The envelope cap is smaller than the CP005 ZIP limit. Expose, do not bypass it.
 print('Scope: bounded UTF-8 static packages, six MiB raw budget; no physical mobile/browser integration.',flush=True)
