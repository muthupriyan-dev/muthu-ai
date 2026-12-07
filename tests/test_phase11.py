import os, re, shutil, subprocess, sys, tempfile, threading, time, unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import release_check as rc
from automation import HotkeyManager, HotkeyError, parse_hotkey
from automation.feedback import Beeper, SilentFeedback, PATTERNS
from automation.service import build_service
from automation.silent import SingleInstance, SilentLog, run_silent, MUTEX_NAME
from config import settings
from core import launcher as L
from safety import deny_all
from tests.helpers import MockEngine
from tests import test_phase7 as t7

ROOT = Path(__file__).resolve().parent.parent
P, act, CREATE, FakeScanner, FakeTyper = t7.P, t7.act, t7.CREATE, t7.FakeScanner, t7.FakeTyper

class LoadableMock(MockEngine):
    def load(self): pass

class NameBeeper:
    def __init__(self): self.names = []
    def play(self, name): self.names.append(name)
    def close(self): pass

def rep(status, text="report text"):
    return SimpleNamespace(status=status, render=lambda: text)

class TestBeeper(unittest.TestCase):
    def test_pattern_played_in_order(self):
        calls = []; b = Beeper(player=lambda f, ms: calls.append((f, ms)), threaded=False, sleep=lambda s: None)
        b.play("success"); self.assertEqual(calls, PATTERNS["success"])
    def test_unknown_disabled_and_no_player(self):
        calls = []
        Beeper(player=lambda f, m: calls.append(1), threaded=False).play("nope")
        Beeper(player=lambda f, m: calls.append(1), enabled=False, threaded=False).play("ack")
        self.assertEqual(calls, [])
        self.assertFalse(Beeper(player=None, enabled=True, threaded=False).enabled if os.name != "nt" else False)   # no sound backend = silent
    def test_sound_device_failure_never_raises(self):
        def boom(f, ms): raise RuntimeError("Failed to beep")
        Beeper(player=boom, threaded=False, sleep=lambda s: None).play("fail")
    def test_threaded_queue_keeps_order_and_drains(self):
        calls = []; b = Beeper(player=lambda f, ms: calls.append(f), sleep=lambda s: None)
        b.play("ack"); b.play("busy"); b.play("quit"); b.drain()
        self.assertEqual(calls, [f for n in ("ack", "busy", "quit") for f, _ in PATTERNS[n]])
        b.close(); b.close()
    def test_patterns_are_all_distinct(self):
        seen = [tuple(p) for p in PATTERNS.values()]
        self.assertEqual(len(seen), len(set(seen)))

class TestFeedback(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()); self.logs = []; self.b = NameBeeper()
        self.fb = SilentFeedback(self.b, self.logs.append, self.tmp / "last_result.txt")
    def tearDown(self): shutil.rmtree(self.tmp, ignore_errors=True)
    def test_status_to_beep(self):
        for status, beep in (("ok", "success"), ("nothing", "nothing"), ("partial", "fail"), ("failed", "fail"), ("error", "fail"), ("stopped", "stopped")):
            self.b.names.clear(); self.fb("started", {}); self.fb("finished", {"report": rep(status)})
            self.assertEqual(self.b.names, ["ack", beep], status)
    def test_stop_key_beeps_once_not_twice(self):
        self.fb("started", {}); self.fb("stop_requested", {}); self.fb("finished", {"report": rep("stopped")})
        self.assertEqual(self.b.names, ["ack", "stopped"])
        self.b.names.clear(); self.fb("started", {}); self.fb("finished", {"report": rep("stopped")})        # flag resets each run
        self.assertEqual(self.b.names, ["ack", "stopped"])
    def test_last_result_and_log(self):
        self.fb("scanned", {"found": 2, "new": 1}); self.fb("planning", {"instruction": "make a"}); self.fb("executing", {"summary": "s"})
        self.fb("finished", {"report": rep("ok", "[OK] done")})
        self.assertIn("[OK] done", (self.tmp / "last_result.txt").read_text()); self.assertEqual(len(self.logs), 4)
    def test_unwritable_last_result_is_ignored(self):
        fb = SilentFeedback(self.b, self.logs.append, self.tmp / "no" / "such" / "dir.txt")
        fb("finished", {"report": rep("ok")}); self.assertEqual(self.b.names, ["success"])
    def test_stop_while_idle_still_beeps(self):
        self.fb("stop_requested", {}); self.assertEqual(self.b.names, ["stopped"])

