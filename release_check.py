"""Automated release gates. Run before you zip / upload / copy to the USB:   python release_check.py
Exit code 1 if any FAIL. WARN means "look at it". It cannot replace docs/RELEASE_CHECKLIST.md (real-PC steps)."""
import ast, re, subprocess, sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SKIP_DIRS = {".git", "tools", "models", "__pycache__", "node_modules"}
TEXT_EXT = {".py", ".md", ".json", ".txt", ".bat", ".cmd", ".sh", ".command", ".yml", ".yaml", ".cfg", ".ini", ".toml"}
REQUIRED_DOCS = ["README.md", "CHANGELOG.md", "docs/ARCHITECTURE.md", "docs/MODEL_SETUP.md", "docs/USB_SETUP.md",
                 "docs/USER_GUIDE.md", "docs/SETTINGS.md", "docs/SECURITY.md", "docs/TROUBLESHOOTING.md",
                 "docs/RELEASE_CHECKLIST.md"]
SECRET_PATTERNS = {
    "API key (sk-...)": r"\bsk-[A-Za-z0-9_-]{20,}",
    "GitHub token": r"\bgh[pousr]_[A-Za-z0-9]{30,}",
    "AWS key id": r"\bAKIA[0-9A-Z]{16}\b",
    "private key block": r"-----BEGIN [A-Z ]*PRIVATE KEY-----",
    "hard-coded password": r"(?i)\b(password|passwd|secret|api_key)\s*=\s*['\"][^'\"\s]{6,}['\"]",
}
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
EMAIL_OK = ("noreply.github.com", "example.com", "example.org", "example.net")

@dataclass
class Result:
    name: str
    status: str            # PASS | WARN | FAIL
    detail: str = ""

def files(root, exts=None):
    for p in sorted(Path(root).rglob("*")):
        if p.is_file() and not (set(p.relative_to(root).parts[:-1]) & SKIP_DIRS):
            if exts is None or p.suffix.lower() in exts:
                yield p

def rel(root, p):
    return p.relative_to(root).as_posix()

def check_no_bytecode(root):
    bad = [rel(root, p) for p in Path(root).rglob("*") if (p.suffix == ".pyc" or p.name == "__pycache__")
           and not (set(p.relative_to(root).parts) & {".git", "tools"})]
    return Result("no bytecode", "FAIL" if bad else "PASS", ", ".join(bad[:5]) if bad else "no __pycache__ / .pyc")

def check_no_user_data(root):
    root, bad = Path(root), []
    for folder in ("logs", "workspace"):
        d = root / folder
        bad += [rel(root, p) for p in d.rglob("*") if p.is_file() and p.name != ".gitkeep"] if d.is_dir() else []
    if (root / "backups").is_dir() and any((root / "backups").iterdir()):
        bad.append("backups/")
    if (root / "config" / "user_settings.json").exists():
        bad.append("config/user_settings.json")
    if bad:
        return Result("no personal data", "FAIL", "remove: " + ", ".join(bad[:6]))
    big = [d for d in ("models", "tools") if (root / d).is_dir() and any(p.name != ".gitkeep" for p in (root / d).iterdir())]
    if big:
        return Result("no personal data", "WARN", f"{', '.join(big)}/ contain files (fine for the USB itself, not for a git upload/zip)")
    return Result("no personal data", "PASS", "logs/, workspace/, backups/, user settings are clean")

def check_secrets(root):
    hits = []
    for p in files(root, TEXT_EXT):
        text = p.read_text(encoding="utf-8", errors="replace")
        for label, pat in SECRET_PATTERNS.items():
            if re.search(pat, text):
                hits.append(f"{rel(root, p)}: {label}")
    emails = []
    for p in files(root, TEXT_EXT):
        for m in EMAIL.findall(p.read_text(encoding="utf-8", errors="replace")):
            if not m.lower().endswith(EMAIL_OK):
                emails.append(f"{rel(root, p)}: {m}")
    if hits:
        return Result("secrets", "FAIL", "; ".join(hits[:4]))
    if emails:
        return Result("secrets", "WARN", "email address in repo: " + "; ".join(emails[:3]))
    return Result("secrets", "PASS", "no keys, tokens, passwords or emails found")

def check_line_endings(root):
    bad = []
    for p in files(root, {".bat", ".cmd", ".sh", ".command"}):
        b = p.read_bytes()
        crlf, lf = b.count(b"\r\n"), b.count(b"\n")
        if p.suffix in (".bat", ".cmd") and (crlf != lf or lf == 0):
            bad.append(f"{rel(root, p)} must be CRLF")
        if p.suffix in (".sh", ".command") and b"\r" in b:
            bad.append(f"{rel(root, p)} must be LF")
    return Result("launcher line endings", "FAIL" if bad else "PASS", "; ".join(bad) if bad else ".bat = CRLF, .sh/.command = LF")

