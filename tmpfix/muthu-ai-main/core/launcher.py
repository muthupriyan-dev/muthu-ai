"""Portable launcher logic (all testable Python; the .bat/.sh files only find a Python and call launch.py).

What it does on every start:
  * finds the packages that travel with the USB (tools/site-packages/<os>-py<ver>/)
  * puts tools/tesseract and tools/llama.cpp on PATH for this process only
  * marks the session PORTABLE: MUTHU AI then touches only the USB's workspace/ folder, never the host PC's
    Desktop/Documents/Downloads (unless "portable_allow_host_folders" is true in config/user_settings.json)
  * checks that the USB is writable and that every needed piece is present, with a plain fix for each gap
It never installs anything and never touches the network."""
import importlib.util, os, platform, shutil, sys
from dataclasses import dataclass
from pathlib import Path

MIN_PYTHON = (3, 9)

@dataclass
class Check:
    name: str
    ok: bool
    detail: str
    fix: str = ""
    level: str = "required"          # required | optional | info

# which checks block which mode
NEEDS = {
    "ui": ["python", "usb writable", "numpy", "opencv", "pillow", "mss", "pytesseract", "tesseract", "pyside6",
           "ai backend", "model"],
    "service": ["python", "usb writable", "numpy", "opencv", "pillow", "mss", "pytesseract", "tesseract", "pynput",
                "ai backend", "model"],
}
NEEDS["silent"] = NEEDS["service"]

def ensure_streams():
    """pythonw.exe starts with stdout/stderr = None. Give libraries something harmless to write to."""
    for name in ("stdout", "stderr"):
        if getattr(sys, name) is None:
            setattr(sys, name, open(os.devnull, "w"))

def platform_key(system=None, machine=None, version=None):
    """'windows-py312', 'linux-py311', 'macos-arm64-py312' ... also the name of the site-packages sub-folder."""
    system = (system or platform.system()).lower()
    machine = (machine or platform.machine()).lower()
    v = version or sys.version_info
    py = f"py{v[0]}{v[1]}"
    if system == "darwin":
        return f"macos-{'arm64' if machine in ('arm64', 'aarch64') else 'x86_64'}-{py}"
    return f"{'windows' if system.startswith('win') else system}-{py}"

def site_packages_dir(root, key=None):
    return Path(root) / "tools" / "site-packages" / (key or platform_key())

def available_site_packages(root):
    base = Path(root) / "tools" / "site-packages"
    return sorted(p.name for p in base.iterdir() if p.is_dir()) if base.is_dir() else []

def add_site_packages(root, sys_path=None, addsitedir=None):
    """Make the USB's packages importable. Returns the folder used, or None."""
    sp = site_packages_dir(root)
    if not sp.is_dir():
        return None
    if addsitedir is None:
        import site
        addsitedir = site.addsitedir
    addsitedir(str(sp))                       # also processes .pth files
    return sp

def prepare_environment(root, environ=None, portable=True):
    """Changes only this process (and its children). Returns the dict of what was set."""
    env = os.environ if environ is None else environ
    root = Path(root)
    changed = {}
    extra = [str(root / "tools" / d) for d in ("tesseract", "llama.cpp") if (root / "tools" / d).is_dir()]
    if extra:
        changed["PATH"] = os.pathsep.join(extra + [env.get("PATH", "")])
    tessdata = root / "tools" / "tesseract" / "tessdata"
    if tessdata.is_dir():
        changed["TESSDATA_PREFIX"] = str(tessdata)
    changed["PYTHONDONTWRITEBYTECODE"] = "1"      # no .pyc files on the USB / host
    changed["PYTHONUTF8"] = "1"
    if portable:
        changed["MUTHU_PORTABLE"] = "1"
    env.update(changed)
    return changed

# ---------------------------------------------------------------------------- checks
def module_available(name):
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        return False