class TestSingleInstance(unittest.TestCase):
    def setUp(self): self.tmp = Path(tempfile.mkdtemp())
    def tearDown(self): shutil.rmtree(self.tmp, ignore_errors=True)
    @unittest.skipIf(os.name == "nt", "posix lock")
    def test_posix_lock(self):
        a, b = SingleInstance(self.tmp / "l.lock"), SingleInstance(self.tmp / "l.lock")
        self.assertTrue(a.acquire()); self.assertFalse(b.acquire())
        a.release(); self.assertTrue(b.acquire()); b.release()
    def test_windows_mutex_logic_with_fake_kernel32(self):
        k = mock.Mock(); k.CreateMutexW.return_value = 77; err = [0]
        first = SingleInstance("x", "nt", k, lambda: err[0])
        self.assertTrue(first.acquire()); self.assertEqual(k.CreateMutexW.call_args[0][2], MUTEX_NAME)
        err[0] = 183
        self.assertFalse(SingleInstance("x", "nt", k, lambda: err[0]).acquire()); k.CloseHandle.assert_called_with(77)
        first.release(); k.CloseHandle.assert_called_with(77)
        k.CreateMutexW.return_value = 0                                  # cannot create: do not lock the user out
        self.assertTrue(SingleInstance("x", "nt", k, lambda: 5).acquire())

class TestHotkeyExtras(unittest.TestCase):
    def test_extra_combo_registered(self):
        got = {}
        class Lst:
            def __init__(s, m): got.update(m)
            def start(s): pass
            def stop(s): pass
        ran = []; hm = HotkeyManager("ctrl+alt+m", "ctrl+alt+n", lambda: None, lambda: None, Lst, extra={"ctrl+alt+q": lambda: ran.append("q")})
        hm.start(); self.assertEqual(sorted(got), ["<ctrl>+<alt>+m", "<ctrl>+<alt>+n", "<ctrl>+<alt>+q"]); got["<ctrl>+<alt>+q"](); self.assertEqual(ran, ["q"])
    def test_duplicates_rejected(self):
        for extra in ({"ctrl+alt+m": print}, {"Ctrl+Alt+N": print}, {"ctrl+alt+q": print, "alt+ctrl+q": print}):
            with self.assertRaises(HotkeyError, msg=str(extra)): HotkeyManager("ctrl+alt+m", "ctrl+alt+n", None, None, extra=extra)
    def test_modifier_order_does_not_make_a_different_chord(self):
        self.assertEqual(parse_hotkey("alt+ctrl+m"), parse_hotkey("ctrl+alt+m")); self.assertEqual(parse_hotkey("cmd+shift+ctrl+f9"), "<ctrl>+<shift>+<cmd>+<f9>")
        with self.assertRaises(HotkeyError): HotkeyManager("ctrl+alt+m", "alt+ctrl+m", None, None)              # run == stop in disguise
    def test_default_settings_are_three_distinct_valid_hotkeys(self):
        combos = {parse_hotkey(settings.DEFAULTS[k]) for k in ("hotkey", "emergency_stop_hotkey", "quit_hotkey")}
        self.assertEqual(len(combos), 3); self.assertEqual(settings.DEFAULTS["emergency_stop_hotkey"], "ctrl+alt+n")
        self.assertIs(settings.DEFAULTS["silent_beeps"], True)
    def test_win_keys_are_accepted_by_syntax_but_documented_as_unsupported(self):
        parse_hotkey("win+m")                                             # syntax is fine ...
        self.assertIn("NOT used", (ROOT / "docs" / "USER_GUIDE.md").read_text())   # ... but the guide says why not to

class FakeListener:
    def __init__(self, mapping): self.mapping = mapping
    def start(self): pass
    def stop(self): pass
    def join(self): pass

class SilentBase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()).resolve(); self.app = self.tmp / "app"; self.app.mkdir()
        self.cfg = {**settings.DEFAULTS, "typing_backend": "none"}; self.rep = {"ram_available_gb": 8.0, "cpu_cores": 4}
        self.beeper, self.mapping, self.quit, self.code = NameBeeper(), {}, threading.Event(), []
        self.ok_checks = lambda: [L.Check(n, True, "ok") for n in L.NEEDS["silent"]]
    def tearDown(self):
        self.quit.set()
        if hasattr(self, "thread"): self.thread.join(3)
        shutil.rmtree(self.tmp, ignore_errors=True)
    def factory(self, mapping): self.mapping.update(mapping); return FakeListener(mapping)
    def start(self, engine, scanner, typer=None, **kw):
        kw.setdefault("readiness_fn", self.ok_checks)
        self.thread = threading.Thread(target=lambda: self.code.append(run_silent(
            self.cfg, self.app, self.rep, listener_factory=self.factory, scanner=scanner, typer=typer, engine_factory=lambda: engine,
            beeper=self.beeper, redirect_output=False, quit_event=self.quit, **kw)), daemon=True)
        self.thread.start()
        return self.wait(lambda: "ready" in self.beeper.names or self.code)
    def wait(self, cond, secs=5):
        for _ in range(int(secs / 0.01)):
            if cond(): return True
            time.sleep(0.01)
        return False
    def key(self, name): return parse_hotkey(self.cfg[name])
    def press_run(self, expect_names):
        before = len(self.beeper.names); self.mapping[self.key("hotkey")]()
        self.assertTrue(self.wait(lambda: len(self.beeper.names) >= before + expect_names), self.beeper.names)
    @property
    def logs(self): return self.app / "logs"
    @property
    def ws(self): return self.app / "workspace"

