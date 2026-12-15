"""Typing guard: a typed newline is Enter, so multi-line typing must never land in a shell.

foreground_info() asks the OS which window has the focus (Windows: ctypes; Linux X11: xdotool if installed;
macOS: osascript). If it cannot tell, the guard allows typing (it never blocks because of its own failure).
Patterns are matched (case-insensitive) against the window CLASS / application name anywhere, and against the
window TITLE only at its start, so a browser tab called "bash cheat sheet" is not blocked."""
import os, subprocess

def _windows_info():
    import ctypes
    u = ctypes.windll.user32
    hwnd = u.GetForegroundWindow()
    if not hwnd:
        return None
    cls, title = ctypes.create_unicode_buffer(256), ctypes.create_unicode_buffer(512)
    u.GetClassNameW(hwnd, cls, 256)
    u.GetWindowTextW(hwnd, title, 512)
    return cls.value, title.value

def _run(cmd, run):
    r = run(cmd, capture_output=True, text=True, timeout=2)
    return r.stdout.strip() if r.returncode == 0 else ""

def _linux_info(run=subprocess.run):
    cls = _run(["xdotool", "getactivewindow", "getwindowclassname"], run)
    title = _run(["xdotool", "getactivewindow", "getwindowname"], run)
    return (cls, title) if (cls or title) else None

def _mac_info(run=subprocess.run):
    app = _run(["osascript", "-e", 'tell application "System Events" to get name of first application process '
                                  'whose frontmost is true'], run)
    return (app, "") if app else None

def foreground_info(os_name=None, system=None):
    """(class_or_app_name, title) of the focused window, or None when unknown."""
    try:
        if (os_name or os.name) == "nt":
            return _windows_info()
        import platform
        return _mac_info() if (system or platform.system()) == "Darwin" else _linux_info()
    except Exception:
        return None

def is_blocked(info, patterns):
    if not info or not patterns:
        return None
    name, title = (info[0] or "").lower(), (info[1] or "").lower()
    if title.startswith("administrator:"):
        title = title[len("administrator:"):].strip()
    for pat in patterns:
        p = str(pat).strip().lower()
        if p and (p in name or title.startswith(p)):
            return info[0] or info[1]
    return None

def make_guard(patterns, getter=foreground_info):
    """Returns a callable -> name of the blocked focused window, or None. No patterns = no guard."""
    if not patterns:
        return None
    patterns = list(patterns)
    return lambda: is_blocked(getter(), patterns)