def check_writable(root, folders=("workspace", "logs", "config", "models")):
    problems = []
    for f in folders:
        d = Path(root) / f
        try:
            d.mkdir(parents=True, exist_ok=True)
            probe = d / ".write_test"
            probe.write_text("x")
            probe.unlink()
        except OSError as e:
            problems.append(f"{f}/ ({e.strerror or type(e).__name__})")
    if problems:
        return Check("usb writable", False, "Cannot write to: " + ", ".join(problems),
                     "The USB may be write-protected (check the switch), full, or opened read-only.")
    return Check("usb writable", True, "workspace/, logs/, config/, models/ are writable")

_PKGS = [("numpy", "numpy", "numpy"), ("opencv", "cv2", "opencv-python-headless"), ("pillow", "PIL", "Pillow"),
         ("mss", "mss", "mss"), ("pytesseract", "pytesseract", "pytesseract"), ("pynput", "pynput", "pynput"),
         ("pyside6", "PySide6", "PySide6-Essentials"), ("psutil", "psutil", "psutil")]
_OPTIONAL = {"psutil"}

def readiness(root, cfg=None, probe=module_available, version=None, ram_gb=None, backends=None, tesseract=None,
              filesystem=None, display=None, ocr_langs=None):
    """Returns a list of Check. Every external lookup is injectable so tests need no real tools."""
    from core import system_check
    from ai_engine import factory, model_selector
    root, cfg = Path(root), cfg or {}
    version = version or sys.version_info
    out = []
    out.append(Check("python", tuple(version[:2]) >= MIN_PYTHON, f"Python {version[0]}.{version[1]}",
                     f"Need Python {MIN_PYTHON[0]}.{MIN_PYTHON[1]}+. Put a portable Python in tools/python/ (see docs/USB_SETUP.md)."))
    out.append(check_writable(root))
    key = platform_key()
    sp = site_packages_dir(root)
    have = available_site_packages(root)
    for name, module, pip_name in _PKGS:
        ok = probe(module)
        where = "found" if ok else "missing"
        fix = (f"Run on an internet PC: python usb_prepare.py --platforms {key.split('-py')[0]} --python "
               f"{key.rsplit('-py', 1)[1][0]}.{key.rsplit('-py', 1)[1][1:]}   (installs {pip_name} into tools/site-packages/{key}/)")
        if not ok and have and key not in have:
            fix = f"tools/site-packages has {', '.join(have)} but this Python needs '{key}'. " + fix
        out.append(Check(name, ok, f"{where} ({module})", "" if ok else fix, "optional" if name in _OPTIONAL else "required"))
    tess = tesseract if tesseract is not None else system_check.find_tesseract(root)
    out.append(Check("tesseract", bool(tess), tess or "not found",
                     "" if tess else "Put Tesseract in tools/tesseract/ (tesseract.exe + tessdata/eng.traineddata) or install it."))
    if tess:
        from screen_scanner import ocr
        want = cfg.get("ocr_lang", "eng+tam")
        have = ocr_langs if ocr_langs is not None else ocr.available_languages(root, tess)
        usable, missing = ocr.resolve_languages(want, have)
        out.append(Check("ocr languages", not missing, f"reading: {usable}" + (f"  (missing: {', '.join(missing)})" if missing else ""),
                         f"Copy {', '.join(m + '.traineddata' for m in missing)} (from the tessdata_fast list) into tools/tesseract/tessdata/, "
                         "or set \"ocr_lang\": \"eng\" if you do not need it.", "optional"))
    be = backends if backends is not None else factory.detect_backends(root)
    out.append(Check("ai backend", bool(be.get("server") or be.get("python")),
                     f"llama-server={'yes' if be.get('server') else 'no'}, llama-cpp-python={'yes' if be.get('python') else 'no'}",
                     "Put the llama.cpp release files in tools/llama.cpp/ (needs llama-server). See docs/MODEL_SETUP.md."))
    if ram_gb is None:
        ram_gb = round(system_check.get_ram()[1] / system_check.GB, 2)
    model, reason = model_selector.select_model(ram_gb, root / cfg.get("models_dir", "models"), cfg.get("model_override"))
    out.append(Check("model", model is not None, model["id"] if model else reason,
                     "" if model else "Copy a Qwen2.5-Coder GGUF into models/. See docs/MODEL_SETUP.md."))
    fs = (filesystem if filesystem is not None else system_check.get_filesystem(root)).lower()
    out.append(Check("usb filesystem", fs not in ("vfat", "fat32", "fat"), fs or "unknown",
                     "FAT32 cannot store files over 4 GB. Reformat the USB as exFAT (this erases it).", "optional"))
    display = display if display is not None else system_check.detect_display_server()
    if platform.system() == "Linux":
        out.append(Check("desktop session", display != "wayland", display,
                         "Wayland blocks global hotkeys and screen capture. Log in with an X11 session.", "optional"))
    if platform.system() == "Darwin":
        out.append(Check("macOS permissions", True, "needs Screen Recording + Accessibility",
                         "System Settings > Privacy & Security: allow Terminal (or your Python).", "info"))
    allow = bool(cfg.get("portable_allow_host_folders", False))
    portable = os.environ.get("MUTHU_PORTABLE") == "1" or os.environ.get("MUTHU_AI_PORTABLE") == "1"
    out.append(Check("host folders", True, "ON (Desktop/Documents/Downloads of this PC)" if (allow or not portable)
                     else "OFF - only the USB's workspace/ folder is usable", "", "info"))
    return out

