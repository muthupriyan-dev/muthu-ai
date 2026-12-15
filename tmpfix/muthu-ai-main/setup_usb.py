#!/usr/bin/env python3
"""MUTHU AI - USB portable builder (Phase 13, v0.13.0).

Run this ONCE on a laptop that has internet. It builds a fully portable
copy of MUTHU AI on a pendrive:

    <USB>\\Start_MUTHU_AI_Silent.bat      <- double-click this on any Windows PC
    <USB>\\Check_USB.bat                  <- self-check, writes verify_report.txt
    <USB>\\MUTHU_AI\\app\\                  project code
    <USB>\\MUTHU_AI\\runtime\\python\\      portable (embeddable) Python + packages
    <USB>\\MUTHU_AI\\runtime\\tesseract\\   portable Tesseract + eng/tam data
    <USB>\\MUTHU_AI\\runtime\\llama\\       llama.cpp (llama-server.exe, CPU build)
    <USB>\\MUTHU_AI\\models\\               *.gguf model

Only standard-library Python is used here, so nothing needs to be pip
installed on the laptop to run this script.

Usage:
    python setup_usb.py                 (auto-detect pendrive, ask questions)
    python setup_usb.py --target E:\\    (choose drive yourself)
    python setup_usb.py --app-only      (only refresh project code later)
    python setup_usb.py --verify        (check an already-built pendrive)
    python setup_usb.py --dry-run       (show the plan, write nothing)

It never formats or deletes anything. It only writes inside
<USB>\\MUTHU_AI and the two .bat files in the drive root.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, List, Optional, Tuple

VERSION = "0.13.0"

# ---------------------------------------------------------------- sources
PY_EMBED_VERSION = "3.11.9"
PY_EMBED_URL = (
    f"https://www.python.org/ftp/python/{PY_EMBED_VERSION}/"
    f"python-{PY_EMBED_VERSION}-embed-amd64.zip"
)
GET_PIP_URL = "https://bootstrap.pypa.io/get-pip.py"
LLAMA_API = "https://api.github.com/repos/ggml-org/llama.cpp/releases/latest"
TESS_API = "https://api.github.com/repos/UB-Mannheim/tesseract/releases/latest"
TESSDATA_BASE = "https://github.com/tesseract-ocr/tessdata_fast/raw/main/"
VCREDIST_URL = "https://aka.ms/vs/17/release/vc_redist.x64.exe"

MODELS = {
    "1": (
        "Qwen2.5-1.5B-Instruct Q4_K_M (~1.1 GB) - fast, works on 4 GB RAM PCs",
        "qwen2.5-1.5b-instruct-q4_k_m.gguf",
        "https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF/resolve/main/"
        "qwen2.5-1.5b-instruct-q4_k_m.gguf",
    ),
    "2": (
        "Qwen2.5-3B-Instruct Q4_K_M (~2.1 GB) - smarter, wants 8 GB RAM PCs",
        "qwen2.5-3b-instruct-q4_k_m.gguf",
        "https://huggingface.co/Qwen/Qwen2.5-3B-Instruct-GGUF/resolve/main/"
        "qwen2.5-3b-instruct-q4_k_m.gguf",
    ),
}

APP_IGNORE = (
    ".git", ".github", ".venv", "venv", "env", "__pycache__", "*.pyc",
    "usb_downloads", "*.gguf", "*.part", "MUTHU_AI_phase*.zip",
    "node_modules", ".pytest_cache", "*.log",
)
UA = "MUTHU-AI-usb-setup/" + VERSION
MIN_FREE_GB = 5.0

DRY = False


# ---------------------------------------------------------------- output
def info(msg: str) -> None:
    print(f"[..] {msg}", flush=True)


def ok(msg: str) -> None:
    print(f"[OK] {msg}", flush=True)


def warn(msg: str) -> None:
    print(f"[!!] {msg}", flush=True)


def head(msg: str) -> None:
    print("\n" + "=" * 64 + f"\n {msg}\n" + "=" * 64, flush=True)


class StepError(Exception):
    """A step failed; message is a human-friendly explanation + fix."""


# ---------------------------------------------------------------- context
@dataclass
class Ctx:
    project: Path
    target: Path
    cache: Path
    args: argparse.Namespace
    mroot: Path = field(init=False)
    rt: Path = field(init=False)
    app: Path = field(init=False)
    models: Path = field(init=False)

    def __post_init__(self) -> None:
        self.mroot = self.target / "MUTHU_AI"
        self.rt = self.mroot / "runtime"
        self.app = self.mroot / "app"
        self.models = self.mroot / "models"

    @property
    def py(self) -> Path:
        return self.rt / "python" / "python.exe"


# ---------------------------------------------------------------- download
def _fmt_mb(n: float) -> str:
    return f"{n / 1048576:.1f} MB"


# Fill in after a download you trust (see <cache>/sha256.txt) to make later builds refuse a changed file.
KNOWN_SHA256: dict = {}


def _sha256(path: Path) -> str:
    import hashlib
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _check_hash(dest: Path, label: str) -> None:
    """Print + record the SHA-256; with a KNOWN_SHA256 entry a different file is deleted and refused."""
    digest = _sha256(dest)
    info(f"{label}: sha256 {digest}")
    try:
        with open(dest.parent / "sha256.txt", "a", encoding="utf-8") as f:
            f.write(f"{digest}  {dest.name}\n")
    except OSError:
        pass
    want = KNOWN_SHA256.get(dest.name)
    if want and want.lower() != digest:
        dest.unlink()
        raise StepError(f"{label}: SHA-256 does not match the expected value - the file was deleted. "
                        f"Expected {want}, got {digest}.")


def download(url: str, dest: Path, label: str, retries: int = 3) -> Path:
    """download_raw() + a SHA-256 check/record."""
    got = download_raw(url, dest, label, retries)
    _check_hash(got, label)
    return got


def download_raw(url: str, dest: Path, label: str, retries: int = 3) -> Path:
    """Download with resume + retries. Reuses a file already in the cache."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    if dest.exists() and dest.stat().st_size > 0:
        info(f"{label}: using cached file {dest.name}")
        return dest
    last_err: Optional[Exception] = None
    for attempt in range(1, retries + 1):
        try:
            have = part.stat().st_size if part.exists() else 0
            headers = {"User-Agent": UA}
            if have:
                headers["Range"] = f"bytes={have}-"
            info(f"{label}: downloading (try {attempt}/{retries})")
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=60) as r:
                status = getattr(r, "status", None) or 200
                if have and status == 206:
                    mode = "ab"
                else:
                    mode, have = "wb", 0
                total = int(r.headers.get("Content-Length") or 0) + have
                done, last_print = have, 0.0
                with open(part, mode) as f:
                    while True:
                        chunk = r.read(1 << 20)
                        if not chunk:
                            break
                        f.write(chunk)
                        done += len(chunk)
                        now = time.time()
                        if now - last_print > 1.5:
                            last_print = now
                            pct = f" {done * 100 // total}%" if total else ""
                            print(f"     {_fmt_mb(done)}{pct}", end="\r", flush=True)
            print(" " * 40, end="\r")
            part.replace(dest)
            ok(f"{label}: downloaded ({_fmt_mb(dest.stat().st_size)})")
            return dest
        except urllib.error.HTTPError as e:
            last_err = e
            if e.code == 416 and part.exists():  # already complete
                part.replace(dest)
                return dest
        except Exception as e:  # network drop, DNS, timeout ...
            last_err = e
        time.sleep(2 * attempt)
    raise StepError(
        f"{label}: download failed ({last_err}).\n"
        f"     Fix: open this link in your browser, save the file as\n"
        f"       {dest}\n"
        f"     then run setup_usb.py again (it will use that file).\n"
        f"     Link: {url}"
    )


