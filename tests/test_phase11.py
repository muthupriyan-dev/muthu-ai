import os, re, shutil, subprocess, sys, tempfile, threading, time, unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import release_check as rc
from automation import HotkeyManager, HotkeyError, parse_hotkey
from automation.dot import (DotModel, NullIndicator, Update, corner_position, make_indicator, native_error_box, COLORS, GRAY, GREEN, RED, CORNERS)
from automation.feedback import SilentFeedback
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

class FakeIndicator:
    """Records what the dot would do. visible=True means a real dot exists (so no message box is needed)."""
    def __init__(self, visible=True):
        self.visible, self.model, self.events = visible, None, []
    def show(self, color=GRAY): self.events.append(("show", color))
    def push(self, update):
        self.events.append(("push", update.color, update.delay))
        if self.model is not None: self.model.commit(update)
    def flash(self, color, seconds): self.events.append(("flash", color, seconds))
    def run_until(self, event): event.wait()
    def close(self): self.events.append(("close",))
    @property
    def colors(self): return [e[1] for e in self.events if e[0] in ("show", "push", "flash")]

def rep(status, text="report text"):
    return SimpleNamespace(status=status, render=lambda: text)

class Clock:
    def __init__(self): self.t = 100.0
    def __call__(self): return self.t

class TestDotModel(unittest.TestCase):
    def setUp(self): self.clock = Clock(); self.m = DotModel(0.8, self.clock)
    def fin(self, status): return self.m.on_event("finished", {"report": rep(status)})
    def test_run_makes_green_then_gray_after_a_visible_blink(self):
        up = self.m.on_event("started"); self.assertEqual((up.color, up.delay), (GREEN, 0)); self.assertTrue(self.m.commit(up))
        self.clock.t += 0.3; done = self.fin("ok")
        self.assertEqual(done.color, GRAY); self.assertAlmostEqual(done.delay, 0.5)        # stays green 0.8 s in total
        self.clock.t += 5; up2 = self.m.on_event("started"); self.m.commit(up2); self.clock.t += 5
        self.assertEqual(self.fin("nothing").delay, 0)                                        # long run: no extra wait
    def test_problems_are_red_immediately(self):
        self.m.commit(self.m.on_event("started"))
        for status in ("failed", "partial", "error"):
            up = self.fin(status); self.assertEqual((up.color, up.delay), (RED, 0), status)
    def test_ok_nothing_and_stopped_are_gray(self):
        for status in ("ok", "nothing", "stopped"):
            self.assertEqual(self.fin(status).color, GRAY, status)
    def test_stop_key_is_gray_at_once(self):
        self.m.commit(self.m.on_event("started")); up = self.m.on_event("stop_requested")
        self.assertEqual((up.color, up.delay), (GRAY, 0))
    def test_red_stays_until_the_next_run_or_stop(self):
        self.m.commit(self.m.on_event("started")); self.m.commit(self.fin("failed")); self.assertEqual(self.m.color, RED)
        self.assertIsNone(self.m.on_event("scanned", {"found": 0, "new": 0}))                 # other events do not change the dot
        self.m.commit(self.m.on_event("started")); self.assertEqual(self.m.color, GREEN)
        self.m.commit(self.m.on_event("stop_requested")); self.assertEqual(self.m.color, GRAY)
    def test_old_delayed_update_cannot_override_a_newer_one(self):
        self.m.commit(self.m.on_event("started")); late_gray = self.fin("ok")                  # would turn gray in 0.8 s ...
        new_green = self.m.on_event("started")                                                 # ... but a new run starts first
        self.assertFalse(self.m.commit(late_gray)); self.assertTrue(self.m.commit(new_green)); self.assertEqual(self.m.color, GREEN)
    def test_three_distinct_colours(self):
        self.assertEqual(len({COLORS[GRAY], COLORS[GREEN], COLORS[RED]}), 3)

