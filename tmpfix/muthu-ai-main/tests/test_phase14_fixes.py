"""Phase 14: regression tests for the review fixes (v0.13.0)."""
import json, os, shutil, stat, tempfile, time, unittest
from pathlib import Path
from unittest import mock

from action_executor.executor import ActionExecutor, ActionResult, ExecutionReport
from action_planner.planner import ActionPlanner, PlanError
from ai_engine import model_selector as ms
from ai_engine.base import GenResult
from automation.pipeline import _should_remember
from automation.typer import PynputTyper, TypingError
from automation.window_guard import is_blocked, make_guard
from config import settings
from core import system_check
from instruction_detector.detector import InstructionDetector
from instruction_detector.history import make_key
from safety import PathPolicy

class Tmp(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)

class TestModelsAndEnv(Tmp):
    def test_setup_usb_models_are_in_catalog(self):
        d = self.root / "models"; d.mkdir()
        (d / "qwen2.5-1.5b-instruct-q4_k_m.gguf").write_bytes(b"x")
        model, _ = ms.select_model(8, d)
        self.assertEqual(model["id"], "qwen2.5-1.5b-q4")
        self.assertEqual(ms.select_model(8, d, "qwen2.5-1.5b-q4")[0]["id"], "qwen2.5-1.5b-q4")

    def test_models_dir_env_is_read_but_user_setting_wins(self):
        with mock.patch.dict(os.environ, {"MUTHU_AI_MODELS_DIR": str(self.root / "m")}):
            self.assertEqual(settings.load(self.root / "none.json")["models_dir"], str(self.root / "m"))
            (self.root / "u.json").write_text(json.dumps({"models_dir": "mine"}))
            self.assertEqual(settings.load(self.root / "u.json")["models_dir"], "mine")

    def test_portable_env_from_setup_usb_launcher(self):
        with mock.patch.dict(os.environ, {"MUTHU_AI_PORTABLE": "1"}):
            os.environ.pop("MUTHU_PORTABLE", None)
            self.assertEqual(settings.load(self.root / "none.json")["home_folders"], [])

class TestBackupPrune(Tmp):
    def test_fresh_backup_of_an_old_file_survives(self):
        (self.root / "workspace").mkdir()
        ex = ActionExecutor(PathPolicy(self.root, home=self.root / "home", home_folders=[]), {"backup_keep": 3})
        b = self.root / "backups"; b.mkdir(); now = time.time()
        for i in range(3):
            f = b / f"old{i}.txt"; f.write_text("o"); os.utime(f, (now - 10 * i, now - 10 * i))
        src = self.root / "workspace" / "old.txt"; src.write_text("important")
        os.utime(src, (now - 86400 * 400,) * 2)
        dest = ex._backup(src)
        self.assertTrue(dest.exists()); self.assertEqual(len(list(b.iterdir())), 3)

class TestDuplicateKey(unittest.TestCase):
    def test_meaning_symbols_matter(self):
        self.assertNotEqual(make_key("calculate 5+3"), make_key("calculate 5-3"))
        self.assertNotEqual(make_key("calculate 12*7+3"), make_key("calculate 12+7*3"))
        self.assertNotEqual(make_key("create a/b.txt"), make_key("create ab.txt"))
        self.assertEqual(make_key("create a\\b.txt"), make_key("create a/b.txt"))
        self.assertEqual(make_key("calculate 5 + 3"), make_key("Calculate 5+3!"))      # spacing / case / ! are still noise

class TestDetector(unittest.TestCase):
    D = InstructionDetector()
    def found(self, text): return [i.text for i in self.D.find(text).instructions]
    def test_git_conflict_markers_ignored(self):
        self.assertEqual(self.found("<<<<<<< HEAD\nremove the old file\n=======\nx\n>>>>>>> feature"), [])
    def test_python_prompt_and_here_string_ignored(self):
        self.assertEqual(self.found('$ cat <<< "hi"\nhi\n>>> print(1)\n1'), [])
    def test_real_instructions_still_work(self):
        self.assertEqual(self.found("<<< Create a.txt >>>"), ["Create a.txt"])
        self.assertEqual(self.found("< < < Create a.txt > > >"), ["Create a.txt"])        # OCR spacing
        self.assertEqual(self.found("<<< do this\nand that\n>>>"), ["do this and that"])     # closing >>> alone on its line
        self.assertEqual(self.found("««Create a.txt»»"), ["Create a.txt"])

class TestRemember(unittest.TestCase):
    def rep(self, *statuses):
        return ExecutionReport([ActionResult({"action": "x"}, s, "m") for s in statuses])
    def test_rules(self):
        self.assertTrue(_should_remember(self.rep("done")))
        self.assertTrue(_should_remember(self.rep("denied")))
        self.assertFalse(_should_remember(self.rep("error")))           # failed -> retry on the next hotkey press
        self.assertFalse(_should_remember(self.rep("declined")))
        self.assertFalse(_should_remember(self.rep("done", "stopped")))
        self.assertFalse(_should_remember(None))

class TestReportOutput(unittest.TestCase):
    def test_output_can_be_left_out(self):
        rep = ExecutionReport([ActionResult({"action": "read_file"}, "done", "Read x", "SECRET TEXT")])
        self.assertIn("SECRET TEXT", rep.render())
        self.assertNotIn("SECRET TEXT", rep.render(include_output=False))

