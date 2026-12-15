"""The status dot: a small round light in a corner of the screen (like the Auto-answer project), instead of beeps.

   gray  = idle / stopped (listening, nothing running)
   green = running (scanning, thinking, working)
   red   = a problem (failed, blocked, could not start)    stays red until the next run or the stop key

This file has NO Qt code (so it can be tested anywhere): the colour logic (DotModel), the corner maths, a do-nothing
indicator and a last-resort Windows message box. The real dot window is ui/dot_qt.py."""
import os, time
from dataclasses import dataclass

GRAY, GREEN, RED = "gray", "green", "red"
COLORS = {GRAY: "#8a8a8a", GREEN: "#2ea043", RED: "#d32f2f"}
CORNERS = ("top-left", "top-right", "bottom-left", "bottom-right")
MIN_GREEN_SECONDS = 0.8                 # a very fast run must still be visible as a green blink
FAIL_STATUSES = {"partial", "failed", "error"}

@dataclass(frozen=True)
class Update:
    color: str
    delay: float          # seconds to wait before showing it (keeps green visible long enough)
    token: int            # a newer update cancels older delayed ones

class DotModel:
    def __init__(self, min_green=MIN_GREEN_SECONDS, clock=time.monotonic):
        self.color, self.min_green, self._clock = GRAY, min_green, clock
        self._token, self._green_since = 0, None

    def _request(self, color, delay=0.0):
        self._token += 1
        return Update(color, max(0.0, delay), self._token)

    def on_event(self, event, data=None):
        """Pipeline event -> Update, or None when the dot does not change."""
        if event == "started":
            return self._request(GREEN)
        if event == "stop_requested":
            return self._request(GRAY)
        if event == "finished":
            if data["report"].status in FAIL_STATUSES:
                return self._request(RED)
            shown = (self._clock() - self._green_since) if self._green_since is not None else self.min_green
            return self._request(GRAY, self.min_green - shown)
        return None

    def commit(self, update):
        """Called when the update is really shown. False = a newer update replaced it, ignore it."""
        if update.token != self._token:
            return False
        self.color = update.color
        self._green_since = self._clock() if update.color == GREEN else None
        return True

def corner_position(corner, geometry, size, margin=6):
    """geometry = (x, y, width, height) of the usable screen area (taskbar excluded). Returns (x, y)."""
    x, y, w, h = geometry
    left, top = x + margin, y + margin
    right, bottom = x + w - size - margin, y + h - size - margin
    return {"top-left": (left, top), "top-right": (right, top),
            "bottom-left": (left, bottom), "bottom-right": (right, bottom)}[corner]

class NullIndicator:
    """No dot (turned off in settings, or PySide6 missing). Everything is still written to the log files."""
    visible = False
    def __init__(self, reason=""):
        self.reason, self.model = reason, None
    def show(self, color=GRAY): pass
    def push(self, update): pass
    def run_until(self, event): event.wait()
    def flash(self, color, seconds): pass
    def close(self): pass

def make_indicator(cfg):
    if not cfg.get("silent_dot", True):
        return NullIndicator("dot is turned off (silent_dot)")
    try:
        from ui.dot_qt import QtDotIndicator
        return QtDotIndicator(cfg.get("dot_corner", "bottom-right"), int(cfg.get("dot_size", 18)))
    except Exception as e:                       # PySide6 missing, no desktop session ...
        return NullIndicator(f"no dot: {type(e).__name__}")

def native_error_box(text, os_name=None, user32=None):
    """Last resort when there is no dot at all: a plain Windows message box, so a failed start is never invisible."""
    if (os_name or os.name) != "nt":
        return
    try:
        if user32 is None:
            import ctypes
            user32 = ctypes.windll.user32
        user32.MessageBoxW(0, str(text)[:600], "MUTHU AI", 0x10 | 0x40000)     # error icon, always on top
    except Exception:
        pass
