"""Portable settings: every path is relative to the USB app root."""
import json, os, re
from pathlib import Path

APP_ROOT = Path(__file__).resolve().parent.parent

DEFAULTS = {
    "hotkey": "ctrl+alt+m",
    "emergency_stop_hotkey": "ctrl+alt+n",
    "quit_hotkey": "ctrl+alt+q",            # silent mode only: closes MUTHU AI completely (so you can eject the pendrive)
    "silent_dot": True,                     # silent mode: a small status dot in a screen corner (gray idle, green running, red problem)
    "dot_corner": "bottom-right",           # top-left | top-right | bottom-left | bottom-right
    "dot_size": 18,                         # pixels (6-64)
    "model_override": None,        # e.g. "qwen2.5-coder-3b-q4"
    "models_dir": "models",
    "logs_dir": "logs",
    "allowed_delete_dirs": ["workspace"],   # delete_file works ONLY inside these (relative to app root)
    "workspace_dir": "workspace",           # default place for relative paths (relative to app root)
    "home_folders": ["Desktop", "Documents", "Downloads"],   # permitted folders under the user's home
    "extra_permitted_dirs": [],             # extra absolute folders the user explicitly allows
    "blocked_extensions": [".exe", ".dll", ".bat", ".cmd", ".com", ".scr", ".msi", ".lnk",
                           ".vbs", ".vbe", ".reg", ".sys", ".ps1", ".jar",
                           ".js", ".jse", ".wsf", ".wsh", ".wsc", ".hta", ".pyw", ".url", ".scf", ".cpl",
                           ".pif", ".msc", ".psm1", ".psd1", ".ps1xml", ".appref-ms", ".desktop", ".command"],
    "confirm_script_files": True,           # ask before creating/changing script files (see script_extensions); refused in silent mode
    "script_extensions": [".py", ".sh", ".bash", ".zsh", ".rb", ".pl", ".php"],
    "typing_blocked_windows": ["command prompt", "cmd.exe", "powershell", "pwsh", "windows terminal", "terminal",
                               "konsole", "xterm", "alacritty", "kitty", "iterm", "tilix", "urxvt",
                               "consolewindowclass", "cascadia_hosting_window_class"],
    "max_file_bytes": 1000000,              # biggest file MUTHU AI will write/edit
    "max_read_bytes": 1000000,              # biggest file it will read
    "max_read_chars": 20000,                # read_file output is cut to this
    "max_search_results": 25,
    "backup_before_destructive": True,      # copy file to backups/ before delete/overwrite/replace
    "backup_dir": "backups",
    "backup_max_bytes": 5000000,
    "backup_keep": 100,                     # keep only the newest N backups in backup_dir
    "confirm_type_text": False,             # True = ask before every type_text
    "ocr_lang": "eng+tam",                  # screen languages: eng = English + Tanglish, tam = Tamil script (needs tam.traineddata)
    "capture_monitor": 0,                   # 0 = all screens, 1..n = one monitor
    "typing_backend": "auto",               # auto | pynput | pyautogui
    "typing_interval": 0.005,               # seconds per character
    "typing_start_delay": 0.6,              # lets you release the hotkey before typing starts
    "portable_allow_host_folders": False,   # launched from the USB: False = only the USB's workspace/ is usable
    "confirm_timeout_seconds": 60,          # UI: no answer in this time = DENY
    "ui_log_lines": 500,
    "service_confirm": "deny",              # hotkey mode: "deny" (safe until the Phase 8 UI) | "console"
    "auto_execute": True,
    "ai_backend": "auto",              # auto | server | python
    "ai_n_ctx": None,                  # None = pick from free RAM
    "ai_temperature": 0.1,
    "ai_max_tokens": 512,
    "ai_code_max_tokens": 1024,
    "plan_max_actions": 8,
    "ai_load_timeout": 180,
    "max_instruction_chars": 500,
    "max_instructions_per_scan": 5,
    "duplicate_window_seconds": None,   # None = remember for the whole session
}