def check_version(root):
    try:
        v = re.search(r'__version__\s*=\s*"([^"]+)"', (Path(root) / "core" / "version.py").read_text()).group(1)
        c = re.search(r"^## \[([^\]]+)\]", (Path(root) / "CHANGELOG.md").read_text(), re.M).group(1)
    except (OSError, AttributeError):
        return Result("version", "FAIL", "core/version.py or CHANGELOG.md missing / unreadable")
    return Result("version", "PASS" if v == c else "FAIL", f"code {v}, changelog {c}" + ("" if v == c else " - they differ"))

def check_docs(root):
    missing = [d for d in REQUIRED_DOCS if not (Path(root) / d).is_file()]
    return Result("docs", "FAIL" if missing else "PASS", "missing: " + ", ".join(missing) if missing else f"{len(REQUIRED_DOCS)} docs present")

def documented_keys(root):
    text = (Path(root) / "docs" / "SETTINGS.md").read_text(encoding="utf-8")
    return set(re.findall(r"^\|\s*([a-z_0-9]+)\s*\|", text, re.M)) - {"key"}

def check_settings_documented(root, keys=None):
    if keys is None:
        sys.path.insert(0, str(root))
        from config import settings
        keys = set(settings.DEFAULTS)
    try:
        doc = documented_keys(root)
    except OSError:
        return Result("settings documented", "FAIL", "docs/SETTINGS.md missing")
    undocumented, stale = sorted(set(keys) - doc), sorted(doc - set(keys))
    if undocumented or stale:
        return Result("settings documented", "FAIL", f"undocumented: {undocumented}; documented but not real: {stale}")
    return Result("settings documented", "PASS", f"all {len(keys)} settings documented")

_RUNTIME_310 = [(r"\bzip\([^)]*strict\s*=", "zip(strict=)"), (r"@dataclass\([^)]*(slots|kw_only)\s*=", "dataclass slots/kw_only"),
                (r"^\s*match\s+\S+.*:\s*$", "match statement")]
def check_python39(root):
    bad = []
    for p in files(root, {".py"}):
        src = p.read_text(encoding="utf-8")
        try:
            ast.parse(src, feature_version=(3, 9))
        except SyntaxError as e:
            bad.append(f"{rel(root, p)}:{e.lineno} needs newer Python")
        for pat, label in _RUNTIME_310:
            if p.name != "release_check.py" and re.search(pat, src, re.M):
                bad.append(f"{rel(root, p)}: {label}")
    return Result("python 3.9 syntax", "FAIL" if bad else "PASS",
                  "; ".join(bad[:4]) if bad else "no 3.10+ syntax found (grammar check only, not a full 3.9 test run)")

def check_tests(root, runner=subprocess.run):
    r = runner([sys.executable, "-m", "unittest", "discover", "-s", "tests", "-t", "."], cwd=str(root),
               capture_output=True, text=True, env={**__import__("os").environ, "PYTHONDONTWRITEBYTECODE": "1"})
    tail = (r.stderr or "").strip().splitlines()[-3:]
    ran = re.search(r"Ran (\d+) tests", r.stderr or "")
    return Result("unit tests", "PASS" if r.returncode == 0 else "FAIL",
                  (f"{ran.group(1)} tests OK" if r.returncode == 0 and ran else " | ".join(tail)))

CHECKS = {"bytecode": check_no_bytecode, "user_data": check_no_user_data, "secrets": check_secrets,
          "line_endings": check_line_endings, "version": check_version, "docs": check_docs,
          "settings": check_settings_documented, "python39": check_python39}

def run_all(root=ROOT, run_tests=True):
    results = [fn(root) for fn in CHECKS.values()]
    if run_tests:
        results.append(check_tests(root))
    return results

def main(argv=None):
    skip = "--skip-tests" in (argv if argv is not None else sys.argv[1:])
    results = run_all(ROOT, run_tests=not skip)
    for r in results:
        print(f"[{r.status}] {r.name:<24} {r.detail}")
    fails = [r for r in results if r.status == "FAIL"]
    print("\n" + ("RELEASE CHECK FAILED: " + ", ".join(r.name for r in fails) if fails else
                  "All automated gates passed. Now do docs/RELEASE_CHECKLIST.md part B on a real PC."))
    return 1 if fails else 0

if __name__ == "__main__":
    sys.exit(main())
