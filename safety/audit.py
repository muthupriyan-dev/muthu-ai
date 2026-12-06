"""Append-only action log (logs/actions.jsonl). File contents are never logged, only lengths.
Logging problems never stop an action."""
import json, time
from pathlib import Path

class AuditLog:
    def __init__(self, path, max_bytes=1_000_000):
        self.path, self.max_bytes = Path(path), max_bytes

    def record(self, action, status, message):
        try:
            args = {k: (f"<{len(v)} chars>" if k in ("content", "text", "find") and isinstance(v, str) else v)
                    for k, v in action.get("args", {}).items()}
            line = json.dumps({"time": time.strftime("%Y-%m-%d %H:%M:%S"), "action": action.get("action"),
                               "args": args, "status": status, "message": message[:300]}, ensure_ascii=False)
            self.path.parent.mkdir(parents=True, exist_ok=True)
            if self.path.exists() and self.path.stat().st_size > self.max_bytes:
                self.path.replace(self.path.with_suffix(".jsonl.1"))
            with open(self.path, "a", encoding="utf-8") as f:
                f.write(line + "\n")
        except Exception:
            pass