class TestRunSilent(SilentBase):
    def test_full_session_run_stop_quit(self):
        self.assertTrue(self.start(LoadableMock(P(CREATE("s.txt", "Hi"))), FakeScanner("// <<< make s.txt with Hi >>>")))
        self.assertEqual(self.beeper.names, ["ready"])
        self.press_run(2); self.assertEqual(self.beeper.names, ["ready", "ack", "success"])
        self.assertEqual((self.ws / "s.txt").read_text(), "Hi")
        self.assertIn("[OK]", (self.logs / "last_result.txt").read_text()); self.assertIn("scan started", (self.logs / "silent.log").read_text())
        self.press_run(2); self.assertEqual(self.beeper.names[-2:], ["ack", "nothing"])           # same screen: nothing new
        self.assertTrue((self.logs / "silent.pid").exists())
        self.mapping[self.key("emergency_stop_hotkey")](); self.assertEqual(self.beeper.names[-1], "stopped")
        self.press_run(0 + 2)                                                                       # still listening after stop
        self.mapping[self.key("quit_hotkey")](); self.thread.join(3)
        self.assertEqual(self.code, [0]); self.assertEqual(self.beeper.names[-1], "quit"); self.assertFalse((self.logs / "silent.pid").exists())
    def test_delete_is_refused_in_silent_mode(self):
        self.ws.mkdir(parents=True); (self.ws / "a.txt").write_text("keep")
        self.cfg["service_confirm"] = "console"                    # even if the user asked for console prompts
        self.start(LoadableMock(P(act("delete_file", path="a.txt"))), FakeScanner("<<< delete a.txt >>>"))
        self.press_run(2)
        self.assertEqual(self.beeper.names[-1], "fail"); self.assertTrue((self.ws / "a.txt").exists())
        self.assertIn("declined", (self.logs / "last_result.txt").read_text().lower() + (self.logs / "silent.log").read_text().lower())
    def test_build_service_without_console_never_prompts(self):
        svc, _ = build_service({**self.cfg, "service_confirm": "console"}, self.app, self.rep, listener_factory=lambda m: FakeListener(m),
                               scanner=FakeScanner("x"), console=False)
        self.assertIs(svc.pipeline.executor.confirm, deny_all)
    def test_run_silent_builds_the_service_without_console_prompts(self):
        from automation import service as service_module
        real, seen = service_module.build_service, {}
        def spy(*a, **k): seen.update(k); return real(*a, **k)
        with mock.patch("automation.silent.build_service", spy):
            self.assertTrue(self.start(LoadableMock(), FakeScanner("x")))
        self.assertIs(seen["console"], False); self.assertEqual(list(seen["extra_hotkeys"]), [self.cfg["quit_hotkey"]])
    def test_busy_second_press(self):
        gate = threading.Event()
        self.start(LoadableMock(P(CREATE("s.txt"))), FakeScanner("<<< make s.txt >>>", gate=gate))
        self.mapping[self.key("hotkey")]()
        self.assertTrue(self.wait(lambda: "ack" in self.beeper.names))
        self.mapping[self.key("hotkey")](); self.assertTrue(self.wait(lambda: "busy" in self.beeper.names))
        self.assertIn("Already working", (self.logs / "silent.log").read_text()); gate.set()
        self.assertTrue(self.wait(lambda: "success" in self.beeper.names))
    def test_missing_pieces_stop_startup_with_clear_log(self):
        bad = lambda: [L.Check("model", False, "No model", "Copy a GGUF into models/")]
        self.start(LoadableMock(), FakeScanner("x"), readiness_fn=bad); self.thread.join(3)
        self.assertEqual((self.code, self.beeper.names), ([2], ["startup_error"])); log = (self.logs / "silent.log").read_text()
        self.assertIn("model", log); self.assertIn("Copy a GGUF", log); self.assertEqual(self.mapping, {})
    def test_already_running(self):
        inst = mock.Mock(); inst.acquire.return_value = False
        self.start(LoadableMock(), FakeScanner("x"), instance=inst); self.thread.join(3)
        self.assertEqual((self.code, self.beeper.names), ([3], ["busy"])); self.assertIn("already running", (self.logs / "silent.log").read_text())
        self.assertEqual(self.mapping, {})
    def test_hotkey_listener_failure(self):
        def bad_factory(m): raise HotkeyError("Wayland blocks global hotkeys.")
        self.factory = bad_factory
        self.start(LoadableMock(), FakeScanner("x")); self.thread.join(3)
        self.assertEqual((self.code, self.beeper.names), ([2], ["startup_error"])); self.assertIn("Wayland", (self.logs / "silent.log").read_text())
        self.assertFalse((self.logs / "silent.pid").exists())
    def test_unexpected_startup_error_is_logged(self):
        self.factory = lambda m: (_ for _ in ()).throw(RuntimeError("boom"))
        self.start(LoadableMock(), FakeScanner("x")); self.thread.join(3)
        self.assertEqual(self.code, [2]); self.assertIn("boom", (self.logs / "silent.log").read_text())
    def test_typing_goes_to_cursor(self):
        t = FakeTyper()
        self.start(LoadableMock(P(act("type_text", text="hello"))), FakeScanner("<<< type hello >>>"), typer=t)
        self.press_run(2); self.assertEqual(t.typed, ["hello"])

