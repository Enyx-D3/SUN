import hashlib, io, pathlib, tempfile, zipfile, unittest
from unittest.mock import patch
import sun
from evidence_packets import extract

class EvidencePackets(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        sun.DB=pathlib.Path(self.tmp.name)/'state.sqlite'
    def build(self,*sources):
        b=sun.brief({'intention':'Read source notes'},[sun.inspect_file(n,raw) for n,raw in sources]);return sun.manufacture(b,sun.approve(b))
    def test_exact_unicode_long_line(self):
        raw=('Evidence café '+('é'*600)+' not confirmed; 35 mg on 2026-12-05.\n').encode()
        p=self.build(('note.txt',raw));x=extract(p,{'dose':'evidence'})['fields']['dose']['packets'][0];s=x['span'];self.assertEqual(s['text'].encode(),raw[:-1]);self.assertEqual(s['sha256'],hashlib.sha256(raw[:-1]).hexdigest());self.assertEqual(len(x['display_excerpt']),500);self.assertIsNone(x['semantic_confidence']);self.assertIn('not confirmed',s['text'])
    def test_missing_field_and_partial(self):
        p=self.build(('short.txt',b'One fact.'),('long.txt',b'x'*17000),('unsupported.htm',b'<p>needle</p>'));r=extract(p,{'unknown':'needle'});self.assertEqual(r['fields']['unknown']['status'],'no_lexical_candidate');self.assertTrue(r['fields']['unknown']['partial_source_coverage']);self.assertEqual({c['status'] for c in r['coverage']},{'eligible','partial','not_indexed'})
    def test_scope_and_revision(self):
        a=self.build(('a.txt',b'Orchid evidence.'));b=self.build(('a.txt',b'Cactus evidence.'));self.assertFalse(extract(b,{'field':'orchid'})['fields']['field']['packets']);r=sun.patch_page(a,0,'New title','Changed content');self.assertEqual(extract(r,{'f':'orchid'})['fields']['f']['packets'][0]['span']['text'],'Orchid evidence.')
    def test_zip_parent(self):
        f=io.BytesIO()
        with zipfile.ZipFile(f,'w') as z:z.writestr('sub/note.txt',b'Needle here')
        p=self.build(('docs.zip',f.getvalue()));s=extract(p,{'f':'needle'})['fields']['f']['packets'][0]['source'];self.assertEqual(s['path'],'sub/note.txt');self.assertEqual(s['parent_sha256'],hashlib.sha256(f.getvalue()).hexdigest())
    def test_bad_span_rejected(self):
        p=self.build(('a.txt',b'Needle evidence.'));r=sun.source_search(p,'needle');r['results'][0]['byte_start']=1
        with patch.object(sun,'source_search',return_value=r),self.assertRaises(ValueError):extract(p,{'f':'needle'})
    def test_bad_source_hash_rejected(self):
        p=self.build(('a.txt',b'Needle evidence.'));k=sun.MANIFESTS[p]['approval'];src=sun.BRIEFS[k]['sources'][0]['sha256'];sun.FILES[src]=b'altered'
        with self.assertRaises(ValueError):extract(p,{'f':'needle'})
    def test_unapproved_and_invalid(self):
        p=self.build(('a.txt',b'Needle evidence.'))
        with self.assertRaises(ValueError):extract('unknown',{'f':'needle'})
        for fields,limit in [({},10),({'f':''},10),({'f':'needle'},21),({'f':'needle'},True)]:
            with self.assertRaises(ValueError):extract(p,fields,limit)
    def test_repeated_result_identity(self):
        p=self.build(('a.txt',b'Needle evidence.'));self.assertEqual(extract(p,{'f':'needle'}),extract(p,{'f':'needle'}))
if __name__=='__main__':unittest.main(verbosity=2)
