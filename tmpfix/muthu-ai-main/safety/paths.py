"""Path policy: the model's paths are untrusted. Every path is checked here BEFORE any file is touched.

Rules (fail-closed):
  * only inside permitted folders (workspace + Desktop/Documents/Downloads + user-added folders)
  * '..', UNC paths, drive tricks, ':' streams, Windows-illegal chars and reserved names rejected
  * symlinks are resolved first, so a link pointing outside a permitted folder is rejected
  * the app's own folder (code, config, models, logs, backups) is protected, except workspace/
  * secrets/system files (.ssh, .env, *.pem, autorun.inf ...) are protected from read AND write
  * writing programs/scripts (.exe, .bat, .ps1 ...) is blocked
  * delete works only inside allowed_delete_dirs, and only on real files (never symlinks/folders)
"""
import fnmatch, os, re
from dataclasses import dataclass
from pathlib import Path

class SafetyError(Exception):
    """A request was refused by the safety layer. .code is a short machine-readable reason."""
    def __init__(self, code, message):
        self.code = code
        super().__init__(message)

HOME_ALIASES = ("desktop", "documents", "downloads")

PROTECTED_NAMES = [
    ".ssh", ".gnupg", ".aws", ".kube", ".git", ".gitconfig", ".env", ".env.*", "*.pem", "*.key",
    "*.pfx", "*.p12", "*.kdbx", "id_rsa*", "id_ed25519*", "id_ecdsa*", "authorized_keys", "known_hosts",
    ".bashrc", ".bash_profile", ".bash_history", ".zshrc", ".profile", ".netrc", ".npmrc", ".pypirc",
    "autorun.inf", "desktop.ini", "ntuser.dat*", "pagefile.sys", "hiberfil.sys", "swapfile.sys",
    "$recycle.bin", "system volume information",
]

_SYSTEM_POSIX = ["/etc", "/bin", "/sbin", "/usr", "/boot", "/dev", "/proc", "/sys", "/lib", "/lib64",
                 "/root", "/System", "/Library"]
_SYSTEM_ENV = ["SystemRoot", "ProgramFiles", "ProgramFiles(x86)", "ProgramData"]

_RESERVED = {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)), *(f"lpt{i}" for i in range(1, 10))}
_BAD_CHARS = re.compile(r'[<>"|?*\x00-\x1f]')

def _norm(p):
    return os.path.normcase(os.path.normpath(str(p)))

def _inside(child, parent):
    c, p = _norm(child), _norm(parent)
    return c == p or c.startswith(p.rstrip(os.sep) + os.sep)

def _real(p):
    return Path(os.path.realpath(str(p)))

@dataclass
class ResolvedPath:
    raw: str            # what the model asked for
    real: Path          # final absolute path (symlinks resolved) - the only path that may be used
    root: Path          # permitted folder it lives in
    signature: tuple = None

