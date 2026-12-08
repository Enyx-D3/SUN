"""Independent unit tests for the generic SEREN-7 factory. No Android SDK needed."""
import io
import math
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch


from engine import (
    AndroidRunner, BurstAcquirer, EvidenceLevel, Factory, FactoryError,
    InstantSuperExpert, Joint, JointRegistry, KnowledgeStore, PublicWebFetcher,
    ShadowRunner, UIPrinterAdapter, default_joint_library, extract_html,
    residual, sha256_bytes, zip_inventory,
)




class JointTests(unittest.TestCase):
    def test_numeric_residual(self):
        self.assertEqual(residual(10, 8), 2)
    def test_structural_residual(self):
        self.assertEqual(residual({"a": [1, 2]}, {"a": [1, 2]}), 0)
    def test_missing_keys_residual(self):
        self.assertGreater(residual({"a": 1}, {"b": 1}), 0)
    def test_duplicate_rejected(self):
        r = JointRegistry()
        j = Joint("J-A01", "a", lambda i, d: 1)
        r.add(j)
        with self.assertRaises(FactoryError):
            r.add(j)
    def test_invalid_joint_id(self):
        with self.assertRaises(FactoryError):
            JointRegistry().add(Joint("A01", "bad", lambda i, d: 1))
    def test_missing_dependency(self):
        r = JointRegistry()
        r.add(Joint("J-A01", "a", lambda i, d: 1, dependencies=("J-B01",)))
        with self.assertRaisesRegex(FactoryError, "missing dependency"):
            r.schedule()
    def test_cycle(self):
        r = JointRegistry()
        r.add(Joint("J-A01", "a", lambda i, d: 1, dependencies=("J-B01",)))
        r.add(Joint("J-B01", "b", lambda i, d: 1, dependencies=("J-A01",)))
        with self.assertRaisesRegex(FactoryError, "cycle"):
            r.schedule()
    def test_topology(self):
        r = JointRegistry()
        r.add(Joint("J-B01", "b", lambda i, d: i["dependencies"]["J-A01"] + 1,
                    dependencies=("J-A01",), expected_output=3))
        r.add(Joint("J-A01", "a", lambda i, d: i["n"] + 1,
                    input_contract=("n",), expected_output=2))
        factory = Factory(r)
        self.assertEqual(factory.execute({"n": 1})["J-B01"], 3)
        self.assertEqual([v.outcome for v in factory.receipts], ["PASS", "PASS"])
    def test_mock_dependency(self):
        r = JointRegistry()
        r.add(Joint("J-A01", "a", lambda i, d: 4))
        r.add(Joint("J-B01", "b", lambda i, d: i["dependencies"]["J-A01"] * 2,
                    dependencies=("J-A01",)))
        factory = Factory(r)
        self.assertEqual(factory.execute({}, mocks={"J-A01": 3})["J-B01"], 6)
        self.assertEqual(factory.receipts[0].evidence_level, EvidenceLevel.SIMULATED)
    def test_contract_error(self):
        with self.assertRaisesRegex(FactoryError, "missing input contract"):
            ShadowRunner().run(Joint("J-X", "x", lambda i,d: 2,
                                     input_contract=("required",)), {}, expected=2)
    def test_shadow_is_independent(self):
        j = Joint("J-A01", "square", lambda i, d: i["x"] ** 2)
        rec = ShadowRunner().run(j, {"x": 3}, expected=9)
        self.assertEqual(rec.residual, 0)
        self.assertEqual(rec.shadow_id, "SJ-A01")
    def test_shadow_failure_class(self):
        j = Joint("J-A01", "break", lambda i, d: 1 / 0)
        rec = ShadowRunner().run(j, {}, expected=0)
        self.assertEqual(rec.failure_class, "ZeroDivisionError")
        self.assertTrue(math.isinf(rec.residual))
    def test_dial_bounds(self):
        j = Joint("J-A01", "gain", lambda i, d: i["x"] * d["gain"],
                  dials={"gain": 1}, dial_bounds={"gain": (0, 2)})
        with self.assertRaisesRegex(FactoryError, "out of bounds"):
            ShadowRunner().run(j, {"x": 2}, expected=2,
                               dials_override={"gain": 3})
    def test_calibrate_proposal_no_mutation(self):
        r = JointRegistry()
        j = Joint("J-A01", "gain", lambda i, d: i["x"] * d["gain"],
                  dials={"gain": 1}, dial_bounds={"gain": (0, 4)})
        r.add(j)
        f = Factory(r)
        best = f.calibrate("J-A01", {"x": 2}, expected=6,
                           dial="gain", candidates=[1, 2, 3])
        self.assertEqual(best.proposed_dials["gain"], 3)
        self.assertEqual(j.dials["gain"], 1)
        self.assertFalse(j.calibration_history[-1]["authorized"])
    def test_calibration_authorization(self):
        r = JointRegistry()
        j = Joint("J-A01", "gain", lambda i,d: d["gain"],
                  dials={"gain": 1}, dial_bounds={"gain": (0, 3)})
        r.add(j)
        f = Factory(r)
        f.authorize_calibration("J-A01", "gain", 2)
        self.assertEqual(j.dials["gain"], 2)
        with self.assertRaises(FactoryError):
            f.authorize_calibration("J-A01", "gain", 10)
    def test_receipt_evidence_type(self):
        j = Joint("J-A01", "count", lambda i, d: 2)
        rec = ShadowRunner().run(j, {}, expected=2)
        self.assertEqual(rec.to_dict()["evidence_level"], "SIMULATED")




