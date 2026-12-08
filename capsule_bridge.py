"""Offline export of locally manufactured, originally approved SUN packages.
Uses support workforce's unchanged native Capsule conversion and replay.
No HTML execution, server route, automatic publishing or revision promotion.
"""
import argparse, hashlib, json, subprocess, sys, tempfile, shutil, zipfile, io
from pathlib import Path
import sun
from donors.capsule_support.capsule_export import convert
ROOT=Path(__file__).resolve().parent

def sha(b):return hashlib.sha256(b).hexdigest()

def approved_zip(key):
    if key not in sun.GRAPHS or key not in sun.INDEXES or key not in sun.VERSIONS:
        raise ValueError('Locally manufactured package required')
    m=sun.MANIFESTS[key]; ver=sun.VERSIONS[key]; approval=m.get('approval')
    if ver.get('parent') is not None or ver.get('change')!='Manufactured approved typed static experience':
        raise ValueError('Original approved manufacture only; revision approval boundary open')
    if not approval or approval not in sun.APPROVALS or approval not in sun.BRIEFS:
        raise ValueError('Local approval missing')
    b=sun.BRIEFS[approval]
    if sun.digest(b)!=approval:raise ValueError('Brief approval hash mismatch')
    ep=json.loads(sun.read_member(key,'endpoint.json'))
    if sun.APPROVALS[approval]!={'plan_sha256':sun.digest(ep)}:raise ValueError('Endpoint approval mismatch')
    index=sun.INDEXES[key]
    if sun.digest({'manifest':m,'index':index,'parent':None})!=key:raise ValueError('Package identity mismatch')
    for path,h in index.items():
        if sha(sun.read_member(key,path))!=h:raise ValueError('Stored member hash mismatch')
    raw=sun.export_package(key)
    # Check exported snapshot again, not just the preceding reads.
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        if set(z.namelist())!=set(index)|{'manifest.json'} or json.loads(z.read('manifest.json'))!=m:raise ValueError('Export snapshot mismatch')
        for path,h in index.items():
            if sha(z.read(path))!=h:raise ValueError('Export snapshot member mismatch')
    return raw

def replay(path, trusted_index, member=None):
    args=['node',str(ROOT/'donors/capsule_support/replay.cjs'),str(path),trusted_index]
    if member is not None:args.append(member)
    r=subprocess.run(args,capture_output=True,text=True,timeout=90)
    if r.returncode:raise ValueError('Native Capsule replay failed: '+r.stderr[-500:])
    return json.loads(r.stdout)

def export(key, output):
    output=Path(output).resolve()
    if output.exists():raise FileExistsError('Output directory must not exist')
    raw=approved_zip(key); suitcase,pin=convert(raw)
    output.parent.mkdir(parents=True,exist_ok=True)
    # Never overwrite an existing export. Remove incomplete staging on failure.
    staging=Path(tempfile.mkdtemp(prefix='.capsule-',dir=output.parent))
    try:
        (staging/'source.zip').write_bytes(raw)
        (staging/'package.asif').write_bytes(suitcase)
        receipt=replay(staging/'package.asif',pin)
        if receipt.get('integrity')!='PASS' or receipt.get('sourceZip')!=sha(raw):raise ValueError('Native source binding mismatch')
        result={'schema':'sun.capsule.export/1','package_key':key,'source_zip_sha256':sha(raw),'suitcase_sha256':sha(suitcase),'trusted_index_sha256':pin,'native_replay':receipt,'scope':'original approved local manufacture only'}
        (staging/'receipt.json').write_text(json.dumps(result,indent=2))
        output.mkdir(exist_ok=False)
        try:
            for p in staging.iterdir():p.rename(output/p.name)
        except Exception:
            shutil.rmtree(output);raise
        return result
    finally:shutil.rmtree(staging,ignore_errors=True)

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('package');p.add_argument('output',type=Path);p.add_argument('--state',type=Path,default=sun.DB);a=p.parse_args()
    sun.DB=a.state.resolve()
    if not sun.DB.is_file():p.error('Existing SUN state required')
    print(json.dumps(export(a.package,a.output),indent=2))
if __name__=='__main__':main()
