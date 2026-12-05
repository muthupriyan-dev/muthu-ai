import unittest
from unittest import mock
from PIL import Image, ImageDraw, ImageFont
from config import settings
from screen_scanner.scanner import ScreenScanner
from screen_scanner import ocr as ocr_mod
from screen_scanner.preprocess import preprocess

FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"
INSTR = "<<< Write a C program to add two numbers >>>"

def render(lines, size=(1280, 720), fg=(0, 0, 0), bg=(255, 255, 255), pt=28):
    img = Image.new("RGB", size, bg)
    d = ImageDraw.Draw(img)
    f = ImageFont.truetype(FONT, pt)
    y = 40
    for ln in lines:
        d.text((40, y), ln, fill=fg, font=f); y += pt * 2
    return img

class TestPhase2(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sc = ScreenScanner(settings.APP_ROOT)

    def test_reads_instruction_light_theme(self):
        r = self.sc.scan(render(["Some notes here", INSTR, "more text"]))
        for w in ("Write", "program", "numbers"):
            self.assertIn(w, r.text)
        print("\n[light]", repr(r.text))

    def test_reads_instruction_dark_theme(self):
        r = self.sc.scan(render([INSTR], fg=(220, 220, 220), bg=(30, 30, 30)))
        self.assertIn("program", r.text); print("[dark]", repr(r.text))

    def test_small_font_gets_upscaled(self):
        r = self.sc.scan(render([INSTR], pt=16))
        self.assertIn("program", r.text); print("[small]", repr(r.text))

    def test_delimiters_survive_ocr(self):
        r = self.sc.scan(render([INSTR]))
        self.assertIn("<<<", r.text); self.assertIn(">>>", r.text)

    def test_blank_screen_returns_empty(self):
        r = self.sc.scan(render([]))
        self.assertEqual(r.text.strip(), "")

    def test_preprocess_inverts_dark(self):
        g = preprocess(render(["x"], bg=(0, 0, 0), fg=(255, 255, 255)))
        self.assertGreater(g.mean(), 127)

    def test_missing_tesseract_gives_clear_error(self):
        with mock.patch.object(ocr_mod, "find_tesseract", return_value=None):
            with self.assertRaises(ocr_mod.OcrError) as cm:
                ocr_mod.OcrEngine(settings.APP_ROOT)
        self.assertIn("Tesseract not found", str(cm.exception))

if __name__ == "__main__":
    unittest.main(verbosity=2)