def github_asset(api_url: str, pick: Callable[[str], bool], label: str) -> Tuple[str, str]:
    req = urllib.request.Request(
        api_url, headers={"User-Agent": UA, "Accept": "application/vnd.github+json"}
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            data = json.load(r)
    except Exception as e:
        raise StepError(f"{label}: could not read GitHub release info ({e}). Check internet.")
    for a in data.get("assets", []):
        if pick(a["name"]):
            return a["name"], a["browser_download_url"]
    raise StepError(f"{label}: matching file not found in latest release {data.get('tag_name')}.")


# ---------------------------------------------------------------- helpers
def extract_zip(zpath: Path, dest: Path) -> None:
    dest.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zpath) as z:
        root = dest.resolve()
        for m in z.namelist():  # zip-slip guard
            if not (dest / m).resolve().is_relative_to(root):
                raise StepError(f"unsafe path inside zip: {m}")
        z.extractall(dest)


def flatten_single_subdir(folder: Path, must_contain: str) -> None:
    """If `must_contain` is not in folder but is in one sub-folder, hoist it."""
    if (folder / must_contain).exists():
        return
    for sub in folder.iterdir():
        if sub.is_dir() and (sub / must_contain).exists():
            for item in list(sub.iterdir()):
                shutil.move(str(item), str(folder / item.name))
            sub.rmdir()
            return


