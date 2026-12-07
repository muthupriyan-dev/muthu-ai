"""Silent mode: no window, no console. Start once (Start_MUTHU_AI_Silent.bat), then use the hotkeys:
   run hotkey = scan screen and run <<< instructions >>>     stop hotkey = stop the current work only
   quit hotkey = close MUTHU AI completely (needed before you can eject the pendrive)
Feedback = a small status dot in a screen corner (dot.py: gray idle, green running, red problem) + logs/silent.log + logs/last_result.txt.
Nothing can ask you a question in silent mode, so delete / overwrite / replace are REFUSED here."""
import os, sys, threading, time, traceback
from pathlib import Path
from types import SimpleNamespace

from .dot import DotModel, GRAY, RED, make_indicator, native_error_box
from .feedback import SilentFeedback
from .service import build_service
from .hotkeys import HotkeyError

MUTEX_NAME = "Local\\MUTHU_AI_SILENT"
ERROR_ALREADY_EXISTS = 183

class SilentLog:
    def __init__(self, path, max_bytes=1_000_000):
        self.path = Path(path)
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            if self.path.exists() and self.path.stat().st_size > max_bytes:
                self.path.replace(self.path.with_suffix(".log.1"))
        except OSError:
            pass
    def __call__(self, text):
        try:
            with open(self.path, "a", encoding="utf-8") as f:
                for line in str(text).splitlines() or [""]:
                    f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')}  {line}\n")
        except OSError:
            pass

class SingleInstance:
    """Only one silent MUTHU AI per user: two copies would both react to every hotkey press."""
    def __init__(self, lock_path, os_name=None, kernel32=None, get_last_error=None):
        self.lock_path, self.os_name = Path(lock_path), os_name or os.name
        self._k32, self._get_err, self._handle, self._fd = kernel32, get_last_error, None, None

    def acquire(self):
        return self._acquire_windows() if self.os_name == "nt" else self._acquire_posix()

    def _acquire_windows(self):
        k32, get_err = self._k32, self._get_err
        if k32 is None:
            import ctypes
            k32, get_err = ctypes.WinDLL("kernel32", use_last_error=True), ctypes.get_last_error
        handle = k32.CreateMutexW(None, False, MUTEX_NAME)
        if not handle:
            return True                       # cannot tell: better to start than to lock the user out
        if get_err() == ERROR_ALREADY_EXISTS:
            k32.CloseHandle(handle)
            return False
        self._handle = handle
        return True

    def _acquire_posix(self):
        import fcntl
        self.lock_path.parent.mkdir(parents=True, exist_ok=True)
        fd = open(self.lock_path, "w")
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            fd.close()
            return False
        self._fd = fd
        return True

    def release(self):
        if self._handle is not None and self._k32 is not None:
            self._k32.CloseHandle(self._handle)
        elif self._handle is not None:
            import ctypes
            ctypes.WinDLL("kernel32").CloseHandle(self._handle)
        if self._fd is not None:
            self._fd.close()
        self._handle = self._fd = None

def run_silent(cfg, app_root, system_report, listener_factory=None, scanner=None, typer=None, engine_factory=None,
               indicator=None, readiness_fn=None, redirect_output=True, quit_event=None, instance=None, error_box=None):
    """Returns an exit code: 0 closed normally, 2 could not start, 3 already running."""
    app_root = Path(app_root)
    logs = app_root / cfg.get("logs_dir", "logs")
    log = SilentLog(logs / "silent.log")
    if redirect_output:
        try:
            stream = open(logs / "silent.log", "a", encoding="utf-8", buffering=1)
            sys.stdout = sys.stderr = stream
        except OSError:
            pass
    indicator = indicator or make_indicator(cfg)
    if getattr(indicator, "reason", ""):
        log(f"status dot unavailable: {indicator.reason}")
    model = DotModel()
    if hasattr(indicator, "model"):
        indicator.model = model
    instance = instance or SingleInstance(logs / "silent.lock")
    quit_event = quit_event or threading.Event()
    pid_file = logs / "silent.pid"
    show_error = error_box or native_error_box

    def fail(text, seconds=10):
        """Red dot for a few seconds; with no dot at all (Windows) a plain message box, so a failed start is never invisible."""
        log(text)
        indicator.flash(RED, seconds)
        if not indicator.visible:
            show_error(text)

    service, started = None, False
    try:
        if not instance.acquire():
            fail("MUTHU AI is already running (only one copy at a time). Use the quit hotkey or Stop_MUTHU_AI.bat first.", 3)
            return 3
        try:
            from core import launcher
            checks = (readiness_fn or (lambda: launcher.readiness(app_root, cfg)))()
            bad = launcher.blockers(checks, "silent", extra=("pyside6",) if cfg.get("silent_dot", True) else ())
            if bad:
                lines = ["Cannot start. Missing:"] + [f"  - {c.name}: {c.detail}  | fix: {c.fix}" for c in bad]
                fail("\n".join(lines))
                return 2
            feedback = SilentFeedback(log, logs / "last_result.txt", model, indicator)
            holder = {}
            def on_run():
                try:
                    rep = holder["pipeline"].run_once()
                    if rep.status == "busy":
                        log(rep.message)          # the dot is already green: the earlier run is still going
                except Exception as e:           # never let a hotkey thread die without a trace
                    log(f"run failed: {type(e).__name__}")
                    indicator.push(model.on_event("finished", {"report": SimpleNamespace(status="error")}))
            service, reason = build_service(cfg, app_root, system_report, listener_factory=listener_factory,
                                            listeners=[feedback], on_run=on_run, console=False,
                                            extra_hotkeys={cfg["quit_hotkey"]: quit_event.set},
                                            scanner=scanner, typer=typer, engine_factory=engine_factory)
            holder["pipeline"] = service.pipeline
            service.start()
            started = True
        except HotkeyError as e:
            fail(f"Hotkeys could not start: {e}")
            return 2
        except Exception as e:
            fail(f"Could not start: {type(e).__name__}: {e}")
            log(traceback.format_exc(limit=3))
            return 2
        try:
            pid_file.write_text(str(os.getpid()))
        except OSError:
            pass
        indicator.show(GRAY)
        log(f"MUTHU AI ready (silent). typing={reason}. run={cfg['hotkey']} stop={cfg['emergency_stop_hotkey']} quit={cfg['quit_hotkey']}")
        indicator.run_until(quit_event)            # the dot lives until the quit hotkey is pressed
        return 0
    finally:
        if started:
            try: service.stop()
            except Exception: pass
            log("MUTHU AI closed.")
        try: pid_file.unlink()
        except OSError: pass
        instance.release()
        try: indicator.close()
        except Exception: pass
