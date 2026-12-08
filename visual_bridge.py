"""Explicit local operator image comparison bound to an immutable SUN page.
Does not certify that supplied screenshots came from the page; never mutates it.
Separate process avoids collision between SUN and UI Printer's asif_bridge modules.
"""
import argparse, base64, hashlib, json, subprocess, sys, tempfile
from pathlib import Path
import sun
ROOT=Path(__file__).resolve().parent

def sha(data):return hashlib.sha256(data).hexdigest()

def compare_page(key, n, expected_page_sha, reference, observed):
    if key not in sun.GRAPHS or key not in sun.INDEXES:raise ValueError('Locally manufactured page required')
    m=sun.MANIFESTS[key]
    if type(n) is not int or not 0<=n<len(m['pages']):raise ValueError('Invalid page index')
    path=m['pages'][n]['path']; page_sha=sha(sun.read_member(key,path))
    if page_sha!=expected_page_sha:raise ValueError('Page hash mismatch; refresh the selected revision')
    if not all(isinstance(x,bytes) and 0<len(x)<=9*1024*1024 for x in (reference,observed)):raise ValueError('Bounded PNG bytes required')
    identity={'package':key,'page_path':path,'page_sha256':page_sha,'reference_sha256':sha(reference),'observed_sha256':sha(observed)}
    root=sun.DB.parent/(sun.DB.name+'.visual')/key/page_sha
    root.mkdir(parents=True,exist_ok=True)
    # Isolate each comparison's vault and journal; no concurrent writer on shared CP064 root.
    workspace=Path(tempfile.mkdtemp(prefix='comparison-',dir=root))
    job={'workspace':str(workspace),'reference':base64.b64encode(reference).decode(),'observed':base64.b64encode(observed).decode()}
    run=subprocess.run([sys.executable,str(ROOT/'donors/ui_printer_cp009/sun_worker.py')],input=json.dumps(job),text=True,capture_output=True,timeout=120,cwd=ROOT/'donors/ui_printer_cp009')
    if run.returncode:raise ValueError('Native UI Printer comparison failed; no receipt promoted')
    native=json.loads(run.stdout)
    if native['reference']['sha256']!=identity['reference_sha256'] or native['observed']['sha256']!=identity['observed_sha256']:raise ValueError('Donor image receipt mismatch')
    receipt={'schema':'sun.visual_evidence/1',**identity,'approval':m.get('approval'),'workspace':workspace.name,'native':native,'source':'OPERATOR_SUPPLIED_PNG_NOT_VERIFIED_CAPTURE','functional_verdict':'NOT_EVALUATED','human_verdict':'NOT_REVIEWED'}
    rid=sun.digest(receipt)
    (workspace/'sun_receipt.json').write_text(json.dumps(receipt,indent=2))
    sun.Store('visual_receipts')[rid]=receipt
    return {'id':rid,**receipt}

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('package');parser.add_argument('page',type=int);parser.add_argument('page_sha256');parser.add_argument('reference',type=Path);parser.add_argument('observed',type=Path)
    parser.add_argument('--state',type=Path,default=sun.DB)
    args=parser.parse_args();sun.DB=args.state.resolve()
    for f in (args.reference,args.observed):
        if f.stat().st_size>9*1024*1024:parser.error('PNG exceeds bound')
    print(json.dumps(compare_page(args.package,args.page,args.page_sha256,args.reference.read_bytes(),args.observed.read_bytes()),indent=2))
if __name__=='__main__':main()
