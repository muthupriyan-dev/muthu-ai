import os, shutil, stat, tempfile, threading, time, unittest
from pathlib import Path
from unittest import mock
from ai_engine.base import AIError, StopRequested
from ai_engine.json_utils import extract_json
from ai_engine.llama_server import LlamaServerEngine
from ai_engine import factory, model_selector as ms
from config import settings

FAKE = Path(__file__).parent / "fake_llama_server.py"
MSG = [{"role": "user", "content": "hi"}]
SCHEMA = {"type": "object", "properties": {"answer": {"type": "string"}}, "required": ["answer"]}

def make_engine(mode="ok", **kw):
    tmp = Path(tempfile.mkdtemp()); model = tmp / "m.gguf"; model.write_bytes(b"x")
    os.environ["FAKE_MODE"] = mode
    return LlamaServerEngine(FAKE, model, tmp / "log.txt", load_timeout=kw.pop("load_timeout", 15), **kw)

class TestServerEngine(unittest.TestCase):
    def setUp(self): self.engines = []
    def tearDown(self):
        for e in self.engines: e.unload()
        os.environ.pop("FAKE_MODE", None)
    def eng(self, mode="ok", **kw):
        e = make_engine(mode, **kw); self.engines.append(e); return e

    def test_generate_json(self):
        e = self.eng(); e.load()
        r = e.generate(MSG, schema=SCHEMA)
        self.assertEqual(extract_json(r.text), {"answer": "hi"}); self.assertEqual(r.tokens, 3)

    def test_binds_localhost_only(self):
        e = self.eng(); e.load()
        self.assertIn("--host 127.0.0.1", Path(e.log_path).read_text())

    def test_waits_for_slow_load(self):
        e = self.eng("load_delay"); e.load(); self.assertTrue(e.loaded)

    def test_schema_rejected_falls_back(self):
        e = self.eng("reject_schema"); e.load()
        self.assertEqual(extract_json(e.generate(MSG, schema=SCHEMA).text), {"answer": "hi"})

    def test_cancel_mid_stream(self):
        e = self.eng("slow"); e.load(); c = threading.Event()
        threading.Timer(0.5, c.set).start(); t0 = time.time()
        with self.assertRaises(StopRequested): e.generate(MSG, cancel=c)
        self.assertLess(time.time() - t0, 3)     # full stream would take 10 s

    def test_cancel_before_first_token(self):
        e = self.eng("delay_first"); e.load(); c = threading.Event()
        threading.Timer(0.3, c.set).start(); t0 = time.time()
        with self.assertRaises(StopRequested): e.generate(MSG, cancel=c)
        self.assertLess(time.time() - t0, 2)     # server would stay silent 3 s

    def test_engine_usable_after_cancel(self):
        e = self.eng("ok"); e.load(); c = threading.Event(); c.set()
        with self.assertRaises(StopRequested): e.generate(MSG, cancel=c)
        self.assertEqual(extract_json(e.generate(MSG).text), {"answer": "hi"})

    def test_startup_crash_reports_log(self):
        e = self.eng("die")
        with self.assertRaises(AIError) as cm: e.load()
        self.assertIn("failed to load model", str(cm.exception))

    def test_load_timeout(self):
        e = self.eng("load_delay", load_timeout=0.3)
        with self.assertRaises(AIError) as cm: e.load()
        self.assertIn("did not finish loading", str(cm.exception))

    def test_unload_stops_process(self):
        e = self.eng(); e.load(); p = e.proc; e.unload()
        self.assertIsNotNone(p.poll()); self.assertFalse(e.loaded)

    def test_generate_before_load(self):
        with self.assertRaises(AIError): self.eng().generate(MSG)

    def test_missing_files(self):
        tmp = Path(tempfile.mkdtemp())
        with self.assertRaises(AIError) as cm: LlamaServerEngine(tmp / "nope", tmp / "m.gguf", tmp / "l").load()
        self.assertIn("llama-server not found", str(cm.exception))
        with self.assertRaises(AIError) as cm: LlamaServerEngine(FAKE, tmp / "m.gguf", tmp / "l").load()
        self.assertIn("Model file not found", str(cm.exception))

    @unittest.skipIf(os.name == "nt", "POSIX permission test")
    def test_non_executable_binary_is_fixed_or_explained(self):
        tmp = Path(tempfile.mkdtemp()); b = tmp / "llama-server"; shutil.copy(FAKE, b); b.chmod(0o644)
        (tmp / "m.gguf").write_bytes(b"x"); os.environ["FAKE_MODE"] = "ok"
        e = LlamaServerEngine(b, tmp / "m.gguf", tmp / "l.txt", load_timeout=15); self.engines.append(e)
        e.load(); self.assertTrue(e.loaded)
        with mock.patch("os.access", return_value=False), mock.patch("os.chmod"):
            with self.assertRaises(AIError) as cm: LlamaServerEngine(b, tmp / "m.gguf", tmp / "l2").load()
        self.assertIn("exec", str(cm.exception))

