"""UI Printer adapter to the unchanged canonical CP064 .ASIF byte-store implementation.

Only the bridge is new; vendor contains recovered CP004 sources (no stand-in codec).
"""
from pathlib import Path
import sys, threading
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE/'vendor'))
from b2lab.runtime import Lab

class EvidenceVault:
    def __init__(self,root):
        self.lab=Lab(Path(root),'ui-printer')
        self.lock=threading.RLock()
    def save(self,source_path,relative):
        with self.lock:
            stored=self.lab.ingest(Path(source_path),'B2_UI_PRINTER_EVIDENCE',relative,
                                   source='ui_printer_local',benchmark=True)
            assertion=self.lab.verify(stored['logical_id'])
            if not assertion['exact']:raise RuntimeError('.ASIF source round-trip failed')
            return {'logical_id':stored['logical_id'],'sha256':stored['sha256'],
                    'bytes':stored['bytes_stored'],'exact_replay':True,
                    'benchmark':stored['benchmark']['test'],
                    'virtual':stored['virtual']}
    def read(self,logical_id):
        with self.lock:
            manifest=self.lab.obj.get_manifest(logical_id)['manifest'];
            return self.lab.obj.read_range(logical_id,0,manifest['size'])
    def close(self):
        with self.lock:self.lab.close()