def patch_pth(pydir: Path) -> Path:
    """Enable site-packages + project dir for the embeddable Python."""
    pths = sorted(pydir.glob("python*._pth"))
    if not pths:
        raise StepError("embeddable Python: ._pth file not found")
    pth = pths[0]
    zip_name = next(pydir.glob("python*.zip"), None)
    lines = [zip_name.name if zip_name else "python311.zip", ".",
             r"Lib\site-packages", r"..\..\app", "import site"]
    pth.write_text("\r\n".join(lines) + "\r\n", encoding="ascii")
    return pth


def requirement_names(req_file: Path) -> List[str]:
    names = []
    if not req_file.exists():
        return names
    for raw in req_file.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line or line.startswith("-"):
            continue
        m = re.match(r"[A-Za-z0-9_.\-]+", line)
        if m:
            names.append(m.group(0))
    return names


def run(cmd: List[str], **kw) -> int:
    info("run: " + " ".join(str(c) for c in cmd))
    return subprocess.run([str(c) for c in cmd], **kw).returncode


def normalize_target(text: str) -> Path:
    t = text.strip().strip('"')
    if re.fullmatch(r"[A-Za-z]:", t):  # "E:" means drive-cwd, we want root
        t += "\\"
    return Path(t)


def removable_drives() -> List[Path]:
    if os.name != "nt":
        return []
    import ctypes
    import string
    mask = ctypes.windll.kernel32.GetLogicalDrives()  # type: ignore[attr-defined]
    found = []
    for i, letter in enumerate(string.ascii_uppercase):
        if mask & (1 << i):
            root = f"{letter}:\\"
            if ctypes.windll.kernel32.GetDriveTypeW(root) == 2:  # type: ignore[attr-defined]
                found.append(Path(root))
    return found


def ask(prompt: str, default: str = "") -> str:
    try:
        return input(prompt).strip() or default
    except EOFError:
        return default


def pick_target(args: argparse.Namespace) -> Path:
    if args.target:
        target = normalize_target(args.target)
    else:
        drives = removable_drives()
        if len(drives) == 1:
            target = drives[0]
            info(f"Pendrive detected: {target}")
        elif len(drives) > 1:
            print("Multiple removable drives found:")
            for i, d in enumerate(drives, 1):
                print(f"  {i}) {d}")
            choice = ask("Which one? number: ")
            if not choice.isdigit() or not 1 <= int(choice) <= len(drives):
                raise SystemExit("Invalid choice.")
            target = drives[int(choice) - 1]
        else:
            target = normalize_target(ask("Pendrive not auto-detected. Type drive (e.g. E:\\): "))
    if not str(target).strip():
        raise SystemExit("No target given.")
    sysdrive = os.environ.get("SystemDrive", "C:").upper()
    if os.name == "nt" and str(target)[:2].upper() == sysdrive and not args.allow_system_drive:
        raise SystemExit(
            f"{target} is your system drive. Refusing. Use the pendrive letter "
            f"(or --allow-system-drive if you really mean it)."
        )
    if not target.exists():
        raise SystemExit(f"{target} does not exist.")
    return target


