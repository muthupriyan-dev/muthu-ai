"""Runs a validated Plan with fixed tools only. Nothing here ever starts a program or a shell.

Order for every action: policy check -> (confirmation if destructive) -> re-check -> backup -> act -> log.
A plan stops at the first refusal / decline / error / emergency stop; the rest are marked 'skipped'.
"""
import os, shutil, tempfile, time, fnmatch
from dataclasses import dataclass, field
from pathlib import Path

from ai_engine.base import AIError, StopRequested
from safety import (PathPolicy, SafetyError, ConfirmRequest, deny_all, calculate, CalcError)

DEFAULTS = {
    "max_file_bytes": 1_000_000, "max_read_bytes": 1_000_000, "max_read_chars": 20000,
    "max_search_results": 25, "backup_before_destructive": True, "backup_dir": "backups",
    "backup_max_bytes": 5_000_000, "backup_keep": 100, "confirm_type_text": False, "auto_execute": True,
    "confirm_script_files": True, "script_extensions": [".py", ".sh", ".bash", ".zsh", ".rb", ".pl", ".php"],
}
_SEARCH_MAX_ENTRIES, _SEARCH_MAX_SECONDS = 50_000, 10.0

class ExecError(Exception):
    """An action could not be done (bad state, not a safety refusal)."""

class Declined(Exception):
    """The user said no."""

@dataclass
class ActionResult:
    action: dict
    status: str            # done | denied | declined | error | stopped | skipped
    message: str
    output: str = ""
    @property
    def ok(self):
        return self.status == "done"

@dataclass
class ExecutionReport:
    results: list = field(default_factory=list)
    @property
    def ok(self):
        return bool(self.results) and all(r.ok for r in self.results)
    def render(self, include_output=True):
        tag = {"done": "OK", "denied": "BLOCKED", "declined": "NO", "error": "FAILED",
               "stopped": "STOPPED", "skipped": "SKIPPED"}
        lines = []
        for r in self.results:
            lines.append(f"[{tag[r.status]}] {r.action['action']}: {r.message}")
            if r.output and include_output:
                lines.append(r.output)
        return "\n".join(lines) if lines else "(nothing to do)"