class KnowledgeTests(unittest.TestCase):
    def test_memory_source_coordinates(self):
        s = KnowledgeStore()
        s.ingest("chat/export/1", "chat", "alpha beta gamma", joint_id="J-A01")
        hit = s.search("beta")[0]
        self.assertEqual(hit["start"], 0)
        self.assertEqual(hit["end"], len("alpha beta gamma"))
        self.assertEqual(hit["joint_id"], "J-A01")
        s.close()
    def test_memory_deterministic_id(self):
        s = KnowledgeStore()
        a = s.ingest("a", "local", "code")
        b = s.ingest("a", "local", "code")
        self.assertEqual(a,b)
        s.close()
    def test_memory_persists(self):
        with tempfile.TemporaryDirectory() as temp:
            p = str(Path(temp)/"memory.db")
            s = KnowledgeStore(p)
            s.ingest("a", "local", "hello regression")
            s.close()
            s = KnowledgeStore(p)
            self.assertEqual(len(s.search("regression")), 1)
            s.close()
    def test_web_fetch_defaults_closed(self):
        with self.assertRaisesRegex(FactoryError, "authorized"):
            PublicWebFetcher()({"uri": "https://example.com/doc"})
    def test_burst_wave_size(self):
        waves = list(BurstAcquirer(wave_size=800).waves(range(1601)))
        self.assertEqual([len(w) for w in waves], [800,800,1])
    def test_burst_limits(self):
        with self.assertRaises(FactoryError):
            BurstAcquirer(workers=800)
    def test_burst_dedup(self):
        s = KnowledgeStore()
        records = [{"uri": "local:1", "text": "alpha duplicate"},
                   {"uri": "local:2", "text": "alpha duplicate"},
                   {"uri": "local:3", "text": "beta unique"}]
        stats = BurstAcquirer(workers=2).process(
            records, lambda item: item["text"], s, "local")
        self.assertEqual(stats, {"records":3,"unique":2,"duplicates":1,"errors":0})
        s.close()
    def test_html_extraction(self):
        self.assertEqual(extract_html("<p>Hi</p><script>evil()</script><b>World</b>"),
                         "Hi\nWorld")
    def test_zip_read_only_and_unsafe_mark(self):
        with tempfile.TemporaryDirectory() as t:
            p = Path(t)/"test.zip"
            with zipfile.ZipFile(p, "w") as z:
                z.writestr("../escape.txt", "data")
                z.writestr("normal.txt", "data")
            files = zip_inventory(str(p))
            self.assertTrue(files[0]["unsafe_path"])
            self.assertFalse(files[1]["unsafe_path"])
    def test_sha(self):
        self.assertEqual(len(sha256_bytes(b"test")), 64)
    def test_investigation_pass_count(self):
        s = KnowledgeStore()
        s.ingest("chat", "chat", "flutter gradle failure apk build")
        result = InstantSuperExpert(s).investigate(
            "flutter gradle failure", failures=["build"])
        self.assertEqual(len(result["passes"]), 8)
        self.assertEqual(result["solution_status"], "INVESTIGATING")
        s.close()




class UITests(unittest.TestCase):
    def test_ui_escape(self):
        html = UIPrinterAdapter.print_html("<script>", ["<b>alpha</b>"])
        self.assertNotIn("<script>", html)
        self.assertIn("&lt;script&gt;", html)
    def test_ui_brightness(self):
        html = UIPrinterAdapter.print_html("Test", ["card"], "#67E8F9")
        self.assertIn("--accent:#67E8F9", html)
        self.assertIn("background:#f8fdff", html)
    def test_ui_reject_invalid_color(self):
        with self.assertRaises(FactoryError):
            UIPrinterAdapter.print_html("Test", [], "red")
    def test_default_library_namespaced(self):
        reg = default_joint_library()
        self.assertEqual(reg.schedule(["J-UI-001"]), ["J-SRC-001", "J-UI-001"])




class AndroidTests(unittest.TestCase):
    def test_build_dry_run(self):
        runner = AndroidRunner()
        result = runner.build("demo")
        self.assertEqual(len(result),6)
        self.assertTrue(all(x["status"] == "UNEXECUTED" for x in result))
    def test_device_qa_dry_run(self):
        runner = AndroidRunner()
        result = runner.device_qa("test.apk","com.brain2.testing")
        self.assertEqual(len(result),6)
        self.assertIn("monkey", result[2]["argv"])
    def test_device_qa_invalid_package(self):
        with self.assertRaises(FactoryError):
            AndroidRunner().device_qa("test.apk", "bad ; rm -rf")
    def test_runner_executes_no_shell(self):
        result = AndroidRunner(execute=True, timeout=2).invoke(
            ["python3", "-c", "print('proof')"])
        self.assertEqual(result["status"], "EXECUTED")
        self.assertEqual(result["return_code"], 0)
        self.assertIn("proof", result["stdout"])
    def test_runner_records_missing_binary(self):
        result = AndroidRunner(execute=True).invoke(["no_such_binary_seren_7"])
        self.assertEqual(result["status"], "ERROR")




if __name__ == "__main__":
    unittest.main(verbosity=2)