class PathPolicy:
    def __init__(self, app_root, home=None, workspace_dir="workspace", home_folders=None,
                 extra_dirs=None, delete_dirs=None, blocked_extensions=None):
        self.app_root = _real(app_root)
        self.home = _real(home if home is not None else Path.home())
        self.workspace = _real(self._rel(workspace_dir))
        names = home_folders if home_folders is not None else ["Desktop", "Documents", "Downloads"]
        roots = [self.workspace]
        for n in names:
            roots.append(_real(self.home / n))
        for d in (extra_dirs or []):
            roots.append(_real(d))
        self.roots = []
        for r in roots:
            self._check_root(r)
            if not any(_norm(r) == _norm(x) for x in self.roots):
                self.roots.append(r)
        self.delete_roots = [_real(self._rel(d)) for d in (delete_dirs if delete_dirs is not None else ["workspace"])]
        self.blocked_ext = {e.lower() if e.startswith(".") else "." + e.lower() for e in (blocked_extensions or [])}
        self.system_dirs = [Path(p) for p in _SYSTEM_POSIX] + \
            [Path(os.environ[v]) for v in _SYSTEM_ENV if os.environ.get(v)]

    @classmethod
    def from_config(cls, cfg, app_root, home=None):
        return cls(app_root, home, cfg.get("workspace_dir", "workspace"), cfg.get("home_folders"),
                   cfg.get("extra_permitted_dirs"), cfg.get("allowed_delete_dirs"), cfg.get("blocked_extensions"))

    def _rel(self, p):
        p = Path(p)
        return p if p.is_absolute() else self.app_root / p

    def _check_root(self, r):
        if r.parent == r:
            raise ValueError(f"Permitted folder {r} is a drive/filesystem root - too broad.")
        if _norm(r) == _norm(self.home) or _inside(self.home, r):
            raise ValueError(f"Permitted folder {r} contains your whole home folder - too broad.")

    def ensure_workspace(self):
        self.workspace.mkdir(parents=True, exist_ok=True)

    # ---- lexical checks -------------------------------------------------
    @staticmethod
    def _lexical(raw):
        if not isinstance(raw, str) or not raw.strip():
            raise SafetyError("invalid", "Path is empty.")
        if raw.startswith(("\\\\", "//")):
            raise SafetyError("invalid", "Network/UNC paths are not allowed.")
        body = raw
        if re.match(r"^[A-Za-z]:[\\/]", raw):
            body = raw[2:]
        elif re.match(r"^[A-Za-z]:", raw):
            raise SafetyError("invalid", "Drive-relative paths (C:file) are not allowed.")
        if ":" in body:
            raise SafetyError("invalid", "':' is not allowed in a path (hidden streams).")
        if _BAD_CHARS.search(body):
            raise SafetyError("invalid", "Path has characters that are illegal on Windows/USB drives.")
        for seg in re.split(r"[\\/]", body):
            if seg == "..":
                raise SafetyError("invalid", "'..' is not allowed in a path.")
            if not seg or seg == ".":
                continue
            if len(seg) > 255:
                raise SafetyError("invalid", "A path part is too long.")
            if seg != seg.rstrip(" .") :
                raise SafetyError("invalid", "A path part ends with a space or dot.")
            if seg.split(".")[0].lower() in _RESERVED:
                raise SafetyError("invalid", f"'{seg}' is a reserved Windows device name.")

    def _to_absolute(self, raw):
        if raw.startswith(("~/", "~\\")) or raw == "~":
            return self.home / raw[2:]
        if re.match(r"^[A-Za-z]:[\\/]", raw) or raw.startswith(("/", "\\")):
            return Path(raw)
        parts = [s for s in re.split(r"[\\/]", raw) if s and s != "."]
        if not parts:
            raise SafetyError("invalid", "Path is empty.")
        first = parts[0].lower()
        if first in HOME_ALIASES:
            return self.home.joinpath(*parts)
        if first == self.workspace.name.lower():
            return self.workspace.joinpath(*parts[1:])
        return self.workspace.joinpath(*parts)

    # ---- the main check -------------------------------------------------
    def check(self, raw, op="read"):
        """op: read | write | delete. Returns ResolvedPath or raises SafetyError."""
        self._lexical(raw)
        lexical = self._to_absolute(raw)
        real = _real(lexical)
        root = next((r for r in self.roots if _inside(real, r)), None)
        if root is None:
            raise SafetyError("outside", "That location is outside the permitted folders.")
        for sd in self.system_dirs:
            if _inside(real, _real(sd)):
                raise SafetyError("protected", "System folders are protected.")
        if _inside(real, self.app_root) and not _inside(real, self.workspace):
            raise SafetyError("protected", "MUTHU AI's own files are protected.")
        if self.is_protected_name(real, root) or self.is_protected_name(lexical, root):
            raise SafetyError("protected", "That file or folder is protected (secrets/system).")
        if op in ("write", "delete") and real.suffix.lower() in self.blocked_ext:
            raise SafetyError("blocked_ext", f"Writing '{real.suffix}' files is blocked (programs/scripts).")
        if op == "delete":
            if not any(_inside(real, d) for d in self.delete_roots):
                raise SafetyError("delete_not_allowed", "Delete is only allowed inside the workspace folder.")
            if os.path.islink(str(lexical)):
                raise SafetyError("delete_not_allowed", "Deleting symlinks is not allowed.")
            if real.exists() and not real.is_file():
                raise SafetyError("delete_not_allowed", "Only single files can be deleted, not folders.")
        return ResolvedPath(raw, real, root, self.signature(real))

    def is_protected_name(self, path, root):
        try:
            rel = Path(os.path.relpath(str(path), str(root)))
        except ValueError:
            return True
        for seg in rel.parts:
            low = seg.lower()
            if any(fnmatch.fnmatch(low, pat) for pat in PROTECTED_NAMES):
                return True
        return False

    def is_protected_dir(self, path):
        """For directory walks: should this folder be skipped?"""
        real = _real(path)
        if _inside(real, self.app_root) and not _inside(real, self.workspace):
            return True
        return any(fnmatch.fnmatch(real.name.lower(), pat) for pat in PROTECTED_NAMES)

    @staticmethod
    def signature(real):
        """(size, mtime_ns) or None - used to detect a file changing while waiting for confirmation."""
        try:
            st = os.stat(str(real))
            return (st.st_size, st.st_mtime_ns)
        except OSError:
            return None
