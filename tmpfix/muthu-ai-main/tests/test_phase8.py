import threading, time, unittest
from types import SimpleNamespace
from action_planner.validator import validate_plan
from safety import ConfirmRequest
from config import settings
from ui.controller import ConfirmBroker, UiController, safe_text, build_controller, STATE_TEXT
from tests.helpers import MockEngine
from tests import test_phase7 as t7
from tests import fake_pyside

P, act, CREATE, FakeScanner = t7.P, t7.act, t7.CREATE, t7.FakeScanner
REQ = lambda **k: ConfirmRequest(k.pop("kind", "destructive"), k.pop("title", "Delete x"), k.pop("details", ["d"]))

class TestSafeText(unittest.TestCase):
    def test_clean(self):
        self.assertEqual(safe_text("a\x00b\x1b[31m\tc"), "a b [31m c")
        self.assertEqual(safe_text("l1\nl2"), "l1 \u23ce l2")
        self.assertEqual(len(safe_text("x" * 1000)), 300); self.assertTrue(safe_text("x" * 1000).endswith("..."))
        self.assertEqual(safe_text("<b>bold</b>"), "<b>bold</b>")        # kept literally; Qt layer shows plain text

class TestBroker(unittest.TestCase):
    def ask(self, broker, **kw):
        out = {}
        t = threading.Thread(target=lambda: out.update(r=broker(REQ(**kw))), daemon=True); t.start()
        return t, out
    def test_allow_and_deny(self):
        for answer in (True, False):
            b, got = ConfirmBroker(5), []
            b.on_request = lambda p: got.append(p)
            t, out = self.ask(b)
            for _ in range(100):
                if got: break
                time.sleep(0.01)
            self.assertEqual(b.waiting, 1); self.assertTrue(b.answer(got[0].id, answer)); t.join(2)
            self.assertEqual(out["r"], answer); self.assertEqual(b.waiting, 0)
            self.assertFalse(b.answer(got[0].id, True))                   # late/duplicate answers are ignored
    def test_no_ui_means_deny(self):
        self.assertFalse(ConfirmBroker(5)(REQ()))
    def test_handler_crash_means_deny(self):
        b = ConfirmBroker(5); b.on_request = lambda p: 1 / 0
        self.assertFalse(b(REQ())); self.assertEqual(b.waiting, 0)
    def test_timeout_means_deny_and_notifies(self):
        b, cancelled = ConfirmBroker(0.2), []
        b.on_request = lambda p: None; b.on_cancel = cancelled.append
        t0 = time.monotonic(); self.assertFalse(b(REQ())); self.assertLess(time.monotonic() - t0, 2)
        self.assertEqual(len(cancelled), 1)
    def test_emergency_stop_means_deny(self):
        ev = threading.Event(); b, cancelled = ConfirmBroker(30, ev), []
        b.on_request = lambda p: None; b.on_cancel = cancelled.append
        t, out = self.ask(b); time.sleep(0.1); ev.set(); t.join(2)
        self.assertEqual(out["r"], False); self.assertEqual(len(cancelled), 1)
    def test_request_text_is_cleaned(self):
        b, got = ConfirmBroker(5), []
        b.on_request = lambda p: (got.append(p), b.answer(p.id, False))
        b(REQ(title="Delete \x1b[31mfile\n" + "t" * 500, details=["<script>x</script>\nmore"] * 15))
        p = got[0]; self.assertNotIn("\x1b", p.title); self.assertNotIn("\n", p.title)
        self.assertLessEqual(len(p.title), 200); self.assertEqual(len(p.details), 10)
        self.assertEqual(p.timeout, 5)

class Base8(t7.Base7):
    def ctl_for(self, engine, scanner, timeout=5, typer=None):
        self.broker = ConfirmBroker(timeout)
        pipe = self.make(engine, scanner, typer, confirm=self.broker)
        self.broker.cancel = pipe.cancel
        self.ctl = UiController(pipe, self.broker, cfg=dict(settings.DEFAULTS))
        self.broker.on_request = self.ctl.handle_confirm_request
        self.seen, self.pending, self.got = [], [], threading.Event()
        def sub(kind, payload):
            self.seen.append(kind)
            if kind == "confirm": self.pending.append(payload); self.got.set()
        self.ctl.subscribe(sub)
        self.states = []
        self.ctl.subscribe(lambda k, p: self.states.append(p[0]) if k == "state" else None)
        return self.ctl
    def wait_for(self, cond, secs=3):
        for _ in range(int(secs / 0.01)):
            if cond(): return True
            time.sleep(0.01)
        return False