def blockers(checks, mode, extra=()):
    needed = set(NEEDS.get(mode, [])) | set(extra)
    return [c for c in checks if c.name in needed and not c.ok]

def render(checks):
    lines = []
    for c in checks:
        mark = "OK " if c.ok else ("!! " if c.level == "required" else "-- ")
        lines.append(f"[{mark}] {c.name:<16} {c.detail}")
        if not c.ok and c.fix:
            lines.append(f"       fix: {c.fix}")
    return "\n".join(lines)

# ---------------------------------------------------------------------------- menu + entry
MENU = """
==============================
  MUTHU AI - portable launcher
==============================
  1) Open the MUTHU AI window
  2) Hotkey mode (no window)
  3) Check this USB / this PC
  0) Exit
"""

def _run_mode(mode, argv, root, app_main, input_fn, output_fn, ask):
    cfg = _load_cfg(root)
    bad = blockers(readiness(root, cfg), mode)
    if bad:
        output_fn("\nNot ready to start:")
        for c in bad:
            output_fn(f"  - {c.name}: {c.detail}\n      fix: {c.fix}")
        if not ask:
            return 2
        if input_fn("Start anyway? [y/N]: ").strip().lower() not in ("y", "yes"):
            return 2
    return app_main(argv)

def _load_cfg(root):
    from config import settings
    try:
        return settings.load(Path(root) / "config" / "user_settings.json")
    except ValueError:
        return dict(settings.DEFAULTS)

def main(argv=None, root=None, input_fn=input, output_fn=print, app_main=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    from config import settings
    root = Path(root or settings.APP_ROOT)
    prepare_environment(root)
    if app_main is None:
        import app
        app_main = app.main
    if argv:
        if argv[0] == "--usb-check":
            checks = readiness(root, _load_cfg(root))
            output_fn(render(checks))
            return 0 if not [c for c in checks if not c.ok and c.level == "required"] else 1
        if argv[0] in ("--ui", "--service"):
            return _run_mode(argv[0][2:], argv, root, app_main, input_fn, output_fn, ask=False)
        return app_main(argv)                 # anything else goes straight to app.py (--check, --run-plan, ...)
    while True:
        output_fn(MENU)
        try:
            choice = input_fn("Choose 0-3: ").strip()
        except (EOFError, KeyboardInterrupt):
            return 0
        if choice == "1":
            return _run_mode("ui", ["--ui"], root, app_main, input_fn, output_fn, ask=True)
        if choice == "2":
            return _run_mode("service", ["--service"], root, app_main, input_fn, output_fn, ask=True)
        if choice == "3":
            output_fn(render(readiness(root, _load_cfg(root))))
            continue
        if choice == "0":
            return 0
        output_fn("Please type 0, 1, 2 or 3.")
