import base64,io,tempfile,unittest
from pathlib import Path
from PIL import Image
from printer_server import Printer
from asif_bridge import EvidenceVault
class SharedStoreTest(unittest.TestCase):
 def test_distinct_controller_reopens_same_ASIF(self):
  with tempfile.TemporaryDirectory() as td:
   t=Path(td);asif=t/'shared_lab'
   a=Printer(t/'ui-one',asif_root=asif)
   b=Printer(t/'ui-two',asif_root=asif)
   try:
    im=Image.new('RGB',(25,25),'white');out=io.BytesIO();im.save(out,'PNG')
    receipt=a.ingest('shared.png',base64.b64encode(out.getvalue()).decode())
    self.assertEqual(a.vault_mode,'SHARED_LIVELAB_ASIF')
    self.assertEqual(b.vault.read(receipt['asif']['logical_id']),out.getvalue())
    self.assertTrue(any(x['project']=='B2_UI_PRINTER_EVIDENCE' for x in b.vault.lab.catalog()['projects']))
   finally:b.close();a.close()
if __name__=='__main__':unittest.main()