class TestCornerAndIndicators(unittest.TestCase):
    def test_corner_positions(self):
        g = (0, 0, 1920, 1040)
        self.assertEqual(corner_position("top-left", g, 18, 6), (6, 6)); self.assertEqual(corner_position("top-right", g, 18, 6), (1896, 6))
        self.assertEqual(corner_position("bottom-left", g, 18, 6), (6, 1016)); self.assertEqual(corner_position("bottom-right", g, 18, 6), (1896, 1016))
        self.assertEqual(corner_position("bottom-right", (1920, 0, 1280, 720), 10, 5), (3185, 705))     # second monitor offset
        self.assertEqual(set(CORNERS), {"top-left", "top-right", "bottom-left", "bottom-right"})
    def test_null_indicator_is_harmless_and_make_indicator_respects_setting(self):
        n = NullIndicator("why"); n.show(); n.push(Update(GREEN, 0, 1)); n.flash(RED, 1); n.close(); ev = threading.Event(); ev.set(); n.run_until(ev)
        self.assertFalse(n.visible)
        self.assertIsInstance(make_indicator({"silent_dot": False}), NullIndicator)
        with mock.patch.dict(sys.modules, {"ui.dot_qt": None}):                                # PySide6 layer cannot be imported
            ind = make_indicator({"silent_dot": True}); self.assertIsInstance(ind, NullIndicator); self.assertIn("no dot", ind.reason)
    def test_native_error_box_only_on_windows(self):
        u = mock.Mock(); native_error_box("x", "posix", u); u.MessageBoxW.assert_not_called()
        native_error_box("problem " * 200, "nt", u); args = u.MessageBoxW.call_args[0]
        self.assertEqual(args[2], "MUTHU AI"); self.assertLessEqual(len(args[1]), 600)
        native_error_box("x", "nt", mock.Mock(MessageBoxW=mock.Mock(side_effect=OSError)))      # never raises

class TestFeedback(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()); self.logs = []; self.ind = FakeIndicator(); self.model = DotModel(0.8)
        self.ind.model = self.model; self.fb = SilentFeedback(self.logs.append, self.tmp / "last_result.txt", self.model, self.ind)
    def tearDown(self): shutil.rmtree(self.tmp, ignore_errors=True)
    def test_events_drive_the_dot(self):
        self.fb("started", {}); self.fb("scanned", {"found": 1, "new": 1}); self.fb("finished", {"report": rep("ok")})
        self.assertEqual(self.ind.colors, [GREEN, GRAY])
        self.fb("started", {}); self.fb("finished", {"report": rep("failed")}); self.assertEqual(self.ind.colors[-2:], [GREEN, RED])
    def test_stop_key(self):
        self.fb("started", {}); self.fb("stop_requested", {}); self.fb("finished", {"report": rep("stopped")})
        self.assertEqual(self.ind.colors, [GREEN, GRAY, GRAY])
    def test_last_result_and_log(self):
        self.fb("scanned", {"found": 2, "new": 1}); self.fb("planning", {"instruction": "make a"}); self.fb("executing", {"summary": "s"})
        self.fb("finished", {"report": rep("ok", "[OK] done")})
        self.assertIn("[OK] done", (self.tmp / "last_result.txt").read_text()); self.assertEqual(len(self.logs), 4)
    def test_unwritable_last_result_is_ignored(self):
        fb = SilentFeedback(self.logs.append, self.tmp / "no" / "such" / "dir.txt", self.model, self.ind)
        fb("finished", {"report": rep("ok")}); self.assertEqual(self.ind.colors, [GRAY])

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
        self.assertIs(settings.DEFAULTS["silent_dot"], True); self.assertNotIn("silent_beeps", settings.DEFAULTS)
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
        self.ind, self.boxes, self.mapping, self.quit, self.code = FakeIndicator(), [], {}, threading.Event(), []
        self.ok_checks = lambda: [L.Check(n, True, "ok") for n in L.NEEDS["silent"]]
    def tearDown(self):
        self.quit.set()
        if hasattr(self, "thread"): self.thread.join(3)
        shutil.rmtree(self.tmp, ignore_errors=True)
    def factory(self, mapping): self.mapping.update(mapping); return FakeListener(mapping)
    def start(self, engine, scanner, typer=None, **kw):
        kw.setdefault("readiness_fn", self.ok_checks); kw.setdefault("indicator", self.ind)
        self.thread = threading.Thread(target=lambda: self.code.append(run_silent(
            self.cfg, self.app, self.rep, listener_factory=self.factory, scanner=scanner, typer=typer, engine_factory=lambda: engine,
            redirect_output=False, quit_event=self.quit, error_box=self.boxes.append, **kw)), daemon=True)
        self.thread.start()
        return self.wait(lambda: ("show", GRAY) in self.ind.events or self.code)
    def wait(self, cond, secs=5):
        for _ in range(int(secs / 0.01)):
            if cond(): return True
            time.sleep(0.01)
        return False
    def key(self, name): return parse_hotkey(self.cfg[name])
    def press_run(self, final_color=GRAY):
        n = len(self.ind.colors); self.mapping[self.key("hotkey")]()
        self.assertTrue(self.wait(lambda: len(self.ind.colors) >= n + 2 and self.ind.colors[-1] == final_color), self.ind.events)
    @property
    def logs(self): return self.app / "logs"
    @property
    def ws(self): return self.app / "workspace"
    def log_text(self): return (self.logs / "silent.log").read_text()