# ---- validation: a typo in a SAFETY setting must never be silently ignored -------------------------
_ENUMS = {"dot_corner": {"top-left", "top-right", "bottom-left", "bottom-right"},
          "service_confirm": {"deny", "console"}, "typing_backend": {"auto", "pynput", "pyautogui"},
          "ai_backend": {"auto", "server", "python"}}
_OPTIONAL_TYPES = {"model_override": str, "ai_n_ctx": int, "duplicate_window_seconds": (int, float)}
_POSITIVE = {"max_file_bytes", "max_read_bytes", "max_read_chars", "max_search_results", "backup_max_bytes",
             "backup_keep", "confirm_timeout_seconds", "ui_log_lines", "ai_max_tokens", "ai_code_max_tokens",
             "plan_max_actions", "ai_load_timeout", "max_instruction_chars", "max_instructions_per_scan"}
LAST_WARNINGS = []

def _type_ok(value, expected):
    if expected is bool:
        return isinstance(value, bool)
    if expected in (int, float, (int, float)):
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    return isinstance(value, expected)

def check_user_settings(user):
    """Returns (errors, warnings) for a dict read from user_settings.json."""
    import difflib
    errors, warnings = [], []
    for key, value in user.items():
        if key not in DEFAULTS:
            hint = difflib.get_close_matches(key, DEFAULTS, n=1)
            warnings.append(f"Unknown setting '{key}' is ignored" + (f" (did you mean '{hint[0]}'?)" if hint else "."))
            continue
        default = DEFAULTS[key]
        expected = _OPTIONAL_TYPES.get(key) if default is None else type(default)
        if value is None and default is None:
            continue
        if not _type_ok(value, expected):
            names = " or ".join(t.__name__ for t in (expected if isinstance(expected, tuple) else (expected,)))
            errors.append(f"'{key}' must be {names}, not {type(value).__name__} ({value!r}).")
            continue
        if isinstance(default, list) and not all(isinstance(x, str) for x in value):
            errors.append(f"'{key}' must be a list of text values.")
        if key == "ocr_lang" and not re.fullmatch(r"[a-z_]+(\+[a-z_]+)*", value):
            errors.append(f"'ocr_lang' must look like 'eng' or 'eng+tam', not {value!r}.")
        if key in _ENUMS and value not in _ENUMS[key]:
            errors.append(f"'{key}' must be one of {sorted(_ENUMS[key])}, not {value!r}.")
        if key == "dot_size" and isinstance(value, int) and not 6 <= value <= 64:
            errors.append(f"'dot_size' must be between 6 and 64 pixels, not {value}.")
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            if value < 0 or (key in _POSITIVE and value == 0):
                errors.append(f"'{key}' must be {'greater than 0' if key in _POSITIVE else '0 or more'}, not {value}.")
    return errors, warnings

def load(path=None):
    path = Path(path) if path else APP_ROOT / "config" / "user_settings.json"
    cfg = dict(DEFAULTS)
    user = {}
    if path.exists():
        try:
            user = json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError) as e:
            raise ValueError(f"Bad settings file {path}: {e}")
        if not isinstance(user, dict):
            raise ValueError(f"Bad settings file {path}: the top level must be a JSON object {{ ... }}.")
        errors, warnings = check_user_settings(user)
        LAST_WARNINGS[:] = warnings
        if errors:
            raise ValueError(f"Bad settings in {path}:\n  " + "\n  ".join(errors))
        cfg.update(user)
    env_models = os.environ.get("MUTHU_AI_MODELS_DIR")       # set by the launcher that setup_usb.py writes
    if env_models and "models_dir" not in user:
        cfg["models_dir"] = env_models                       # absolute path: Path(root) / abs == abs
    portable = os.environ.get("MUTHU_PORTABLE") == "1" or os.environ.get("MUTHU_AI_PORTABLE") == "1"
    if portable and not cfg.get("portable_allow_host_folders"):
        cfg["home_folders"] = []           # never touch the host PC's Desktop/Documents/Downloads by default
    return cfg