def check_space(target: Path) -> None:
    free = shutil.disk_usage(target).free / 1024 ** 3
    if free < MIN_FREE_GB:
        raise SystemExit(
            f"Only {free:.1f} GB free on {target}; need at least {MIN_FREE_GB:.0f} GB. "
            f"Use a bigger pendrive or free some space."
        )
    ok(f"Free space on {target}: {free:.1f} GB")


# ---------------------------------------------------------------- steps
def step_app(c: Ctx) -> str:
    if DRY:
        return f"would copy project {c.project} -> {c.app}"
    shutil.copytree(c.project, c.app, dirs_exist_ok=True,
                    ignore=shutil.ignore_patterns(*APP_IGNORE))
    c.mroot.joinpath("logs").mkdir(exist_ok=True)
    n = sum(1 for _ in c.app.rglob("*") if _.is_file())
    return f"project code copied ({n} files)"


def step_python(c: Ctx) -> str:
    if DRY:
        return f"would set up embeddable Python {PY_EMBED_VERSION} + pip packages"
    pydir = c.rt / "python"
    if not c.py.exists():
        z = download(PY_EMBED_URL, c.cache / f"python-{PY_EMBED_VERSION}-embed-amd64.zip",
                     "portable Python")
        extract_zip(z, pydir)
    patch_pth(pydir)
    if run([c.py, "-m", "pip", "--version"], capture_output=True) != 0:
        gp = download(GET_PIP_URL, c.cache / "get-pip.py", "get-pip")
        if run([c.py, gp, "--no-warn-script-location"]) != 0:
            raise StepError("pip install into portable Python failed. Check internet and re-run.")
    req = c.app / "requirements.txt"
    if not req.exists():
        return "Python ready, but requirements.txt not found in project (packages not installed)"
    base = [c.py, "-m", "pip", "install", "--no-warn-script-location"]
    if run(base + ["-r", req]) == 0:
        return "Python + all packages installed"
    warn("Bulk install failed; trying package by package ...")
    failed = []
    for line in req.read_text(encoding="utf-8", errors="ignore").splitlines():
        spec = line.split("#", 1)[0].strip()
        if not spec or spec.startswith("-"):
            continue
        if run(base + [spec]) != 0:
            failed.append(spec)
    if failed:
        raise StepError(
            "These packages could not be installed: " + ", ".join(failed) + "\n"
            "     (llama-cpp-python needs a C++ compiler on Windows - that is normal; "
            "MUTHU AI can use llama-server.exe instead.) Send me the log if others failed."
        )
    return "Python + packages installed (after retry)"


def _find_installed_tesseract() -> Optional[Path]:
    cands = [
        os.environ.get("ProgramFiles", r"C:\Program Files") + r"\Tesseract-OCR",
        os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)") + r"\Tesseract-OCR",
        os.environ.get("LOCALAPPDATA", "") + r"\Programs\Tesseract-OCR",
    ]
    for p in cands:
        if p and (Path(p) / "tesseract.exe").exists():
            return Path(p)
    return None


def step_tesseract(c: Ctx) -> str:
    if DRY:
        return "would copy/install portable Tesseract + eng/tam language data"
    dest = c.rt / "tesseract"
    if not (dest / "tesseract.exe").exists():
        src = _find_installed_tesseract()
        if src:
            info(f"Copying installed Tesseract from {src}")
            shutil.copytree(src, dest, dirs_exist_ok=True)
        else:
            name, url = github_asset(
                TESS_API,
                lambda n: n.startswith("tesseract-ocr-w64-setup") and n.endswith(".exe"),
                "Tesseract")
            exe = download(url, c.cache / name, "Tesseract installer")
            dest.parent.mkdir(parents=True, exist_ok=True)
            info("Running Tesseract installer silently (Windows may ask for Admin permission)")
            rc = run([exe, "/S", f"/D={dest}"])  # /D must be last, unquoted
            if rc != 0 or not (dest / "tesseract.exe").exists():
                raise StepError(
                    "Silent Tesseract install failed. Fix: install Tesseract normally on the "
                    "laptop (UB Mannheim installer), then run setup_usb.py again - it will "
                    "copy it to the pendrive.")
    tess = dest / "tessdata"
    tess.mkdir(parents=True, exist_ok=True)
    for lang in ("eng", "tam"):
        f = tess / f"{lang}.traineddata"
        if not f.exists() or f.stat().st_size == 0:
            got = download(TESSDATA_BASE + f"{lang}.traineddata",
                           c.cache / f"{lang}.traineddata", f"{lang} language data")
            shutil.copyfile(got, f)
    return "Tesseract ready with eng + tam"


