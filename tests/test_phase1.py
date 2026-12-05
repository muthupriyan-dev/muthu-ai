import json, tempfile, unittest
from pathlib import Path
from ai_engine import model_selector as ms
from core import system_check as sc
from config import settings
import app

class TestPhase1(unittest.TestCase):
    def _models(self, *names):
        d = Path(tempfile.mkdtemp())
        for n in names: (d / n).write_bytes(b"x")
        return d

    def test_picks_largest_that_fits(self):
        d = self._models(*[m["file"] for m in ms.CATALOG])
        m, _ = ms.select_model(16, d); self.assertEqual(m["id"], "qwen2.5-coder-7b-q4")
        m, _ = ms.select_model(4.0, d); self.assertEqual(m["id"], "qwen2.5-coder-3b-q4")
        m, _ = ms.select_model(2.5, d); self.assertEqual(m["id"], "qwen2.5-coder-1.5b-q4")

    def test_too_little_ram(self):
        d = self._models(*[m["file"] for m in ms.CATALOG])
        m, why = ms.select_model(1.0, d); self.assertIsNone(m); self.assertIn("RAM", why)

    def test_no_models_installed(self):
        m, why = ms.select_model(16, self._models()); self.assertIsNone(m); self.assertIn("MODEL_SETUP", why)

    def test_override_missing_file(self):
        m, why = ms.select_model(16, self._models(), override="qwen2.5-coder-3b-q4")
        self.assertIsNone(m); self.assertIn("missing", why)

    def test_unknown_override(self):
        m, why = ms.select_model(16, self._models(), override="nope"); self.assertIsNone(m)

    def test_report_shape(self):
        r = sc.build_report(settings.APP_ROOT)
        for k in ("os", "ram_total_gb", "ram_available_gb", "cpu_cores", "storage", "warnings"):
            self.assertIn(k, r)
        self.assertGreater(r["cpu_cores"], 0)

    def test_settings_bad_file(self):
        p = Path(tempfile.mkdtemp()) / "s.json"; p.write_text("{bad")
        with self.assertRaises(ValueError): settings.load(p)

    def test_settings_override(self):
        p = Path(tempfile.mkdtemp()) / "s.json"; p.write_text(json.dumps({"hotkey": "ctrl+shift+k"}))
        self.assertEqual(settings.load(p)["hotkey"], "ctrl+shift+k")

    def test_cli_runs(self):
        self.assertEqual(app.main(["--check"]), 0)

if __name__ == "__main__":
    unittest.main()
