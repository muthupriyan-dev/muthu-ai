import json, os, re, shutil, tempfile, unittest
from pathlib import Path
from unittest import mock

from action_planner import prompts
from action_planner.validator import validate_plan
from automation import service as service_module
from config import settings
from core import launcher as L
from instruction_detector.detector import InstructionDetector
from instruction_detector.history import InstructionHistory, make_key
from screen_scanner import ocr
from tests import test_phase7 as t7
from tests.helpers import MockEngine
from ui.controller import safe_text

P, act, CREATE, FakeScanner, FakeTyper = t7.P, t7.act, t7.CREATE, t7.FakeScanner, t7.FakeTyper

TAMIL_A = "ஒரு கோப்பு உருவாக்கு notes"
TAMIL_B = "வேறு கோப்பு உருவாக்கு notes"

class TestTamilFingerprint(unittest.TestCase):
    """Regression: the old fingerprint kept only a-z0-9, so every Tamil-only instruction had the SAME key."""
    def test_different_tamil_instructions_have_different_keys(self):
        self.assertNotEqual(make_key(TAMIL_A), make_key(TAMIL_B))
        self.assertNotEqual(make_key("வணக்கம்"), make_key("நன்றி"))
        self.assertNotEqual(make_key("கல்"), make_key("கால்"))                      # vowel signs (combining marks) matter
    def test_same_tamil_is_stable_despite_spacing_and_punctuation(self):
        self.assertEqual(make_key("வணக்கம்  உலகம்!"), make_key("வணக்கம் உலகம்"))
        self.assertEqual(make_key(TAMIL_A), make_key("  " + TAMIL_A + "  "))
    def test_mixed_tamil_and_english_keeps_both_parts(self):
        self.assertNotEqual(make_key("வணக்கம் a.txt"), make_key("வணக்கம் b.txt")); self.assertNotEqual(make_key("வணக்கம் a.txt"), make_key("நன்றி a.txt"))
    def test_old_behaviour_for_english_is_unchanged(self):
        self.assertEqual(make_key("Create File one.txt"), make_key("create  file one.txt")); self.assertEqual(make_key("file1"), make_key("filel"))
        self.assertNotEqual(make_key("a.txt"), make_key("b.txt")); self.assertNotEqual(make_key("file1"), make_key("file2"))
    def test_two_tamil_instructions_both_run(self):
        h, d = InstructionHistory(None), InstructionDetector(500)
        first = d.find(f"<<< {TAMIL_A} >>>").instructions[0]; h.mark_done(first)
        second = d.find(f"<<< {TAMIL_B} >>>").instructions
        self.assertEqual(h.filter_new(second), (second, []))                       # the second one is NOT swallowed as a duplicate
        self.assertEqual(h.filter_new([first])[1], [first])

