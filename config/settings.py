"""Portable settings: every path is relative to the USB app root."""
import json, os
from pathlib import Path

APP_ROOT = Path(__file__).resolve().parent.parent

DEFAULTS = {
    "hotkey": "ctrl+alt+m",
    "emergency_stop_hotkey": "ctrl+alt+x",
    "delimiter_open": "<<<",
    "delimiter_close": ">>>",
    "model_override": None,        # e.g. "qwen2.5-coder-3b-q4"
    "models_dir": "models",
    "logs_dir": "logs",
    "allowed_delete_dirs": ["workspace"],   # delete_file works ONLY inside these (relative to app root)
    "workspace_dir": "workspace",           # default place for relative paths (relative to app root)
    "home_folders": ["Desktop", "Documents", "Downloads"],   # permitted folders under the user's home
    "extra_permitted_dirs": [],             # extra absolute folders the user explicitly allows
    "blocked_extensions": [".exe", ".dll", ".bat", ".cmd", ".com", ".scr", ".msi", ".lnk",
                           ".vbs", ".vbe", ".reg", ".sys", ".ps1", ".jar"],
    "max_file_bytes": 1000000,              # biggest file MUTHU AI will write/edit
    "max_read_bytes": 1000000,              # biggest file it will read
    "max_read_chars": 20000,                # read_file output is cut to this
    "max_search_results": 25,
    "backup_before_destructive": True,      # copy file to backups/ before delete/overwrite/replace
    "backup_dir": "backups",
    "backup_max_bytes": 5000000,
    "confirm_type_text": False,             # True = ask before every type_text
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

def load(path=None):
    path = Path(path) if path else APP_ROOT / "config" / "user_settings.json"
    cfg = dict(DEFAULTS)
    if path.exists():
        try:
            cfg.update(json.loads(path.read_text(encoding="utf-8")))
        except (json.JSONDecodeError, OSError) as e:
            raise ValueError(f"Bad settings file {path}: {e}")
    if os.environ.get("MUTHU_PORTABLE") == "1" and not cfg.get("portable_allow_host_folders"):
        cfg["home_folders"] = []           # never touch the host PC's Desktop/Documents/Downloads by default
    return cfg
