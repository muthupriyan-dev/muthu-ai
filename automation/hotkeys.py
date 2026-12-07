"""Global hotkeys (pynput). Config format: "ctrl+alt+m". Needs a desktop session
(Linux: X11, not Wayland; macOS: Accessibility permission; Windows: same privilege level as the target window)."""
import os, re, threading

class HotkeyError(RuntimeError):
    pass

_MODS = {"ctrl": "<ctrl>", "control": "<ctrl>", "alt": "<alt>", "shift": "<shift>",
         "cmd": "<cmd>", "win": "<cmd>", "super": "<cmd>", "meta": "<cmd>"}
_NAMED = {"space", "enter", "tab", "esc", "backspace", "delete", "home", "end", "insert", "up", "down", "left", "right"}

def parse_hotkey(spec):
    """'ctrl+alt+m' -> '<ctrl>+<alt>+m'. Needs 1+ non-shift modifier and exactly one key."""
    if not isinstance(spec, str) or not spec.strip():
        raise HotkeyError("Hotkey is empty.")
    mods, keys = [], []
    for part in (p.strip().lower() for p in spec.split("+")):
        if part in _MODS:
            if _MODS[part] not in mods: mods.append(_MODS[part])
        elif re.fullmatch(r"[a-z0-9]", part) or part in _NAMED or re.fullmatch(r"f([1-9]|1[0-9]|2[0-4])", part):
            keys.append(part)
        else:
            raise HotkeyError(f"Unknown key '{part}' in hotkey '{spec}'.")
    if len(keys) != 1:
        raise HotkeyError(f"Hotkey '{spec}' needs exactly one normal key (like ctrl+alt+m).")
    if not [m for m in mods if m != "<shift>"]:
        raise HotkeyError(f"Hotkey '{spec}' needs ctrl, alt or win/cmd so normal typing cannot trigger it.")
    key = keys[0] if len(keys[0]) == 1 else f"<{keys[0]}>"
    order = ["<ctrl>", "<alt>", "<shift>", "<cmd>"]          # alt+ctrl+m and ctrl+alt+m are the SAME chord
    return "+".join(sorted(mods, key=order.index) + [key])

def _pynput_listener(mapping):
    try:
        from pynput import keyboard
    except Exception as e:
        raise HotkeyError(f"pynput is not available ({type(e).__name__}). pip install pynput; needs a desktop session.")
    if os.environ.get("XDG_SESSION_TYPE") == "wayland":
        raise HotkeyError("Wayland blocks global hotkeys. Log in with an X11 session.")
    return keyboard.GlobalHotKeys(mapping)

class HotkeyManager:
    def __init__(self, run_spec, stop_spec, on_run, on_stop, listener_factory=None, extra=None):
        self.run_combo, self.stop_combo = parse_hotkey(run_spec), parse_hotkey(stop_spec)
        if self.run_combo == self.stop_combo:
            raise HotkeyError("Run hotkey and emergency-stop hotkey must be different.")
        self.extra = {}
        for spec, callback in (extra or {}).items():       # e.g. the silent-mode quit key
            combo = parse_hotkey(spec)
            if combo in (self.run_combo, self.stop_combo) or combo in self.extra:
                raise HotkeyError(f"Hotkey '{spec}' is used twice. Every hotkey must be different.")
            self.extra[combo] = callback
        self.on_run, self.on_stop = on_run, on_stop
        self._factory = listener_factory or _pynput_listener
        self._listener = None

    def _run(self):
        threading.Thread(target=self.on_run, daemon=True, name="muthu-run").start()   # never block the key listener

    def start(self):
        self._listener = self._factory({self.run_combo: self._run, self.stop_combo: self.on_stop, **self.extra})
        try:
            self._listener.start()
        except Exception as e:
            raise HotkeyError(f"Could not start hotkey listener: {type(e).__name__}")

    def join(self):
        if self._listener: self._listener.join()

    def stop(self):
        if self._listener:
            self._listener.stop(); self._listener = None