class TestOcrLanguages(unittest.TestCase):
    def test_resolve(self):
        self.assertEqual(ocr.resolve_languages("eng+tam", {"eng", "tam"}), ("eng+tam", []))
        self.assertEqual(ocr.resolve_languages("eng+tam", {"eng"}), ("eng", ["tam"]))                  # missing file never breaks OCR
        self.assertEqual(ocr.resolve_languages("eng+tam", set()), ("eng+tam", []))                     # cannot tell: trust the setting
        self.assertEqual(ocr.resolve_languages("tam", {"eng"}), ("eng", ["tam"]))
        self.assertEqual(ocr.resolve_languages("eng", {"eng", "tam"}), ("eng", []))
        self.assertEqual(ocr.resolve_languages("eng,tam", {"eng", "tam"}), ("eng+tam", []))
        self.assertEqual(ocr.resolve_languages("fra", {"deu"}), ("fra", ["fra"]))                      # nothing usable: let Tesseract report it
    def test_available_languages_reads_traineddata_files(self):
        a, b = Path(tempfile.mkdtemp()), Path(tempfile.mkdtemp())
        try:
            self.assertEqual(ocr.available_languages("x", None, dirs=[a, b, "/does/not/exist"]), set())
            (b / "eng.traineddata").write_bytes(b"x"); (b / "osd.traineddata").write_bytes(b"x"); (b / "notes.txt").write_text("x")
            self.assertEqual(ocr.available_languages("x", None, dirs=[a, b]), {"eng"})
            (a / "tam.traineddata").write_bytes(b"x"); self.assertEqual(ocr.available_languages("x", None, dirs=[a, b]), {"tam"})   # first folder with files wins
        finally: shutil.rmtree(a); shutil.rmtree(b)
    def engine(self, root, lang):
        with mock.patch.dict(os.environ), mock.patch.object(ocr, "find_tesseract", return_value="/fake/tesseract"):
            return ocr.OcrEngine(root, lang=lang)
    def test_engine_falls_back_and_remembers_what_is_missing(self):
        root = Path(tempfile.mkdtemp())
        try:
            tess = root / "tools" / "tesseract" / "tessdata"; tess.mkdir(parents=True); (tess / "eng.traineddata").write_bytes(b"x")
            e = self.engine(root, "eng+tam"); self.assertEqual((e.lang, e.lang_missing, e.lang_requested), ("eng", ["tam"], "eng+tam"))
            (tess / "tam.traineddata").write_bytes(b"x")
            e = self.engine(root, "eng+tam"); self.assertEqual((e.lang, e.lang_missing), ("eng+tam", []))
        finally: shutil.rmtree(root)
    def test_engine_passes_the_resolved_language_to_tesseract(self):
        try: import pytesseract
        except ImportError: self.skipTest("pytesseract not installed")
        root = Path(tempfile.mkdtemp())
        try:
            tess = root / "tools" / "tesseract" / "tessdata"; tess.mkdir(parents=True); (tess / "eng.traineddata").write_bytes(b"x"); (tess / "tam.traineddata").write_bytes(b"x")
            e = self.engine(root, "eng+tam"); seen = {}
            def fake(img, lang=None, config=None, output_type=None): seen["lang"] = lang; return {"text": ["வணக்கம்"], "conf": [90], "block_num": [1], "par_num": [1], "line_num": [1], "left": [0], "top": [0], "width": [5], "height": [5]}
            with mock.patch.object(pytesseract, "image_to_data", fake):
                res = e.read(object())
            self.assertEqual(seen["lang"], "eng+tam"); self.assertEqual(res.text, "வணக்கம்")           # Tamil text passes through untouched
        finally: shutil.rmtree(root)
    def test_every_real_scanner_gets_the_configured_language(self):
        seen = []
        with mock.patch.object(service_module, "ScreenScanner", lambda *a, **k: seen.append(k) or object()):
            service_module.build_pipeline({**settings.DEFAULTS, "ocr_lang": "eng+tam"}, tempfile.mkdtemp(), {"ram_available_gb": 4, "cpu_cores": 2})
        self.assertEqual(seen[0]["lang"], "eng+tam")
        from ui.controller import LazyScanner
        import screen_scanner.scanner as sc
        with mock.patch.object(sc, "ScreenScanner", lambda *a, **k: seen.append(k) or mock.Mock(scan=lambda image=None: "ok")):
            self.assertEqual(LazyScanner("root", 0, "eng+tam").scan(), "ok")
        self.assertEqual(seen[1]["lang"], "eng+tam")

class TestOcrLangSettingAndReadiness(unittest.TestCase):
    def test_setting(self):
        self.assertEqual(settings.DEFAULTS["ocr_lang"], "eng+tam")
        for ok in ("eng", "tam", "eng+tam", "eng+tam+hin"): self.assertEqual(settings.check_user_settings({"ocr_lang": ok})[0], [], ok)
        for bad in ("ENG", "eng tam", "eng+", "", "+eng", "eng++tam", 5): self.assertTrue(settings.check_user_settings({"ocr_lang": bad})[0], bad)
    def ready(self, **kw):
        tmp = Path(tempfile.mkdtemp())
        try:
            kw.setdefault("probe", lambda m: True); kw.setdefault("ram_gb", 8.0); kw.setdefault("backends", {"server": "x", "python": False})
            kw.setdefault("tesseract", "/usr/bin/tesseract"); kw.setdefault("filesystem", "exfat"); kw.setdefault("display", "x11")
            return {c.name: c for c in L.readiness(tmp, kw.pop("cfg", {}), **kw)}
        finally: shutil.rmtree(tmp)
    def test_menu3_reports_missing_tamil_but_does_not_block(self):
        c = self.ready(ocr_langs={"eng"})["ocr languages"]
        self.assertFalse(c.ok); self.assertEqual(c.level, "optional"); self.assertIn("tam", c.detail); self.assertIn("tam.traineddata", c.fix); self.assertIn("ocr_lang", c.fix)
        for mode in ("ui", "service", "silent"): self.assertNotIn("ocr languages", L.NEEDS[mode])
        self.assertTrue(self.ready(ocr_langs={"eng", "tam"})["ocr languages"].ok)
        self.assertTrue(self.ready(ocr_langs={"eng"}, cfg={"ocr_lang": "eng"})["ocr languages"].ok)         # user turned Tamil off: no complaint
    def test_no_tesseract_means_no_language_check(self):
        self.assertNotIn("ocr languages", self.ready(tesseract=""))

