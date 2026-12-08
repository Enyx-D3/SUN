"""SUN-only adapter: invokes the original CP009 Printer without editing it."""
import base64, json, sys
from pathlib import Path
from printer_server import Printer

def main():
    job=json.load(sys.stdin)
    p=Printer(Path(job['workspace']))
    try:
        ref=p.ingest('reference.png',job['reference'])
        obs=p.ingest('observed.png',job['observed'])
        result=p.compare(ref['name'],obs['name'],0,[])
        for item in (ref,obs):
            assert p.vault.read(item['asif']['logical_id']) == base64.b64decode(job['reference' if item is ref else 'observed'])
        for item in (result['asif_overlay'], result['asif_receipt']):
            import hashlib
            assert hashlib.sha256(p.vault.read(item['logical_id'])).hexdigest()==item['sha256']
        print(json.dumps({'reference':ref,'observed':obs,'comparison':result}))
    finally: p.close()
if __name__=='__main__': main()
