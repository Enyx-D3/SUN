"""Bounded adapter to the actual recovered CP064 source object store."""
from pathlib import Path
import tempfile,sys,hashlib,threading
P=Path(__file__).parent/'donors'/'printer'/'vendor'
sys.path.insert(0,str(P))
from b2lab.runtime import Lab
LOCK=threading.RLock()
def archive(root,name,data):
    with LOCK,tempfile.TemporaryDirectory() as d:
        file=Path(d)/'source.bin';file.write_bytes(data)
        lab=Lab(root,'sun-source')
        try:
            r=lab.ingest(file,'SUN',relative=name,source='sun-intake',expected=hashlib.sha256(data).hexdigest(),benchmark=False)
            return {'logical_id':r['logical_id'],'sha256':r['sha256'],'bytes':r['bytes_stored']}
        finally:lab.close()