class ActionExecutor:
    def __init__(self, policy, cfg=None, confirm=None, typer=None, code_generator=None, audit=None):
        self.policy = policy
        self.cfg = {**DEFAULTS, **(cfg or {})}
        self.confirm = confirm or deny_all
        self.typer = typer
        self.code_generator = code_generator      # callable(language, task, cancel) -> str
        self.audit = audit
        self._handlers = {
            "create_file": self._create_file, "read_file": self._read_file, "search_file": self._search_file,
            "edit_file": self._edit_file, "delete_file": self._delete_file, "create_folder": self._create_folder,
            "type_text": self._type_text, "generate_code": self._generate_code, "calculate": self._calculate,
        }

    # ---------------------------------------------------------------- public
    def execute_plan(self, plan, cancel=None):
        actions = getattr(plan, "actions", plan)
        report = ExecutionReport()
        if not actions:
            return report
        if not self.cfg["auto_execute"]:
            lines = [f"{n}. {a['action']} {self._brief(a)}" for n, a in enumerate(actions, 1)]
            summary = getattr(plan, "summary", "") or "Run this plan?"
            if not self._ask(ConfirmRequest("plan", summary, lines)):
                for a in actions:
                    report.results.append(ActionResult(a, "declined", "Plan not approved."))
                return report
        stop = False
        for a in actions:
            if stop:
                report.results.append(ActionResult(a, "skipped", "Skipped because an earlier action did not finish."))
                continue
            res = self.execute_action(a, cancel)
            report.results.append(res)
            stop = not res.ok
        return report

    def execute_action(self, action, cancel=None):
        name = action.get("action")
        try:
            if cancel is not None and cancel.is_set():
                raise StopRequested("Stopped by user.")
            handler = self._handlers.get(name)
            if handler is None:
                raise SafetyError("unknown", f"Unknown action {str(name)[:40]!r}.")
            res = handler(action["args"], cancel)
            res.action = action
        except SafetyError as e:
            res = ActionResult(action, "denied", str(e))
        except Declined as e:
            res = ActionResult(action, "declined", str(e) or "You declined.")
        except StopRequested:
            res = ActionResult(action, "stopped", "Stopped by user.")
        except (ExecError, CalcError, AIError) as e:
            res = ActionResult(action, "error", str(e))
        except OSError as e:
            res = ActionResult(action, "error", f"File system error: {e.strerror or type(e).__name__}")
        except Exception as e:                       # never crash the app because of one action
            res = ActionResult(action, "error", f"Unexpected error ({type(e).__name__}).")
        if self.audit:
            self.audit.record(action, res.status, res.message)
        return res

    # ---------------------------------------------------------------- helpers
    def _ask(self, request):
        try:
            return bool(self.confirm(request))
        except Exception:
            return False                              # fail closed

    def _show(self, real):
        for base, label in ((self.policy.workspace, "workspace"), (self.policy.home, "~")):
            try:
                return f"{label}/" + Path(real).relative_to(base).as_posix()
            except ValueError:
                continue
        return str(real)

    @staticmethod
    def _brief(a):
        args = a["args"]
        for k in ("path", "name", "expression", "task"):
            if args.get(k):
                return str(args[k])[:80]
        return ""

    def _confirm_destructive(self, action, resolved, op, title, details):
        """Ask, then re-check that the target is still the same thing the user approved."""
        if not self._ask(ConfirmRequest("destructive", title, details, action)):
            raise Declined("You declined.")
        again = self.policy.check(resolved.raw, op)
        if again.real != resolved.real or again.signature != resolved.signature:
            raise ExecError("The file changed while waiting for confirmation. Nothing was done.")

    def _confirm_script(self, action, real):
        """Script files (.py .sh ...) can run programs when opened, so creating/changing one needs a yes (denied when nothing can ask)."""
        if not self.cfg["confirm_script_files"]:
            return
        if Path(real).suffix.lower() not in {e.lower() for e in self.cfg["script_extensions"]}:
            return
        if not self._ask(ConfirmRequest("destructive", f"Create/change script file {self._show(real)}",
                                        ["Script files can run programs when you open them."], action)):
            raise Declined("You declined.")

    def _backup(self, real):
        if not self.cfg["backup_before_destructive"] or not os.path.isfile(real):
            return None
        if os.path.getsize(real) > self.cfg["backup_max_bytes"]:
            return None
        folder = self.policy.app_root / self.cfg["backup_dir"]
        folder.mkdir(parents=True, exist_ok=True)
        dest = folder / f"{time.strftime('%Y%m%d-%H%M%S')}_{Path(real).name}"
        n = 1
        while dest.exists():
            dest = folder / f"{time.strftime('%Y%m%d-%H%M%S')}_{n}_{Path(real).name}"; n += 1
        shutil.copy2(real, dest)
        os.utime(dest, None)          # copy2 keeps the ORIGINAL mtime: without this a backup of an old file looks "oldest" and gets pruned at once
        self._prune_backups(folder)
        return dest

    def _prune_backups(self, folder):
        """Keep the USB from filling up: only the newest `backup_keep` backups stay."""
        try:
            files = sorted((f for f in Path(folder).iterdir() if f.is_file()), key=lambda f: (f.stat().st_mtime_ns, f.name))
            for old in files[: max(0, len(files) - int(self.cfg["backup_keep"]))]:
                old.unlink()
        except OSError:
            pass

    def _backup_note(self, dest):
        return f" Backup: {self._show(dest) if dest else 'none (disabled or file too large)'}."

    def _text_for_write(self, text):
        if "\x00" in text:
            raise ExecError("Content has binary characters; only text files are supported.")
        if len(text.encode("utf-8")) > self.cfg["max_file_bytes"]:
            raise ExecError("Content is too large to write.")
        return text

    @staticmethod
    def _atomic_write(real, text):
        real = Path(real)
        fd, tmp = tempfile.mkstemp(dir=str(real.parent), prefix=".muthu_", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="") as f:
                f.write(text)
            if os.name != "nt":                   # mkstemp makes 0600 files: keep the old mode (or a normal 0644 for new files)
                try:
                    shutil.copymode(real, tmp)
                except OSError:
                    os.chmod(tmp, 0o644)
            os.replace(tmp, real)
        except BaseException:
            try: os.unlink(tmp)
            except OSError: pass
            raise

    def _prepare_parent(self, resolved):
        if not resolved.root.exists():
            raise ExecError(f"The folder {self._show(resolved.root)} does not exist.")
        resolved.real.parent.mkdir(parents=True, exist_ok=True)

    def _read_text(self, real, limit):
        if not os.path.isfile(real):
            raise ExecError(f"{self._show(real)} does not exist or is not a file.")
        size = os.path.getsize(real)
        if size > limit:
            raise ExecError(f"File is too large ({size} bytes, limit {limit}).")
        data = Path(real).read_bytes()
        if b"\x00" in data[:4096]:
            raise ExecError("This is not a text file.")
        try:
            return data.decode("utf-8")
        except UnicodeDecodeError:
            raise ExecError("File is not valid UTF-8 text.")

    @staticmethod
    def _clean_typing(text):
        text = text.replace("\r\n", "\n").replace("\r", "\n")
        if any(ord(c) < 32 and c not in "\n\t" or ord(c) == 127 for c in text):
            raise SafetyError("invalid", "Text contains control characters and will not be typed.")
        return text

    # ---------------------------------------------------------------- actions
    def _create_file(self, a, cancel):
        content = self._text_for_write(a["content"])
        r = self.policy.check(a["path"], "write")
        if os.path.isdir(r.real):
            raise ExecError(f"{self._show(r.real)} is a folder.")
        backup, existed = None, os.path.exists(r.real)
        if existed:
            if not a["overwrite"]:
                raise ExecError(f"{self._show(r.real)} already exists (overwrite was not requested).")
            self._confirm_destructive({"action": "create_file", "args": a}, r, "write",
                                      f"Overwrite {self._show(r.real)}",
                                      [f"Existing file: {os.path.getsize(r.real)} bytes", f"New content: {len(content)} characters"])
            backup = self._backup(r.real)
        else:
            self._confirm_script({"action": "create_file", "args": a}, r.real)
        self._prepare_parent(r)
        self._atomic_write(r.real, content)
        return ActionResult(None, "done", f"Wrote {self._show(r.real)} ({len(content)} chars)." + (self._backup_note(backup) if existed else ""))

    def _read_file(self, a, cancel):
        r = self.policy.check(a["path"], "read")
        text = self._read_text(r.real, self.cfg["max_read_bytes"])
        cut = self.cfg["max_read_chars"]
        out = text if len(text) <= cut else text[:cut] + "\n[... cut ...]"
        return ActionResult(None, "done", f"Read {self._show(r.real)} ({len(text)} chars).", out)

    def _search_file(self, a, cancel):
        name = a["name"].strip()
        if not name or "/" in name or "\\" in name or ".." in name:
            raise SafetyError("invalid", "Search name must be a plain file name.")
        if a["directory"]:
            r = self.policy.check(a["directory"], "read")
            if not os.path.isdir(r.real):
                raise ExecError(f"{self._show(r.real)} is not a folder.")
            starts = [r.real]
        else:
            starts = [p for p in self.policy.roots if os.path.isdir(p)]
        pattern = name.lower()
        wild = any(c in pattern for c in "*?[")
        hit = lambda n: fnmatch.fnmatch(n.lower(), pattern) if wild else pattern in n.lower()
        found, seen, t0, limit = [], 0, time.monotonic(), self.cfg["max_search_results"]
        for start in starts:
            for dirpath, dirnames, filenames in os.walk(start, followlinks=False):
                if (cancel is not None and cancel.is_set()):
                    raise StopRequested("Stopped by user.")
                dirnames[:] = [d for d in dirnames if not self.policy.is_protected_dir(os.path.join(dirpath, d))]
                for fn in filenames:
                    seen += 1
                    if hit(fn):
                        full = os.path.join(dirpath, fn)
                        try:
                            self.policy.check(full, "read")
                        except SafetyError:
                            continue
                        found.append(self._show(full))
                        if len(found) >= limit:
                            break
                if len(found) >= limit or seen > _SEARCH_MAX_ENTRIES or time.monotonic() - t0 > _SEARCH_MAX_SECONDS:
                    break
            if len(found) >= limit or seen > _SEARCH_MAX_ENTRIES or time.monotonic() - t0 > _SEARCH_MAX_SECONDS:
                break
        if not found:
            return ActionResult(None, "done", f"No files matching '{name}' found.")
        more = " (more may exist)" if len(found) >= limit else ""
        return ActionResult(None, "done", f"Found {len(found)} file(s){more}.", "\n".join(found))

    def _edit_file(self, a, cancel):
        r = self.policy.check(a["path"], "write")
        text = self._read_text(r.real, self.cfg["max_file_bytes"])
        mode, content, backup = a["mode"], a["content"], None
        self._text_for_write(content)
        if mode == "replace":
            count = text.count(a["find"])
            if count == 0:
                raise ExecError("The text to replace was not found in the file.")
            new = text.replace(a["find"], content)
            self._text_for_write(new)
            self._confirm_destructive({"action": "edit_file", "args": a}, r, "write",
                                      f"Replace text in {self._show(r.real)}",
                                      [f"{count} occurrence(s) of the text will be replaced."])
            backup = self._backup(r.real)
            msg = f"Replaced {count} occurrence(s) in {self._show(r.real)}." + self._backup_note(backup)
        elif mode == "append":
            self._confirm_script({"action": "edit_file", "args": a}, r.real)
            new, msg = text + content, f"Appended to {self._show(r.real)}."
        else:
            self._confirm_script({"action": "edit_file", "args": a}, r.real)
            new, msg = content + text, f"Prepended to {self._show(r.real)}."
        self._text_for_write(new)
        self._atomic_write(r.real, new)
        return ActionResult(None, "done", msg)

    def _delete_file(self, a, cancel):
        r = self.policy.check(a["path"], "delete")
        if not os.path.isfile(r.real):
            raise ExecError(f"{self._show(r.real)} does not exist.")
        self._confirm_destructive({"action": "delete_file", "args": a}, r, "delete",
                                  f"Delete {self._show(r.real)}", [f"File size: {os.path.getsize(r.real)} bytes"])
        backup = self._backup(r.real)
        os.remove(r.real)
        return ActionResult(None, "done", f"Deleted {self._show(r.real)}." + self._backup_note(backup))

    def _create_folder(self, a, cancel):
        r = self.policy.check(a["path"], "write")
        if os.path.isdir(r.real):
            return ActionResult(None, "done", f"Folder {self._show(r.real)} already exists.")
        if os.path.exists(r.real):
            raise ExecError(f"{self._show(r.real)} exists and is a file.")
        if not r.root.exists():
            raise ExecError(f"The folder {self._show(r.root)} does not exist.")
        os.makedirs(r.real)
        return ActionResult(None, "done", f"Created folder {self._show(r.real)}.")

    def _type(self, text, cancel):
        text = self._clean_typing(text)
        if self.typer is None:
            raise ExecError("Typing at the cursor is not available yet (Phase 7).")
        if self.cfg["confirm_type_text"]:
            preview = text if len(text) <= 200 else text[:200] + "..."
            if not self._ask(ConfirmRequest("typing", f"Type {len(text)} characters at the cursor", [preview])):
                raise Declined("You declined.")
        self.typer.type_text(text, cancel)
        return text

    def _type_text(self, a, cancel):
        text = self._type(a["text"], cancel)
        return ActionResult(None, "done", f"Typed {len(text)} characters.")

    def _generate_code(self, a, cancel):
        if self.code_generator is None:
            raise ExecError("No AI model is available to write code.")
        to_file = a["output"] == "file"
        r = self.policy.check(a["path"], "write") if to_file else None       # refuse early, before the slow AI call
        code = self._text_for_write(self.code_generator(a["language"], a["task"], cancel))
        if not to_file:
            self._type(code, cancel)
            return ActionResult(None, "done", f"Typed {len(code)} characters of {a['language']} code.")
        if os.path.isdir(r.real):
            raise ExecError(f"{self._show(r.real)} is a folder.")
        r = self.policy.check(a["path"], "write")                            # fresh signature after the AI call
        backup, existed = None, os.path.exists(r.real)
        if existed:
            self._confirm_destructive({"action": "generate_code", "args": a}, r, "write",
                                      f"Overwrite {self._show(r.real)} with generated code",
                                      [f"Existing file: {os.path.getsize(r.real)} bytes", f"New code: {len(code)} characters"])
            backup = self._backup(r.real)
        else:
            self._confirm_script({"action": "generate_code", "args": a}, r.real)
        self._prepare_parent(r)
        self._atomic_write(r.real, code)
        return ActionResult(None, "done", f"Saved {a['language']} code to {self._show(r.real)} ({len(code)} chars)."
                            + (self._backup_note(backup) if existed else ""))

    def _calculate(self, a, cancel):
        return ActionResult(None, "done", f"{a['expression'].strip()} = {calculate(a['expression'])}")

def build_executor(cfg, app_root, confirm=None, typer=None, code_generator=None, home=None):
    """Convenience: wire policy + audit log from user settings."""
    from safety import AuditLog
    policy = PathPolicy.from_config(cfg, app_root, home)
    policy.ensure_workspace()
    audit = AuditLog(Path(app_root) / cfg.get("logs_dir", "logs") / "actions.jsonl")
    return ActionExecutor(policy, cfg, confirm, typer, code_generator, audit)
