import unittest
from PIL import Image, ImageDraw, ImageFont
from config import settings
from instruction_detector.detector import InstructionDetector, split_batch
from instruction_detector.history import InstructionHistory, make_key
from screen_scanner.scanner import ScreenScanner

D = InstructionDetector(max_chars=500)
def texts(t): return [i.text for i in D.find(t).instructions]
def kinds(t): return [i.kind for i in D.find(t).issues]

class TestDetector(unittest.TestCase):
    def test_basic(self):
        self.assertEqual(texts("hi\n<<< Write a C program to add two numbers >>>\nbye"),
                         ["Write a C program to add two numbers"])
    def test_extracts_only_inside(self):
        t = texts("before <<< Find the file named muthu.txt >>> after")
        self.assertEqual(t, ["Find the file named muthu.txt"])
        self.assertNotIn("before", t[0])
    def test_multiline_wrapped(self):
        self.assertEqual(texts("<<< Create a file named muthu.txt\non Desktop and write\nHello World >>>"),
                         ["Create a file named muthu.txt on Desktop and write Hello World"])
    def test_spaced_and_guillemets(self):
        self.assertEqual(texts("«< Add 2 and 3 >»"), ["Add 2 and 3"])
        self.assertEqual(texts("<<< Add 2 and 3 > > >"), ["Add 2 and 3"])
    def test_multiple_in_order(self):
        self.assertEqual(texts("<<< first task >>> x <<< second task >>> y <<< third >>>"),
                         ["first task", "second task", "third"])
    def test_unclosed(self):
        r = D.find("<<< Write a program")
        self.assertEqual(r.instructions, []); self.assertEqual(r.issues[0].kind, "unclosed")
    def test_unclosed_then_valid(self):
        r = D.find("<<< broken one\n<<< good one >>>")
        self.assertEqual([i.text for i in r.instructions], ["good one"])
        self.assertIn("unclosed", [i.kind for i in r.issues])
    def test_stray_close_python_repl(self):
        r = D.find(">>> print(1)"); self.assertEqual(r.instructions, [])
    def test_empty(self):
        self.assertEqual(kinds("<<<   >>>"), ["empty"])
    def test_too_long(self):
        self.assertEqual(kinds("<<< " + "a " * 400 + ">>>"), ["too_long"])
    def test_cpp_shifts_not_triggered(self):
        self.assertEqual(texts('cout << "hi" << x; cin >> y >> z;'), [])
    def test_same_on_screen_twice(self):
        r = D.find("<<< do it >>> <<< Do  it >>>")
        self.assertEqual(len(r.instructions), 1); self.assertIn("duplicate_on_screen", [i.kind for i in r.issues])
    def test_control_chars_stripped(self):
        self.assertEqual(texts("<<< a\x00b\x07c >>>"), ["a b c"])
    def test_split_batch(self):
        ins = D.find("<<< a1 >>> <<< b2 >>> <<< c3 >>>").instructions
        run, deferred = split_batch(ins, 2)
        self.assertEqual([i.text for i in run], ["a1", "b2"]); self.assertEqual([i.text for i in deferred], ["c3"])

class TestHistory(unittest.TestCase):
    def test_duplicate_blocked(self):
        h = InstructionHistory(); i = D.find("<<< Write a C program >>>").instructions[0]
        self.assertFalse(h.is_duplicate(i)); h.mark_done(i)
        self.assertTrue(h.is_duplicate(D.find("<<< write a c  program >>>").instructions[0]))
    def test_ocr_noise_same_key(self):
        self.assertEqual(make_key("Write a C program to add numbers"), make_key("Write a C prograrn to add nurnbers"))
        self.assertEqual(make_key("Create file1.txt"), make_key("Create fileI.txt"))
    def test_different_targets_not_duplicates(self):
        self.assertNotEqual(make_key("Create a.txt"), make_key("Create b.txt"))
        self.assertNotEqual(make_key("Create file1.txt"), make_key("Create file2.txt"))
    def test_window_expiry(self):
        now = [0.0]; h = InstructionHistory(window_seconds=10, clock=lambda: now[0])
        i = D.find("<<< do something >>>").instructions[0]; h.mark_done(i)
        self.assertTrue(h.is_duplicate(i)); now[0] = 11; self.assertFalse(h.is_duplicate(i))
    def test_clear_allows_rerun(self):
        h = InstructionHistory(); i = D.find("<<< do something >>>").instructions[0]
        h.mark_done(i); h.clear(); self.assertFalse(h.is_duplicate(i))
    def test_generated_output_does_not_retrigger(self):
        h = InstructionHistory(); out = 'cat <<< hello world >>> x'
        h.mark_text_seen(D, out)
        self.assertTrue(h.is_duplicate(D.find(out).instructions[0]))
        self.assertEqual(D.find('cat <<< "hello world" >>> x').instructions, [])     # a real bash here-string is not an instruction
    def test_filter_new(self):
        h = InstructionHistory(); a, b = D.find("<<< task one >>> <<< task two >>>").instructions
        h.mark_done(a); new, skipped = h.filter_new([a, b])
        self.assertEqual([i.text for i in new], ["task two"]); self.assertEqual([i.text for i in skipped], ["task one"])

FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"
def render(lines, pt=26):
    img = Image.new("RGB", (1400, 800), "white"); d = ImageDraw.Draw(img); f = ImageFont.truetype(FONT, pt); y = 30
    for ln in lines: d.text((40, y), ln, fill="black", font=f); y += pt * 2
    return img

class TestOcrToDetector(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.sc = ScreenScanner(settings.APP_ROOT)
    def test_end_to_end_two_instructions_and_rescan(self):
        img = render(["notes...", "<<< Write a C program to add two numbers >>>", "other text",
                      "<<< Create a file named muthu.txt on Desktop >>>"])
        r = D.find(self.sc.scan(img).text)
        print("\n[e2e]", [i.text for i in r.instructions], [i.kind for i in r.issues])
        self.assertEqual(len(r.instructions), 2)
        self.assertIn("program", r.instructions[0].text); self.assertIn("muthu", r.instructions[1].text)
        h = InstructionHistory(); [h.mark_done(i) for i in r.instructions]
        new, skipped = h.filter_new(D.find(self.sc.scan(img).text).instructions)
        self.assertEqual(new, []); self.assertEqual(len(skipped), 2)
    def test_end_to_end_unclosed(self):
        r = D.find(self.sc.scan(render(["<<< Write a C program to add"])).text)
        self.assertEqual(r.instructions, []); self.assertIn("unclosed", [i.kind for i in r.issues])

if __name__ == "__main__":
    unittest.main(verbosity=2)