def step_llama(c: Ctx) -> str:
    if DRY:
        return "would download latest llama.cpp Windows CPU build"
    dest = c.rt / "llama"
    if (dest / "llama-server.exe").exists():
        return "llama.cpp already present"
    tag = getattr(c.args, "llama_tag", None)
    api = f"https://api.github.com/repos/ggml-org/llama.cpp/releases/tags/{tag}" if tag else LLAMA_API
    name, url = github_asset(
        api,
        lambda n: n.startswith("llama-") and n.endswith("bin-win-cpu-x64.zip"),
        "llama.cpp")
    z = download(url, c.cache / name, "llama.cpp")
    extract_zip(z, dest)
    flatten_single_subdir(dest, "llama-server.exe")
    if not (dest / "llama-server.exe").exists():
        raise StepError("llama-server.exe not found after extracting llama.cpp zip.")
    return f"llama.cpp ready ({name})"


def step_model(c: Ctx) -> str:
    c.models.mkdir(parents=True, exist_ok=True) if not DRY else None
    existing = list(c.models.glob("*.gguf")) if c.models.exists() else []
    if existing and not c.args.model_file and not c.args.model:
        return f"model already present: {existing[0].name}"
    if c.args.model_file:
        src = Path(c.args.model_file.strip('"'))
        if not src.exists():
            raise StepError(f"--model-file not found: {src}")
        if DRY:
            return f"would copy your model {src.name}"
        shutil.copyfile(src, c.models / src.name)
        return f"your model copied: {src.name}"
    choice = c.args.model
    if not choice:
        print("\nWhich AI model to put on the pendrive?")
        for k, (desc, _f, _u) in MODELS.items():
            print(f"  {k}) {desc}")
        print("  3) Skip (I will copy my own .gguf into MUTHU_AI\\models myself)")
        choice = ask("Choose 1/2/3 [1]: ", "1")
    if choice in ("3", "skip"):
        return "model skipped - copy a .gguf into MUTHU_AI\\models yourself"
    if choice not in MODELS:
        raise StepError(f"unknown model choice: {choice}")
    desc, fname, url = MODELS[choice]
    if DRY:
        return f"would download {fname}"
    got = download(url, c.cache / fname, desc.split(" - ")[0])
    info("Copying model to pendrive (can take a few minutes) ...")
    shutil.copyfile(got, c.models / fname)
    return f"model ready: {fname}"


BATCH_START = r'''@echo off
rem MUTHU AI - portable silent launcher (made by setup_usb.py v''' + VERSION + r''')
setlocal
set "USB=%~dp0"
set "MROOT=%USB%MUTHU_AI"
set "RT=%MROOT%\runtime"
set "PATH=%RT%\python;%RT%\python\Scripts;%RT%\tesseract;%RT%\llama;%PATH%"
set "TESSDATA_PREFIX=%RT%\tesseract\tessdata"
set "MUTHU_AI_PORTABLE=1"
set "MUTHU_AI_HOME=%MROOT%"
set "MUTHU_AI_MODELS_DIR=%MROOT%\models"
set "PYTHONUTF8=1"
set "PYTHONDONTWRITEBYTECODE=1"
if not exist "%RT%\python\python.exe" goto :broken
cd /d "%MROOT%\app"
for %%D in ("." "launchers" "scripts" "usb") do (
  if exist "%MROOT%\app\%%~D\Start_MUTHU_AI_Silent.bat" (
    call "%MROOT%\app\%%~D\Start_MUTHU_AI_Silent.bat" %*
    exit /b
  )
)
echo [MUTHU AI] Start_MUTHU_AI_Silent.bat not found inside MUTHU_AI\app.
echo Run Check_USB.bat and send verify_report.txt to Claude.
pause
exit /b 1
:broken
echo [MUTHU AI] Portable Python missing. Re-run setup_usb.py on the laptop.
pause
exit /b 1
'''

