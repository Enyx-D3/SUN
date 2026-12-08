"""Same-author targeted replay of CP003, not an independent release audit."""
import tempfile,pathlib,zipfile,hashlib
import sun
from asif_bridge import archive
with tempfile.TemporaryDirectory() as d:
 sun.DB=pathlib.Path(d)/'state.sqlite'
 raw=b'# Studio\nAn approved source paragraph.'
 f=sun.inspect_file('studio.md',raw); b=sun.brief({},[f]); h=sun.approve(b); k=sun.manufacture(b,h)
 assert b'An approved source paragraph.' in sun.read_member(k,'pages/p0000.html'); print('PASS source-backed manufacture')
 g=sun.GRAPHS[k]; assert g['structure']['refs_ok']; print('PASS original GraphOS snapshot')
 k2=sun.patch_page(k,0,'New title','New body'); assert sun.GRAPHS[k2]['root']!=g['root']; assert sun.VERSIONS[k2]['affected']['affected_nodes']==['endpoint']; print('PASS native GraphOS delta and impact')
 assert b'An approved source paragraph.' in sun.read_member(k,'pages/p0000.html'); assert b'New body' in sun.read_member(k2,'pages/p0000.html'); print('PASS old revision retained')
 assert sun.package_manifest(sun.export_package(k2))['pages'][0]['title']=='New title'; print('PASS portable export')
 try: sun.manufacture(b,'not-approved');raise AssertionError('wrong approval accepted')
 except ValueError: print('PASS approval enforced')
 r=archive(pathlib.Path(d)/'asif','studio.md',raw);assert r['sha256']==hashlib.sha256(raw).hexdigest();print('PASS actual CP064 ASIF ingest',r['logical_id'])
 data=pathlib.Path('example_1000.zip').read_bytes();m=sun.package_manifest(data)
 import io
 with zipfile.ZipFile(io.BytesIO(data)) as z:members={i.filename:z.read(i) for i in z.infolist() if not i.is_dir()}
 k=sun.save_package(m,members);k2=sun.patch_page(k,500,'New title','New body');old=sun.INDEXES[k];new=sun.INDEXES[k2];assert sum(old[p]!=new[p] for p in old)==1;print('PASS 1000-page package: one content object changed')