class TestPlannerPrompt(unittest.TestCase):
    def test_prompt_explains_tamil_tanglish_and_safe_default_folder(self):
        s = prompts.SYSTEM
        for needle in ("Tanglish", "Tamil script", "oru file create pannu", "workspace/ unless the request names another folder", "வணக்கம்"): self.assertIn(needle, s)
    def test_every_example_in_the_prompt_is_a_valid_plan(self):
        examples = re.findall(r"^Request: (.+)\n(\{.+\})$", prompts.SYSTEM, re.M)
        self.assertGreaterEqual(len(examples), 7)
        for request, plan in examples:
            parsed = validate_plan(json.loads(plan), 8); self.assertTrue(parsed.actions, request)
    def test_tamil_text_in_the_request_survives_message_building(self):
        msgs = prompts.planner_messages("<<< ஒரு file create பண்ணு >>>"); self.assertIn("ஒரு file create பண்ணு", msgs[1]["content"])

class TestTamilEndToEnd(t7.Base7):
    def test_tamil_file_name_and_content_round_trip(self):
        name = "workspace/தமிழ்.txt"
        p = self.make(MockEngine(P(act("create_file", path=name, content="வணக்கம் உலகம்"), act("read_file", path=name))), FakeScanner(f"<<< {TAMIL_A} >>>"))
        r = p.run_once()
        self.assertEqual(r.status, "ok", r.render()); self.assertEqual((self.ws / "தமிழ்.txt").read_text(encoding="utf-8"), "வணக்கம் உலகம்")
        self.assertIn("வணக்கம் உலகம்", r.items[0].execution.results[1].output)
    def test_tamil_text_is_typed_unchanged(self):
        t = FakeTyper(); p = self.make(MockEngine(P(act("type_text", text="வணக்கம்\nNandri"))), FakeScanner("<<< type vanakkam >>>"), t)
        self.assertEqual(p.run_once().status, "ok"); self.assertEqual(t.typed, ["வணக்கம்\nNandri"])
    def test_two_different_tamil_instructions_on_screen_run_one_after_another(self):
        sc = FakeScanner(f"<<< {TAMIL_A} >>> <<< {TAMIL_B} >>>")
        p = self.make(MockEngine(P(CREATE("one.txt")), P(CREATE("two.txt"))), sc)
        r = p.run_once(); self.assertEqual((r.status, len(r.items)), ("ok", 2)); self.assertTrue((self.ws / "one.txt").exists() and (self.ws / "two.txt").exists())
        self.assertEqual(p.run_once().status, "nothing")
    def test_detector_and_ui_keep_tamil_intact(self):
        found = InstructionDetector(500).find("code // <<<  வணக்கம்   என்று  எழுது >>> more").instructions
        self.assertEqual([i.text for i in found], ["வணக்கம் என்று எழுது"])
        self.assertEqual(safe_text("கோப்பு உருவாக்கு\n\x1b[31mred"), "கோப்பு உருவாக்கு \u23ce [31mred")
    def test_tanglish_is_just_latin_text_for_the_detector(self):
        found = InstructionDetector(500).find("<<< oru file create pannu notes.txt la Vanakkam nu eludhu >>>").instructions
        self.assertEqual(found[0].text, "oru file create pannu notes.txt la Vanakkam nu eludhu")

if __name__ == "__main__":
    unittest.main()