BATCH_CHECK = r'''@echo off
setlocal
set "USB=%~dp0"
set "RT=%USB%MUTHU_AI\runtime"
set "PATH=%RT%\python;%RT%\tesseract;%RT%\llama;%PATH%"
set "TESSDATA_PREFIX=%RT%\tesseract\tessdata"
"%RT%\python\python.exe" "%USB%MUTHU_AI\app\setup_usb.py" --verify --target "%USB:~0,-1%"
echo.
echo Report saved: %USB%MUTHU_AI\verify_report.txt
pause
'''


def step_launchers(c: Ctx) -> str:
    if DRY:
        return "would write Start_MUTHU_AI_Silent.bat and Check_USB.bat to the drive root"
    for name, body in (("Start_MUTHU_AI_Silent.bat", BATCH_START),
                       ("Check_USB.bat", BATCH_CHECK)):
        (c.target / name).write_bytes(body.replace("\r\n", "\n").replace("\n", "\r\n").encode("ascii"))
    return "launchers written to drive root"


# ---------------------------------------------------------------- verify
def verify(c: Ctx) -> List[str]:
    lines: List[str] = [f"MUTHU AI USB verify v{VERSION}  target={c.target}"]
    good = True

    def rec(flag: bool, text: str) -> None:
        nonlocal good
        good = good and flag
        lines.append(("[OK]  " if flag else "[FAIL] ") + text)

    rec(c.app.exists(), "app folder present")
    rec((c.target / "Start_MUTHU_AI_Silent.bat").exists(), "Start_MUTHU_AI_Silent.bat in drive root")
    if c.py.exists():
        r = subprocess.run([str(c.py), "--version"], capture_output=True, text=True)
        rec(r.returncode == 0, f"portable Python: {(r.stdout or r.stderr).strip()}")
        names = requirement_names(c.app / "requirements.txt")
        if names:
            code = ("import importlib.metadata as m,sys\n"
                    "for n in sys.argv[1:]:\n"
                    "    try: print('OK', n, m.version(n))\n"
                    "    except Exception: print('MISSING', n)\n")
            r = subprocess.run([str(c.py), "-c", code, *names], capture_output=True, text=True)
            for row in r.stdout.splitlines():
                rec(row.startswith("OK"), f"package {row}")
        else:
            lines.append("[..]  no requirements.txt names to check")
    else:
        rec(False, "portable Python missing")
    tess = c.rt / "tesseract" / "tesseract.exe"
    if tess.exists():
        env = dict(os.environ, TESSDATA_PREFIX=str(c.rt / "tesseract" / "tessdata"))
        r = subprocess.run([str(tess), "--list-langs"], capture_output=True, text=True, env=env)
        langs = (r.stdout + r.stderr).split()
        rec("eng" in langs, "Tesseract language: eng")
        rec("tam" in langs, "Tesseract language: tam (Tamil)")
    else:
        rec(False, "Tesseract missing")
    ls = c.rt / "llama" / "llama-server.exe"
    if ls.exists():
        try:
            r = subprocess.run([str(ls), "--version"], capture_output=True, text=True, timeout=30)
            txt = (r.stdout + r.stderr).strip().splitlines()
            rec(r.returncode == 0, "llama-server runs: " + (txt[0] if txt else "no output"))
        except Exception as e:
            rec(False, f"llama-server could not run ({e}) - install MUTHU_AI\\extras\\vc_redist.x64.exe")
    else:
        rec(False, "llama-server.exe missing")
    ggufs = list(c.models.glob("*.gguf")) if c.models.exists() else []
    rec(bool(ggufs), "model: " + (", ".join(f"{g.name} ({g.stat().st_size / 1e9:.1f} GB)" for g in ggufs)
                                  or "no .gguf in MUTHU_AI\\models"))
    lines.append("")
    lines.append("RESULT: " + ("ALL GOOD" if good else "SOME CHECKS FAILED - send this file to Claude"))
    try:
        c.mroot.mkdir(parents=True, exist_ok=True)
        (c.mroot / "verify_report.txt").write_text("\n".join(lines), encoding="utf-8")
    except OSError:
        pass
    return lines


