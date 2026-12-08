"""Native CP004 LiveLab evidence retrieval; source queries scoped to one approved brief."""
from pathlib import Path,PurePosixPath
import tempfile,hashlib
from asif_bridge import Lab,LOCK
from b2lab.retrieve import EvidenceSearch
from compiler import source_parts
TEXT={'.txt','.md','.csv','.json','.html','.htm','.css','.js'}

def search(root,project,brief,files,q,limit=20):
    with LOCK,tempfile.TemporaryDirectory() as tmp:
        lab=Lab(root,'sun-evidence')
        try:
            ready=lab.latest('sun:source-index:'+project)
            if not ready:
                indexed=0;skipped=0
                for name,raw,origin in source_parts(brief,files):
                    if PurePosixPath(name).suffix.lower() not in TEXT or len(raw)>1_000_000:
                        skipped+=1;continue
                    try:raw.decode('utf8')
                    except UnicodeDecodeError:skipped+=1;continue
                    f=Path(tmp)/'source';f.write_bytes(raw)
                    lab.ingest(f,project,relative=origin+'/'+name,source='SUN-approved-source',expected=hashlib.sha256(raw).hexdigest(),benchmark=False);indexed+=1
                import json
                lab.store.write('sun:source-index:'+project,json.dumps({'indexed':indexed,'skipped':skipped}).encode())
                ready={'indexed':indexed,'skipped':skipped}
            s=EvidenceSearch(lab)
            try:
                result=s.query(q,limit=limit,project=project)
                for hit in result['results']:
                    origin,name=hit['path'].split('/',1);hit['parent_sha256']=origin;hit['path']=name
                result['coverage']=ready;result['scope']='Approved brief sources; lexical phrase index, exact byte-span replay, not Silent R1 or general semantic extraction. Lines >16 KiB are omitted by donor; result excerpts are capped at 500 characters.'
                return result
            finally:s.close()
        finally:lab.close()