class TestFactory(unittest.TestCase):
    def _root(self, with_model=True, with_server=True):
        root = Path(tempfile.mkdtemp()); (root / "models").mkdir(); (root / "logs").mkdir()
        if with_model: (root / "models" / ms.CATALOG[1]["file"]).write_bytes(b"x")
        if with_server:
            d = root / "tools" / "llama.cpp"; d.mkdir(parents=True)
            shutil.copy(FAKE, d / ("llama-server.exe" if os.name == "nt" else "llama-server"))
        return root
    def cfg(self): return settings.load(Path(tempfile.mkdtemp()) / "none.json")

    def test_picks_server_backend(self):
        e, m, b = factory.create_engine(self._root(), self.cfg(), 8, 4)
        self.assertEqual((b, m["id"]), ("llama-server", "qwen2.5-coder-3b-q4")); self.assertIsInstance(e, LlamaServerEngine)

    def test_no_backend_message(self):
        with mock.patch.object(factory, "python_backend_available", return_value=False), \
             mock.patch.object(factory.shutil, "which", return_value=None):
            with self.assertRaises(AIError) as cm: factory.create_engine(self._root(with_server=False), self.cfg(), 8, 4)
        self.assertIn("No AI backend", str(cm.exception))

    def test_no_model_and_low_ram(self):
        with self.assertRaises(AIError) as cm: factory.create_engine(self._root(with_model=False), self.cfg(), 8, 4)
        self.assertIn("MODEL_SETUP", str(cm.exception))
        with self.assertRaises(AIError) as cm: factory.create_engine(self._root(), self.cfg(), 1.0, 4)
        self.assertIn("RAM", str(cm.exception))

    def test_end_to_end_through_factory(self):
        os.environ["FAKE_MODE"] = "ok"
        e, _, _ = factory.create_engine(self._root(), self.cfg(), 8, 4)
        try:
            e.load(); self.assertEqual(extract_json(e.generate(MSG).text), {"answer": "hi"})
        finally:
            e.unload(); os.environ.pop("FAKE_MODE", None)

class TestJsonUtils(unittest.TestCase):
    def test_variants(self):
        self.assertEqual(extract_json('{"a": 1}'), {"a": 1})
        self.assertEqual(extract_json('```json\n{"a": 1}\n```'), {"a": 1})
        self.assertEqual(extract_json('Sure! Here: {"a": {"b": "}"}} hope it helps'), {"a": {"b": "}"}})
        self.assertEqual(extract_json('oops {bad} then {"ok": true}'), {"ok": True})
    def test_invalid(self):
        for bad in ("no json here", "{unclosed", ""):
            with self.assertRaises(AIError): extract_json(bad)

if __name__ == "__main__":
    unittest.main(verbosity=2)