def step_extras(c: Ctx) -> str:
    """Offline VC++ runtime installer, only needed if a PC lacks it."""
    if DRY:
        return "would put vc_redist.x64.exe in MUTHU_AI\\extras"
    dst = c.mroot / "extras" / "vc_redist.x64.exe"
    if dst.exists():
        return "vc_redist already present"
    got = download(VCREDIST_URL, c.cache / "vc_redist.x64.exe", "VC++ runtime (backup)")
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(got, dst)
    return "VC++ runtime installer saved in extras (use only if a PC shows VCRUNTIME/MSVCP error)"


# ---------------------------------------------------------------- main
def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Build the MUTHU AI portable pendrive.")
    p.add_argument("--target", help="pendrive root, e.g. E:\\")
    p.add_argument("--app-only", action="store_true", help="only refresh project code + launchers")
    p.add_argument("--verify", action="store_true", help="check an existing pendrive and exit")
    p.add_argument("--dry-run", action="store_true", help="show plan, write nothing")
    p.add_argument("--model", choices=["1", "2", "3", "skip"], help="1=1.5B, 2=3B, 3/skip=none")
    p.add_argument("--model-file", help="copy this .gguf instead of downloading")
    p.add_argument("--llama-tag", help="pin a llama.cpp release tag (e.g. b6000) instead of 'latest'")
    p.add_argument("--yes", "-y", action="store_true", help="do not ask for confirmation")
    p.add_argument("--allow-system-drive", action="store_true", help=argparse.SUPPRESS)
    return p


def main(argv: Optional[List[str]] = None) -> int:
    global DRY
    args = build_parser().parse_args(argv)
    DRY = args.dry_run
    project = Path(__file__).resolve().parent
    head(f"MUTHU AI - USB builder v{VERSION}")
    target = pick_target(args)
    c = Ctx(project=project, target=target, cache=project / "usb_downloads", args=args)
    if args.verify:
        out = verify(c)
        print("\n".join(out))
        return 0 if out[-1].endswith("ALL GOOD") else 1
    print(f"\nTarget: {c.mroot}\nThis only writes inside that folder + 2 .bat files in {target}")
    if not args.yes and not DRY:
        if ask("Continue? type YES: ").upper() != "YES":
            print("Cancelled.")
            return 1
    if not DRY:
        check_space(target)
        c.mroot.mkdir(parents=True, exist_ok=True)

    steps: List[Tuple[str, Callable[[Ctx], str]]] = [("Project code", step_app)]
    if not args.app_only:
        steps += [("Portable Python + packages", step_python),
                  ("Portable Tesseract (eng + Tamil)", step_tesseract),
                  ("llama.cpp (offline AI engine)", step_llama),
                  ("AI model", step_model)]
    steps.append(("Launchers", step_launchers))
    if not args.app_only:
        steps.append(("Backup VC++ runtime", step_extras))

    results: List[Tuple[str, bool, str]] = []
    for title, fn in steps:
        head(title)
        try:
            msg = fn(c)
            ok(msg)
            results.append((title, True, msg))
        except StepError as e:
            warn(str(e))
            results.append((title, False, str(e)))
        except Exception as e:  # unexpected: keep going, report
            warn(f"unexpected error: {e!r}")
            results.append((title, False, repr(e)))

    head("Summary")
    for title, good, msg in results:
        print(("[OK]   " if good else "[FAIL] ") + title)
    if DRY:
        return 0
    if not args.app_only:
        head("Self-check")
        print("\n".join(verify(c)))
    failed = [t for t, g, _ in results if not g]
    if failed:
        warn("Fix the [FAIL] items above and run this script again - finished steps are skipped.")
        return 1
    ok("Pendrive ready. On any Windows PC: double-click Start_MUTHU_AI_Silent.bat")
    return 0


if __name__ == "__main__":
    sys.exit(main())
