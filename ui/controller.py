"""UI logic without any Qt code (so it is testable anywhere): state, log, and the confirmation broker.

The executor asks for confirmation from a WORKER thread and must wait for an answer that only the UI thread can
give. ConfirmBroker is that bridge. Every failure path means DENY: no UI attached, UI crash, timeout, emergency stop.
All text shown in the UI may come from the screen or from the AI -> it is cleaned here and the Qt layer shows it
as plain text only (never rich text)."""
import itertools, re, threading, time
from collections import deque
from dataclasses import dataclass, field

_CTRL = re.compile(r"[\x00-\x1f\x7f]")

def safe_text(text, limit=300):
    """One line, no control characters, bounded length."""
    t = _CTRL.sub(" ", str(text).replace("\n", " \u23ce "))
    t = re.sub(r"\s+", " ", t).strip()
    return t if len(t) <= limit else t[: limit - 3] + "..."

@dataclass
class PendingConfirm:
    id: int
    kind: str
    title: str
    details: list
    timeout: float
    event: threading.Event = field(default_factory=threading.Event, repr=False)
    decision: bool = False

class ConfirmBroker:
    """Callable with the Phase 6 `confirm(request) -> bool` signature."""
    def __init__(self, timeout=60.0, cancel=None, poll=0.05):
        self.timeout, self.cancel, self.poll = float(timeout), cancel, poll
        self.on_request = None          # UI sets: fn(PendingConfirm)   - called on the worker thread
        self.on_cancel = None           # UI sets: fn(pending_id)        - timeout / emergency stop
        self._pending, self._ids, self._lock = {}, itertools.count(1), threading.Lock()

    def __call__(self, request):
        if self.on_request is None:
            return False
        p = PendingConfirm(next(self._ids), request.kind, safe_text(request.title, 200),
                           [safe_text(d) for d in list(request.details)[:10]], self.timeout)
        with self._lock:
            self._pending[p.id] = p
        try:
            try:
                self.on_request(p)
            except Exception:
                return False
            deadline = time.monotonic() + self.timeout
            while not p.event.wait(self.poll):
                if (self.cancel is not None and self.cancel.is_set()) or time.monotonic() > deadline:
                    p.decision = False
                    self._notify_cancel(p.id)
                    break
            return bool(p.decision)
        finally:
            with self._lock:
                self._pending.pop(p.id, None)

    def _notify_cancel(self, pid):
        if self.on_cancel:
            try: self.on_cancel(pid)
            except Exception: pass

    def answer(self, pid, allow):
        """Called by the UI. Returns False if that request is gone (already answered/timed out)."""
        with self._lock:
            p = self._pending.get(pid)
        if p is None or p.event.is_set():
            return False
        p.decision = bool(allow)
        p.event.set()
        return True

    @property
    def waiting(self):
        with self._lock:
            return len(self._pending)

STATE_TEXT = {"idle": "Ready", "scanning": "Scanning screen...", "planning": "Thinking...",
              "executing": "Working...", "waiting": "Waiting for your answer", "stopping": "Stopping..."}

