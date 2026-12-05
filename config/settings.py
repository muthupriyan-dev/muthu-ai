"""Portable settings: every path is relative to the USB app root."""
import json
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
    "allowed_delete_dirs": ["workspace"],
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
    return cfg