class TestTruncatedCode(unittest.TestCase):
    class Eng:
        def __init__(self, truncated): self.truncated = truncated
        def generate(self, *a, **k): return GenResult("int main() {", 5, 0.1, self.truncated)
    def test_cut_code_is_refused(self):
        with self.assertRaises(PlanError):
            ActionPlanner(self.Eng(True)).generate_code("c", "task")
        self.assertEqual(ActionPlanner(self.Eng(False)).generate_code("c", "task"), "int main() {")

class TestTypingGuard(unittest.TestCase):
    class Ctl:
        def __init__(self): self.out = []
        def type(self, s): self.out.append(s)
    def typer(self, guard):
        c = self.Ctl(); return PynputTyper(controller=c, sleep=lambda s: None, guard=guard), c
    def test_multiline_blocked_in_terminal_single_line_allowed(self):
        t, c = self.typer(lambda: "ConsoleWindowClass")
        with self.assertRaises(TypingError):
            t.type_text("rm x\nls\n")
        self.assertEqual(c.out, [])
        t.type_text("one line"); self.assertEqual("".join(c.out), "one line")
    def test_editor_and_no_guard_allowed(self):
        t, c = self.typer(lambda: None); t.type_text("a\nb"); self.assertEqual("".join(c.out), "a\nb")
        t, c = self.typer(None); t.type_text("a\nb"); self.assertEqual("".join(c.out), "a\nb")
    def test_is_blocked(self):
        pats = ["terminal", "powershell", "consolewindowclass"]
        self.assertTrue(is_blocked(("ConsoleWindowClass", "C:\\Windows\\cmd.exe"), pats))
        self.assertTrue(is_blocked(("x", "Administrator: Windows PowerShell"), ["windows powershell"]))
        self.assertTrue(is_blocked(("gnome-terminal-server", "user@pc: ~"), pats))
        self.assertIsNone(is_blocked(("Chrome_WidgetWin_1", "bash terminal cheat sheet - Chrome"), pats))   # title only counts at its start
        self.assertIsNone(is_blocked(None, pats))
    def test_make_guard(self):
        self.assertIsNone(make_guard([]))
        g = make_guard(["terminal"], getter=lambda: ("gnome-terminal-server", ""))
        self.assertTrue(g())
        self.assertIsNone(make_guard(["terminal"], getter=lambda: None)())              # unknown window = allowed

class TestScriptConfirm(Tmp):
    def ex(self, answer, **cfg):
        self.asked = []
        def confirm(req): self.asked.append(req); return answer
        pol = PathPolicy(self.root, home=self.root / "home", home_folders=[]); pol.ensure_workspace()
        return ActionExecutor(pol, cfg, confirm=confirm)
    def create(self, ex, name):
        return ex.execute_action({"action": "create_file", "args": {"path": name, "content": "x", "overwrite": False}})
    def test_script_needs_yes(self):
        r = self.create(self.ex(False), "workspace/a.py")
        self.assertEqual(r.status, "declined"); self.assertFalse((self.root / "workspace" / "a.py").exists())
        self.assertEqual(self.create(self.ex(True), "workspace/b.py").status, "done")
    def test_text_files_and_switch_off(self):
        ex = self.ex(False)
        self.assertEqual(self.create(ex, "workspace/a.txt").status, "done"); self.assertEqual(self.asked, [])
        self.assertEqual(self.create(self.ex(False, confirm_script_files=False), "workspace/c.py").status, "done")
    def test_more_script_types_blocked_by_default(self):
        for ext in (".js", ".hta", ".wsf", ".pyw", ".url", ".sh.desktop"):
            self.assertIn(ext.split(".sh")[-1] if ext == ".sh.desktop" else ext, settings.DEFAULTS["blocked_extensions"])
    @unittest.skipIf(os.name == "nt", "POSIX permissions")
    def test_atomic_write_keeps_mode(self):
        f = self.root / "run.sh"; f.write_text("old"); f.chmod(0o755)
        ActionExecutor._atomic_write(f, "new")
        self.assertEqual(stat.S_IMODE(f.stat().st_mode), 0o755)
        g = self.root / "fresh.txt"; ActionExecutor._atomic_write(g, "x")
        self.assertEqual(stat.S_IMODE(g.stat().st_mode), 0o644)

class TestFilesystemDetect(unittest.TestCase):
    def test_usb_vs_usb2(self):
        mounts = "/dev/a / ext4 rw 0 0\n/dev/b /mnt/usb vfat rw 0 0\n/dev/c /mnt/usb2 exfat rw 0 0\n"
        with mock.patch("core.system_check.platform.system", return_value="Linux"), \
             mock.patch("builtins.open", mock.mock_open(read_data=mounts)):
            self.assertEqual(system_check.get_filesystem("/mnt/usb2/app"), "exfat")
            self.assertEqual(system_check.get_filesystem("/mnt/usb/app"), "vfat")

class TestSetupUsbHash(Tmp):
    def test_hash_recorded_and_enforced(self):
        import setup_usb as su
        f = self.root / "tool.zip"; f.write_bytes(b"abc")
        su._check_hash(f, "tool")
        self.assertIn(su._sha256(f), (self.root / "sha256.txt").read_text())
        with mock.patch.dict(su.KNOWN_SHA256, {"tool.zip": "0" * 64}):
            with self.assertRaises(su.StepError):
                su._check_hash(f, "tool")
        self.assertFalse(f.exists())                                   # a file with the wrong hash is deleted
    def test_llama_tag_option(self):
        import setup_usb as su
        self.assertEqual(su.build_parser().parse_args(["--llama-tag", "b6000"]).llama_tag, "b6000")

if __name__ == "__main__":
    unittest.main()