class TestRunSilent(SilentBase):
    def test_full_session_run_stop_quit(self):
        self.assertTrue(self.start(LoadableMock(P(CREATE("s.txt", "Hi"))), FakeScanner("// <<< make s.txt with Hi >>>")))
        self.assertEqual(self.ind.events, [("show", GRAY)])                                       # gray = ready, listening
        self.press_run()
        self.assertEqual(self.ind.colors, [GRAY, GREEN, GRAY]); gray_push = self.ind.events[-1]
        self.assertGreater(gray_push[2], 0)                                                       # a fast run still blinks green for a moment
        self.assertEqual((self.ws / "s.txt").read_text(), "Hi")
        self.assertIn("[OK]", (self.logs / "last_result.txt").read_text()); self.assertIn("scan started", self.log_text())
        self.press_run(); self.assertEqual(self.ind.colors[-3:], [GRAY, GREEN, GRAY])             # same screen: nothing new, still no red
        self.assertTrue((self.logs / "silent.pid").exists())
        n = len(self.ind.colors); self.mapping[self.key("emergency_stop_hotkey")]()
        self.assertEqual(self.ind.colors[n:], [GRAY])                                             # stop key: gray at once
        self.press_run()                                                                          # still listening after stop
        self.mapping[self.key("quit_hotkey")](); self.thread.join(3)
        self.assertEqual(self.code, [0]); self.assertEqual(self.ind.events[-1], ("close",)); self.assertFalse((self.logs / "silent.pid").exists())
        self.assertIn("MUTHU AI closed", self.log_text())
    def test_problem_turns_the_dot_red_until_next_run(self):
        self.start(LoadableMock(P(act("read_file", path="missing.txt")), P(CREATE("ok.txt"))), FakeScanner("<<< read missing >>> ", "<<< make ok.txt >>>"))
        self.press_run(final_color=RED); self.assertEqual(self.ind.colors[-1], RED)
        self.press_run(final_color=GRAY); self.assertEqual(self.ind.colors[-2:], [GREEN, GRAY])   # a good run clears the red
    def test_delete_is_refused_in_silent_mode(self):
        self.ws.mkdir(parents=True); (self.ws / "a.txt").write_text("keep")
        self.cfg["service_confirm"] = "console"                    # even if the user asked for console prompts
        self.start(LoadableMock(P(act("delete_file", path="a.txt"))), FakeScanner("<<< delete a.txt >>>"))
        self.press_run(final_color=RED)
        self.assertTrue((self.ws / "a.txt").exists())
        self.assertIn("declined", (self.logs / "last_result.txt").read_text().lower() + self.log_text().lower())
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
    def test_busy_second_press_keeps_green(self):
        gate = threading.Event()
        self.start(LoadableMock(P(CREATE("s.txt"))), FakeScanner("<<< make s.txt >>>", gate=gate))
        self.mapping[self.key("hotkey")]()
        self.assertTrue(self.wait(lambda: GREEN in self.ind.colors))
        self.mapping[self.key("hotkey")](); self.assertTrue(self.wait(lambda: "Already working" in self.log_text()))
        self.assertNotIn(RED, self.ind.colors); gate.set()
        self.assertTrue(self.wait(lambda: self.ind.colors[-1] == GRAY and len(self.ind.colors) >= 3))
    def test_missing_pieces_show_red_and_log_the_fix(self):
        bad = lambda: [L.Check("model", False, "No model", "Copy a GGUF into models/")]
        self.start(LoadableMock(), FakeScanner("x"), readiness_fn=bad); self.thread.join(3)
        self.assertEqual(self.code, [2]); self.assertIn(("flash", RED, 10), self.ind.events); self.assertEqual(self.boxes, [])   # a dot exists: no message box
        log = self.log_text(); self.assertIn("model", log); self.assertIn("Copy a GGUF", log); self.assertEqual(self.mapping, {})
    def test_no_dot_at_all_falls_back_to_a_message_box(self):
        self.ind = FakeIndicator(visible=False)
        self.start(LoadableMock(), FakeScanner("x"), readiness_fn=lambda: [L.Check("model", False, "No model", "Copy a GGUF")]); self.thread.join(3)
        self.assertEqual(self.code, [2]); self.assertEqual(len(self.boxes), 1); self.assertIn("Copy a GGUF", self.boxes[0])
    def test_dot_needs_pyside6_only_when_enabled(self):
        no_qt = lambda: self.ok_checks() + [L.Check("pyside6", False, "missing", "pip install PySide6-Essentials")]
        self.start(LoadableMock(), FakeScanner("x"), readiness_fn=no_qt); self.thread.join(3)
        self.assertEqual(self.code, [2]); self.assertIn("pyside6", self.log_text())
        self.ind, self.code, self.quit = FakeIndicator(), [], threading.Event(); self.cfg["silent_dot"] = False
        self.start(LoadableMock(), FakeScanner("x"), readiness_fn=no_qt, indicator=self.ind); self.assertEqual(self.code, [])      # started fine
    def test_already_running(self):
        inst = mock.Mock(); inst.acquire.return_value = False
        self.start(LoadableMock(), FakeScanner("x"), instance=inst); self.thread.join(3)
        self.assertEqual(self.code, [3]); self.assertIn(("flash", RED, 3), self.ind.events); self.assertIn("already running", self.log_text())
        self.assertEqual(self.mapping, {})
    def test_hotkey_listener_failure(self):
        def bad_factory(m): raise HotkeyError("Wayland blocks global hotkeys.")
        self.factory = bad_factory
        self.start(LoadableMock(), FakeScanner("x")); self.thread.join(3)
        self.assertEqual(self.code, [2]); self.assertIn(("flash", RED, 10), self.ind.events); self.assertIn("Wayland", self.log_text())
        self.assertFalse((self.logs / "silent.pid").exists()); self.assertNotIn("MUTHU AI closed", self.log_text())
    def test_unexpected_startup_error_is_logged(self):
        self.factory = lambda m: (_ for _ in ()).throw(RuntimeError("boom"))
        self.start(LoadableMock(), FakeScanner("x")); self.thread.join(3)
        self.assertEqual(self.code, [2]); self.assertIn("boom", self.log_text())
    def test_typing_goes_to_cursor(self):
        t = FakeTyper()
        self.start(LoadableMock(P(act("type_text", text="hello"))), FakeScanner("<<< type hello >>>"), typer=t)
        self.press_run(); self.assertEqual(t.typed, ["hello"])
    def test_settings_for_the_dot_are_validated(self):
        self.assertEqual(settings.check_user_settings({"dot_corner": "top-left", "dot_size": 24, "silent_dot": False}), ([], []))
        for bad in ({"dot_corner": "middle"}, {"dot_size": 5}, {"dot_size": 65}, {"silent_dot": "yes"}):
            self.assertTrue(settings.check_user_settings(bad)[0], bad)