class TestController(Base8):
    def test_states_and_log_for_a_run(self):
        ctl = self.ctl_for(MockEngine(P(CREATE("a.txt", "hi"))), FakeScanner("<<< make a.txt >>>"))
        rep = ctl.pipeline.run_once()
        self.assertEqual(rep.status, "ok"); self.assertEqual(ctl.last_report, rep)
        self.assertEqual(self.states, ["scanning", "planning", "executing", "idle"]); self.assertEqual(ctl.state, "idle")
        text = "\n".join(ctl.log_lines); self.assertIn("Planning: make a.txt", text); self.assertIn("[OK]", text)
        self.assertTrue(all(s in STATE_TEXT for s in self.states))
    def test_run_now_busy(self):
        gate = threading.Event()
        ctl = self.ctl_for(MockEngine(P(CREATE("a.txt"))), FakeScanner("<<< make a.txt >>>", gate=gate))
        self.assertTrue(ctl.run_now()); self.assertTrue(self.wait_for(lambda: ctl.pipeline.busy))
        self.assertFalse(ctl.run_now()); self.assertIn("Already working", ctl.log_lines[-1])
        gate.set(); self.assertTrue(self.wait_for(lambda: not ctl.pipeline.busy))
    def test_trigger_busy_logs(self):
        gate = threading.Event()
        ctl = self.ctl_for(MockEngine(P(CREATE("a.txt"))), FakeScanner("<<< make a.txt >>>", gate=gate))
        ctl.run_now(); self.wait_for(lambda: ctl.pipeline.busy)
        self.assertEqual(ctl.trigger().status, "busy"); gate.set()
        self.wait_for(lambda: not ctl.pipeline.busy)
    def test_confirm_allow_deletes(self):
        (self.ws / "a.txt").write_text("x")
        ctl = self.ctl_for(MockEngine(P(act("delete_file", path="a.txt"))), FakeScanner("<<< delete a.txt >>>"))
        t = ctl.pipeline.run_async()
        self.assertTrue(self.got.wait(3)); self.assertEqual(ctl.state, "waiting")
        self.assertIn("a.txt", self.pending[0].title)
        self.assertTrue(ctl.answer_confirm(self.pending[0].id, True)); t.join(3)
        self.assertFalse((self.ws / "a.txt").exists()); self.assertEqual(ctl.state, "idle")
        self.assertIn("You allowed it.", "\n".join(ctl.log_lines))
    def test_confirm_deny_keeps_file_and_can_retry(self):
        (self.ws / "a.txt").write_text("x")
        eng = MockEngine(P(act("delete_file", path="a.txt")), P(act("delete_file", path="a.txt")))
        ctl = self.ctl_for(eng, FakeScanner("<<< delete a.txt >>>"))
        t = ctl.pipeline.run_async(); self.got.wait(3); ctl.answer_confirm(self.pending[0].id, False); t.join(3)
        self.assertTrue((self.ws / "a.txt").exists())
        self.assertEqual(ctl.last_report.items[0].execution.results[0].status, "declined")
        self.got.clear(); self.pending.clear()                              # declined = not remembered -> next press asks again
        t = ctl.pipeline.run_async(); self.assertTrue(self.got.wait(3))
        ctl.answer_confirm(self.pending[0].id, True); t.join(3)
        self.assertFalse((self.ws / "a.txt").exists()); self.assertEqual(ctl.last_report.status, "ok")
    def test_confirm_timeout_denies(self):
        (self.ws / "a.txt").write_text("x")
        ctl = self.ctl_for(MockEngine(P(act("delete_file", path="a.txt"))), FakeScanner("<<< delete a.txt >>>"), timeout=0.3)
        rep = ctl.pipeline.run_once()
        self.assertTrue((self.ws / "a.txt").exists()); self.assertEqual(rep.status, "failed")
        self.assertIn("confirm_cancel", self.seen); self.assertEqual(ctl.state, "idle")
    def test_emergency_stop_while_waiting(self):
        (self.ws / "a.txt").write_text("x")
        ctl = self.ctl_for(MockEngine(P(act("delete_file", path="a.txt"))), FakeScanner("<<< delete a.txt >>>"), timeout=30)
        t = ctl.pipeline.run_async(); self.assertTrue(self.got.wait(3))
        ctl.stop(); t.join(3)
        self.assertFalse(t.is_alive()); self.assertTrue((self.ws / "a.txt").exists())
        self.assertIn("confirm_cancel", self.seen); self.assertEqual(ctl.state, "idle")
        self.assertEqual(ctl.last_report.status, "stopped")
    def test_screen_text_is_sanitised_in_log(self):
        eng = MockEngine(P(CREATE("a.txt")))
        ctl = self.ctl_for(eng, FakeScanner("<<< make a.txt \x1b[31m <b>evil</b> >>>"))
        ctl.pipeline.run_once()
        self.assertFalse(any("\x1b" in l for l in ctl.log_lines))
    def test_clear_remembered(self):
        ctl = self.ctl_for(MockEngine(P(CREATE("a.txt")), P(CREATE("b.txt"))), FakeScanner("<<< make a >>>"))
        self.assertEqual(ctl.pipeline.run_once().status, "ok"); self.assertEqual(ctl.pipeline.run_once().status, "nothing")
        ctl.clear_remembered(); self.assertEqual(ctl.pipeline.run_once().status, "ok")
    def test_subscriber_errors_ignored(self):
        ctl = self.ctl_for(MockEngine(P(CREATE("a.txt"))), FakeScanner("<<< make a.txt >>>"))
        ctl.subscribe(lambda k, p: 1 / 0); self.assertEqual(ctl.pipeline.run_once().status, "ok")
    def test_hotkeys_problem_is_reported_not_raised(self):
        ctl = self.ctl_for(MockEngine(), FakeScanner("x"))
        self.assertIn("not configured", ctl.start_hotkeys())
        class Bad:
            def start(s): raise RuntimeError("Wayland blocks global hotkeys")
        ctl.hotkeys = Bad(); self.assertIn("Wayland", ctl.start_hotkeys()); self.assertIn("Wayland", ctl.log_lines[-1])
        ok = []; ctl.hotkeys = SimpleNamespace(start=lambda: ok.append(1), stop=lambda: ok.append(2))
        self.assertIsNone(ctl.start_hotkeys()); ctl.shutdown(); self.assertEqual(ok, [1, 2])
    def test_build_controller(self):
        rep = {"ram_available_gb": 4.0, "cpu_cores": 2}
        got = {}
        class L:
            def __init__(s, m): got["keys"] = sorted(m)
            def start(s): got["started"] = True
            def stop(s): pass
        cfg = {**settings.DEFAULTS, "typing_backend": "none"}
        ctl = build_controller(cfg, self.app, rep, scanner=FakeScanner("x"), listener_factory=L)
        self.assertIsNotNone(ctl.broker.on_request); self.assertIs(ctl.broker.cancel, ctl.pipeline.cancel)
        self.assertIsNone(ctl.start_hotkeys()); self.assertTrue(got["started"])
        self.assertTrue(str(ctl.workspace_path()).endswith("workspace"))
        bad = build_controller({**cfg, "hotkey": "m"}, self.app, rep, scanner=FakeScanner("x"))
        self.assertIsNone(bad.hotkeys); self.assertIn("Hotkeys not configured", bad.log_lines[-1])
    def test_lazy_scanner_error_goes_to_log_not_crash(self):
        from ui.controller import LazyScanner
        import screen_scanner.scanner as sc
        orig = sc.ScreenScanner
        sc.ScreenScanner = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("Tesseract not found"))
        try:
            ctl = self.ctl_for(MockEngine(), LazyScanner(self.app))
            rep = ctl.pipeline.run_once()
        finally:
            sc.ScreenScanner = orig
        self.assertEqual(rep.status, "error"); self.assertIn("Tesseract", "\n".join(ctl.log_lines))

