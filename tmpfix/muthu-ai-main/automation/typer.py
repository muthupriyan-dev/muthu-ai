"""Types text at the cursor. Backends are imported lazily so the rest of the app works without them.
pynput types any Unicode (Tamil too); PyAutoGUI only does ASCII, so it is the fallback."""
import time
from action_executor.executor import ExecError
from ai_engine.base import StopRequested
from .window_guard import make_guard

class TypingError(ExecError):
    pass

class _BaseTyper:
    def __init__(self, interval=0.005, start_delay=0.6, sleep=time.sleep, chunk=16, guard=None):
        self.interval, self.start_delay, self._sleep, self.chunk = interval, start_delay, sleep, chunk
        self.guard = guard                            # callable -> name of a blocked (terminal-like) focused window, or None

    def _check(self, cancel):
        if cancel is not None and cancel.is_set():
            raise StopRequested("Stopped by user.")

    def type_text(self, text, cancel=None):
        self._check(cancel)
        if self.start_delay:
            self._sleep(self.start_delay)             # user must release ctrl+alt first
        if self.guard is not None and "\n" in text:    # a typed newline is Enter: never into a shell
            blocked = self.guard()
            if blocked:
                raise TypingError(f"Multi-line typing refused: a terminal-like window is focused ({blocked}). "
                                  "Click the editor you want to type into, or change typing_blocked_windows.")
        for i in range(0, len(text), self.chunk):
            self._check(cancel)
            part = text[i:i + self.chunk]
            try:
                self._send(part)
            except TypingError:
                raise
            except Exception as e:
                raise TypingError(f"Typing failed ({type(e).__name__}). Is the target window focused?")
            if self.interval:
                self._sleep(self.interval * len(part))

class PynputTyper(_BaseTyper):
    def __init__(self, controller=None, **kw):
        super().__init__(**kw)
        if controller is None:
            from pynput.keyboard import Controller
            controller = Controller()
        self.controller = controller
    def _send(self, part):
        self.controller.type(part)               # '\n' = Enter, '\t' = Tab

class PyAutoGuiTyper(_BaseTyper):
    def __init__(self, module=None, **kw):
        super().__init__(**kw)
        if module is None:
            import pyautogui as module
        self.pg = module
    def _send(self, part):
        if not part.isascii():
            raise TypingError("PyAutoGUI cannot type non-ASCII text (e.g. Tamil). Install pynput: pip install pynput")
        self.pg.write(part, interval=0)

def create_typer(cfg):
    """Returns (typer_or_None, reason). Never raises."""
    kw = {"interval": cfg.get("typing_interval", 0.005), "start_delay": cfg.get("typing_start_delay", 0.6),
          "guard": make_guard(cfg.get("typing_blocked_windows"))}
    mode, errors = cfg.get("typing_backend", "auto"), []
    for name, cls in (("pynput", PynputTyper), ("pyautogui", PyAutoGuiTyper)):
        if mode in ("auto", name):
            try:
                return cls(**kw), name
            except Exception as e:
                errors.append(f"{name}: {type(e).__name__}")
    return None, "no typing backend (" + ", ".join(errors) + "). pip install pynput; Linux needs an X11 session."