class TestDotQtSmoke(unittest.TestCase):
    """ui/dot_qt.py against a FAKE PySide6: proves our wiring, not that real Qt accepts every call."""
    def setUp(self):
        from tests import fake_pyside
        self.restore = fake_pyside.install()
        import importlib; self.qt = importlib.import_module("ui.dot_qt")
        self.ind = self.qt.QtDotIndicator("top-right", 20); self.model = DotModel(0.8); self.ind.model = self.model
        self.shown = []; self.ind.widget.set_color = self.shown.append
    def tearDown(self): self.restore()
    def test_updates_reach_the_widget_and_stale_ones_are_dropped(self):
        self.ind.show(GRAY)
        older = self.model.on_event("started"); newer = self.model.on_event("stop_requested")
        self.ind.push(older); self.assertEqual(self.shown[-1:], [GRAY])                           # show(GRAY) only: the older update is stale
        self.ind.push(newer); self.assertEqual(self.shown[-1], GRAY)
        self.ind.push(self.model.on_event("started")); self.assertEqual(self.shown[-1], GREEN)
        done = self.model.on_event("finished", {"report": rep("ok")})                             # delayed gray (QTimer stub fires at once)
        self.ind.push(done); self.assertEqual(self.shown[-1], GRAY)
    def test_run_until_flash_and_close(self):
        ev = threading.Event(); ev.set(); self.ind.run_until(ev); self.ind.flash(RED, 2); self.ind.close()
        self.assertTrue(self.ind.visible); self.assertEqual(self.shown[-1], RED)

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
