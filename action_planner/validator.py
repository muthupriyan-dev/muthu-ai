"""Strict structural validation of model output. The model is untrusted:
unknown tools/args, wrong types, oversize values and '..' paths are all rejected.
Semantic safety (permitted folders, protected files, confirmation) is Phase 6."""
import re
from dataclasses import dataclass, field
from .schema import TOOLS, MAX_LEN, DEFAULT_MAX_LEN, is_destructive

_EXPR = re.compile(r"^[0-9+\-*/().%\s]+$")

class PlanValidationError(ValueError):
    def __init__(self, errors):
        self.errors = list(errors)
        super().__init__("; ".join(self.errors))

@dataclass
class Plan:
    summary: str
    actions: list                 # [{"action": str, "args": dict, "destructive": bool}]
    raw: str = ""
    warnings: list = field(default_factory=list)

def _check_path(value):
    if not value.strip():
        return "path is empty"
    if "\x00" in value or "\n" in value or "\r" in value:
        return "path contains control characters"
    if any(seg == ".." for seg in re.split(r"[\\/]", value)):
        return "path contains '..'"
    return None

def _check_arg(name, typ, value):
    if typ == "str":
        if not isinstance(value, str):
            return f"'{name}' must be a string"
        if len(value) > MAX_LEN.get(name, DEFAULT_MAX_LEN):
            return f"'{name}' is too long"
        if name in ("path", "directory"):
            return _check_path(value)
        if name == "expression" and not _EXPR.match(value):
            return "'expression' may only contain digits, + - * / % ( ) . and spaces"
    elif typ == "bool":
        if not isinstance(value, bool):
            return f"'{name}' must be true or false"
    elif typ.startswith("enum:"):
        if value not in typ.split(":", 1)[1].split("|"):
            return f"'{name}' must be one of {typ.split(':', 1)[1]}"
    return None

def validate_plan(obj, max_actions=8):
    errors = []
    if not isinstance(obj, dict):
        raise PlanValidationError(["plan must be a JSON object"])
    actions_in = obj.get("actions")
    if not isinstance(actions_in, list):
        raise PlanValidationError(["'actions' must be a list"])
    summary = obj.get("summary", "")
    if not isinstance(summary, str):
        summary = ""
    if len(actions_in) > max_actions:
        raise PlanValidationError([f"too many actions ({len(actions_in)} > {max_actions})"])
    out = []
    for n, item in enumerate(actions_in, 1):
        where = f"action {n}"
        if not isinstance(item, dict) or set(item) - {"action", "args"}:
            errors.append(f"{where}: must be an object with only 'action' and 'args'"); continue
        name, args = item.get("action"), item.get("args", {})
        if name not in TOOLS:
            errors.append(f"{where}: unknown action {str(name)[:40]!r}"); continue
        if not isinstance(args, dict):
            errors.append(f"{where}: 'args' must be an object"); continue
        spec = TOOLS[name]["args"]
        extra = set(args) - set(spec)
        if extra:
            errors.append(f"{where} ({name}): unknown args {sorted(extra)}"); continue
        clean, bad = {}, False
        for arg, (typ, required, default) in spec.items():
            if arg in args and not (not required and args[arg] == ""):   # optional blank = use default
                err = _check_arg(arg, typ, args[arg])
                if err:
                    errors.append(f"{where} ({name}): {err}"); bad = True; break
                clean[arg] = args[arg]
            elif required:
                errors.append(f"{where} ({name}): missing '{arg}'"); bad = True; break
            else:
                clean[arg] = default
        if bad:
            continue
        if name == "edit_file" and clean["mode"] == "replace" and not clean["find"]:
            errors.append(f"{where} (edit_file): 'find' is required for replace"); continue
        if name == "generate_code" and clean["output"] == "file" and not clean["path"]:
            errors.append(f"{where} (generate_code): 'path' is required when output is file"); continue
        action = {"action": name, "args": clean}
        action["destructive"] = is_destructive(action)
        out.append(action)
    if errors:
        raise PlanValidationError(errors)
    return Plan(summary=summary.strip()[:300], actions=out)