class TestQtLayerSmoke(Base8):
    """Runs ui/qt_app.py against a fake PySide6: proves our wiring, not the real Qt API."""
    def setUp(self):
        super().setUp()
        self.restore = fake_pyside.install()
        import importlib
        self.qt = importlib.import_module("ui.qt_app")
        fake_pyside.QDialog.shown.clear(); fake_pyside.QDialog.exec_result = 1
        fake_pyside.QSystemTrayIcon.available = True
    def tearDown(self):
        self.restore(); super().tearDown()
    def window(self, **kw):
        ctl = self.ctl_for(MockEngine(P(act("delete_file", path="a.txt"))), FakeScanner("<<< delete a.txt >>>"), **kw)
        bridge = self.qt.Bridge()
        ctl.subscribe(lambda kind, payload: {"state": lambda: bridge.state.emit(*payload), "log": lambda: bridge.log.emit(payload),
                      "confirm": lambda: bridge.confirm.emit(payload), "confirm_cancel": lambda: bridge.confirm_cancel.emit(payload)}[kind]())
        return ctl, self.qt.MainWindow(ctl, bridge), bridge
    def test_status_and_log_follow_pipeline(self):
        (self.ws / "a.txt").write_text("x")
        ctl, win, _ = self.window(); fake_pyside.QDialog.exec_result = 1
        ctl.pipeline.run_once()
        self.assertEqual(win.status.text(), "Ready"); self.assertTrue(win.run_btn.enabled)
        self.assertTrue(any("Planning" in l for l in win.log.lines)); self.assertFalse((self.ws / "a.txt").exists())
    def test_dialog_allow_and_deny(self):
        for result, exists in ((1, False), (0, True)):
            (self.ws / "a.txt").write_text("x")
            ctl, win, _ = self.window(); fake_pyside.QDialog.exec_result = result
            ctl.pipeline.run_once(); self.assertEqual((self.ws / "a.txt").exists(), exists)
            (self.ws / "a.txt").unlink(missing_ok=True)
        dlg = fake_pyside.QDialog.shown[-1]; self.assertIsInstance(dlg, self.qt.ConfirmDialog)
        self.assertEqual(dlg.allow.text(), "Allow"); self.assertEqual(dlg.deny.text(), "Deny")
    def test_dialog_countdown_denies(self):
        dlg = self.qt.ConfirmDialog(SimpleNamespace(id=1, title="t", details=["d"], timeout=2))
        dlg._tick(); self.assertEqual(dlg.result, None); dlg._tick(); self.assertEqual(dlg.result, 0)
        self.assertIn("Deny", dlg.countdown.text())
    def test_cancel_closes_open_dialog_only_for_same_request(self):
        _, win, _ = self.window()
        win._dialog = self.qt.ConfirmDialog(SimpleNamespace(id=7, title="t", details=[], timeout=9))
        win.on_confirm_cancel(8); self.assertIsNone(win._dialog.result)
        win.on_confirm_cancel(7); self.assertEqual(win._dialog.result, 0)
    def test_close_behaviour_and_buttons(self):
        ctl, win, _ = self.window()
        app = self.qt.QApplication([]); win.setup_tray(app); self.assertIsNotNone(win.tray)
        ev = SimpleNamespace(ignored=False, accepted=False)
        ev.ignore = lambda: setattr(ev, "ignored", True); ev.accept = lambda: setattr(ev, "accepted", True)
        win.closeEvent(ev); self.assertTrue(ev.ignored and not ev.accepted)                 # tray: hide, keep running
        ctl2, win2, _ = self.window(); win2.closeEvent(ev2 := SimpleNamespace(ignore=lambda: None, accept=lambda: setattr(ev2, "a", 1)))
        self.assertEqual(ev2.a, 1)                                                          # no tray: really close
        win.quit_app(app); self.assertEqual(app.quit_calls, 1)
        win.stop_btn.clicked.emit(False); win.open_workspace()
        self.assertEqual(fake_pyside.QDesktopServices.opened[-1][0], "file")
    def test_run_ui_wires_everything(self):
        ctl, _, _ = self.window()
        ctl.hotkeys = SimpleNamespace(start=lambda: None, stop=lambda: None)
        self.assertEqual(self.qt.run_ui(ctl), 0)
        ctl.hotkeys = SimpleNamespace(start=lambda: (_ for _ in ()).throw(RuntimeError("no display")), stop=lambda: None)
        self.assertEqual(self.qt.run_ui(ctl), 0); self.assertEqual(len(fake_pyside.QMessageBox.shown), 1)

if __name__ == "__main__":
    unittest.main()