class TestSilentLog(unittest.TestCase):
    def test_log_lines_and_rotation(self):
        d = Path(tempfile.mkdtemp())
        try:
            log = SilentLog(d / "silent.log", max_bytes=50); log("a\nb"); self.assertEqual(len((d / "silent.log").read_text().splitlines()), 2)
            log("x" * 100); SilentLog(d / "silent.log", max_bytes=50); self.assertTrue((d / "silent.log.1").exists())
            SilentLog(d / "nope" / "deeper" / "x.log")("fine")            # creates folders
        finally: shutil.rmtree(d)
    def test_ensure_streams_for_pythonw(self):
        with mock.patch.object(sys, "stdout", None), mock.patch.object(sys, "stderr", None):
            L.ensure_streams(); sys.stdout.write("x"); sys.stderr.write("y")
            out, err = sys.stdout, sys.stderr
        out.close(); err.close()
    def test_launcher_passes_silent_straight_through(self):
        calls = []
        with mock.patch.dict(os.environ):
            code = L.main(["--silent"], Path(tempfile.mkdtemp()), lambda p="": 1 / 0, lambda s: 1 / 0, lambda a: calls.append(a) or 0)
        self.assertEqual((code, calls), (0, [["--silent"]]))
    def test_app_flag_calls_run_silent(self):
        import app as app_module
        with mock.patch("automation.silent.run_silent", return_value=0) as rs, mock.patch("builtins.print"):
            self.assertEqual(app_module.main(["--silent"]), 0)
        rs.assert_called_once()

class TestSilentLaunchers(unittest.TestCase):
    def read(self, n): return (ROOT / n).read_bytes()
    def test_bat_files_format(self):
        for name in ("Start_MUTHU_AI_Silent.bat", "Stop_MUTHU_AI.bat"):
            b = self.read(name); self.assertTrue(b.isascii(), name); self.assertEqual(b.count(b"\n"), b.count(b"\r\n"), name)
            t = b.decode(); labels = set(re.findall(r"^:(\w+)", t, re.M))
            for g in re.findall(r"goto :(\w+)", t): self.assertIn(g, labels, f"{name}: {g}")
    def test_silent_bat_starts_windowless_python(self):
        t = self.read("Start_MUTHU_AI_Silent.bat").decode()
        for needle in ("pythonw.exe", 'start "" %PYW% launch.py --silent', "pyw -3", "MUTHU_PORTABLE", 'cd /d "%~dp0"'): self.assertIn(needle, t)
        self.assertNotIn("pause\r\nexit /b 0", t)                                   # the success path must not leave a window waiting
        self.assertTrue((ROOT / "launch.py").exists())
    def test_stop_bat_is_careful(self):
        t = self.read("Stop_MUTHU_AI.bat").decode()
        self.assertIn("logs\\silent.pid", t); self.assertIn('IMAGENAME eq pythonw.exe', t); self.assertIn("findstr /R", t)
        self.assertIn("taskkill /PID %PID%", t)
    @unittest.skipUnless(shutil.which("bash"), "bash")
    def test_silent_sh_syntax_and_format(self):
        b = self.read("start_muthu_ai_silent.sh"); self.assertNotIn(b"\r", b); self.assertTrue(b.startswith(b"#!/usr/bin/env bash"))
        self.assertEqual(subprocess.run(["bash", "-n", str(ROOT / "start_muthu_ai_silent.sh")]).returncode, 0)
        self.assertIn(b"--silent", b)
    def test_release_gates_still_pass(self):
        self.assertEqual(rc.check_line_endings(ROOT).status, "PASS"); self.assertEqual(rc.check_version(ROOT).status, "PASS")
        self.assertEqual(rc.check_settings_documented(ROOT).status, "PASS")

if __name__ == "__main__":
    unittest.main()