class UiController:
    def __init__(self, pipeline, broker, lazy=None, hotkeys=None, cfg=None, typer_reason=""):
        self.pipeline, self.broker, self.lazy, self.hotkeys = pipeline, broker, lazy, hotkeys
        self.cfg, self.typer_reason = cfg or {}, typer_reason
        self.last_report = None
        self._state, self._resume = "idle", "idle"
        self._log = deque(maxlen=int(self.cfg.get("ui_log_lines", 500)))
        self._subs, self._lock = [], threading.Lock()
        pipeline.listeners.append(self._on_event)
        broker.on_cancel = lambda pid: (self._log_line("Confirmation cancelled (no answer / stopped) - denied."),
                                        self._emit("confirm_cancel", pid))

    # ---------------------------------------------------------------- subscriptions
    def subscribe(self, fn):
        self._subs.append(fn)
    def _emit(self, kind, payload=None):
        for fn in list(self._subs):
            try: fn(kind, payload)
            except Exception: pass                 # a broken UI never breaks a run

    # ---------------------------------------------------------------- state + log
    @property
    def state(self):
        return self._state
    @property
    def log_lines(self):
        with self._lock:
            return list(self._log)
    def _set_state(self, state):
        with self._lock:
            self._state = state
        self._emit("state", (state, STATE_TEXT.get(state, state)))
    def _log_line(self, text):
        line = f"{time.strftime('%H:%M:%S')}  {safe_text(text)}"
        with self._lock:
            self._log.append(line)
        self._emit("log", line)

    def _on_event(self, event, data):
        if event == "started":
            self._set_state("scanning")
        elif event == "scanned":
            self._log_line(f"Screen scanned: {data['found']} instruction(s), {data['new']} new.")
        elif event == "planning":
            self._set_state("planning"); self._log_line(f"Planning: {data['instruction']}")
        elif event == "executing":
            self._set_state("executing"); self._log_line(f"Running: {data.get('summary') or 'plan'}")
        elif event == "stop_requested":
            self._set_state("stopping"); self._log_line("Emergency stop pressed.")
        elif event == "finished":
            rep = data["report"]
            self.last_report = rep
            for line in rep.render().splitlines():
                self._log_line(line)
            self._set_state("idle")

    # ---------------------------------------------------------------- confirmations (UI side)
    def handle_confirm_request(self, pending):
        """Wire as broker.on_request (worker thread). Tells the UI to show the dialog."""
        self._resume = self._state
        self._set_state("waiting")
        self._log_line(f"Asking you: {pending.title}")
        self._emit("confirm", pending)
    def answer_confirm(self, pid, allow):
        ok = self.broker.answer(pid, allow)
        if ok:
            self._log_line("You allowed it." if allow else "You denied it.")
            if self._state == "waiting":
                self._set_state(self._resume if self._resume not in ("idle", "waiting") else "executing")
        return ok

    # ---------------------------------------------------------------- user actions
    def run_now(self):
        """Button press: run in the background. Returns False if already busy."""
        if self.pipeline.busy:
            self._log_line("Already working - wait or press Stop.")
            return False
        self.pipeline.run_async()
        return True
    def trigger(self):
        """Hotkey press (already on its own thread)."""
        rep = self.pipeline.run_once()
        if rep.status == "busy":
            self._log_line(rep.message)
        return rep
    def stop(self):
        self.pipeline.stop()
    def clear_remembered(self):
        self.pipeline.reset_history()
        self._log_line("Cleared remembered instructions: everything on screen counts as new again.")
    def start_hotkeys(self):
        """Returns None on success, or a readable problem (the UI still works with its buttons)."""
        if self.hotkeys is None:
            return "Hotkeys are not configured."
        try:
            self.hotkeys.start()
        except Exception as e:
            msg = f"Hotkeys unavailable: {e}"
            self._log_line(msg)
            return msg
        self._log_line(f"Hotkeys on: {self.cfg.get('hotkey')} = run, {self.cfg.get('emergency_stop_hotkey')} = stop.")
        return None
    def shutdown(self):
        self.pipeline.stop()
        if self.hotkeys:
            try: self.hotkeys.stop()
            except Exception: pass
        if self.lazy:
            try: self.lazy.unload()
            except Exception: pass

    def workspace_path(self):
        return self.pipeline.executor.policy.workspace

    def info(self):
        return {"hotkey": self.cfg.get("hotkey", ""), "stop_hotkey": self.cfg.get("emergency_stop_hotkey", ""),
                "typing": self.typer_reason, "model_loaded": bool(self.lazy and self.lazy.loaded)}

class LazyScanner:
    """Builds the OCR scanner on first use, so a missing Tesseract shows up in the log instead of blocking startup."""
    def __init__(self, app_root, monitor=0, lang="eng"):
        self.app_root, self.monitor, self.lang, self._scanner = app_root, monitor, lang, None
    def scan(self, image=None):
        if self._scanner is None:
            from screen_scanner.scanner import ScreenScanner
            self._scanner = ScreenScanner(self.app_root, monitor=self.monitor, lang=self.lang)
        return self._scanner.scan(image) if image is not None else self._scanner.scan()

def build_controller(cfg, app_root, system_report, scanner=None, typer=None, listener_factory=None):
    from automation.hotkeys import HotkeyManager
    from automation.service import build_pipeline
    broker = ConfirmBroker(cfg["confirm_timeout_seconds"])
    scanner = scanner or LazyScanner(app_root, cfg["capture_monitor"], cfg["ocr_lang"])
    pipeline, lazy, reason = build_pipeline(cfg, app_root, system_report, confirm=broker, typer=typer, scanner=scanner)
    broker.cancel = pipeline.cancel
    ctl = UiController(pipeline, broker, lazy, None, cfg, reason)
    broker.on_request = ctl.handle_confirm_request
    try:
        ctl.hotkeys = HotkeyManager(cfg["hotkey"], cfg["emergency_stop_hotkey"], on_run=ctl.trigger,
                                    on_stop=ctl.stop, listener_factory=listener_factory)
    except Exception as e:                           # bad hotkey text in settings: UI still opens
        ctl._log_line(f"Hotkeys not configured: {e}")
    return ctl
