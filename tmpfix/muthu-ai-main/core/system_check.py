"""Phase 1: environment detection (OS, RAM, CPU, storage, OCR, display)."""
import os, platform, shutil, subprocess, sys
from pathlib import Path

GB = 1024 ** 3

def _ram_linux():
    info = {}
    with open("/proc/meminfo") as f:
        for line in f:
            k, v = line.split(":", 1)
            info[k] = int(v.split()[0]) * 1024
    return info["MemTotal"], info.get("MemAvailable", info.get("MemFree", 0))

def _ram_windows():
    import ctypes
    class MS(ctypes.Structure):
        _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("sullAvailExtendedVirtual", ctypes.c_ulonglong)]
    m = MS(); m.dwLength = ctypes.sizeof(MS)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
    return m.ullTotalPhys, m.ullAvailPhys

def _ram_macos():
    total = int(subprocess.check_output(["sysctl", "-n", "hw.memsize"]).strip())
    out = subprocess.check_output(["vm_stat"]).decode()
    page = 4096
    pages = 0
    for line in out.splitlines():
        if "page size of" in line:
            page = int(line.split("page size of")[1].split()[0])
        if line.startswith(("Pages free", "Pages inactive")):
            pages += int(line.split(":")[1].strip().rstrip("."))
    return total, pages * page

def get_ram():
    """Returns (total_bytes, available_bytes). Uses psutil if installed."""
    try:
        import psutil
        vm = psutil.virtual_memory()
        return vm.total, vm.available
    except ImportError:
        pass
    system = platform.system()
    try:
        if system == "Linux": return _ram_linux()
        if system == "Windows": return _ram_windows()
        if system == "Darwin": return _ram_macos()
    except Exception:
        pass
    return 0, 0

def get_storage(path):
    usage = shutil.disk_usage(path)
    return {"total_gb": round(usage.total / GB, 2), "free_gb": round(usage.free / GB, 2),
            "filesystem": get_filesystem(path)}

def get_filesystem(path):
    """Best effort. FAT32 matters: it cannot hold files >4 GB."""
    path = str(Path(path).resolve())
    try:
        if platform.system() == "Linux":
            best, fs = "", "unknown"
            with open("/proc/mounts") as f:
                for line in f:
                    dev, mnt, typ = line.split()[:3]
                    mnt = mnt.replace("\\040", " ")
                    if (path == mnt or path.startswith(mnt.rstrip("/") + "/")) and len(mnt) > len(best):
                        best, fs = mnt, typ
            return fs
        if platform.system() == "Windows":
            import ctypes
            buf = ctypes.create_unicode_buffer(32)
            root = os.path.splitdrive(path)[0] + "\\"
            ctypes.windll.kernel32.GetVolumeInformationW(root, None, 0, None, None, None, buf, 32)
            return buf.value or "unknown"
    except Exception:
        pass
    return "unknown"

def find_tesseract(app_root):
    portable = [Path(app_root) / "tools" / "tesseract" / n for n in ("tesseract.exe", "tesseract")]
    for p in portable:
        if p.exists():
            return str(p)
    return shutil.which("tesseract")

def detect_display_server():
    if platform.system() != "Linux":
        return platform.system()
    return os.environ.get("XDG_SESSION_TYPE", "unknown")

def build_report(app_root):
    total, avail = get_ram()
    system = platform.system()
    warnings = []
    if sys.version_info < (3, 9):
        warnings.append("Python 3.9+ required (3.11+ recommended).")
    display = detect_display_server()
    if display == "wayland":
        warnings.append("Wayland: global hotkeys and screen capture are restricted. Log in with an X11 session.")
    if system == "Darwin":
        warnings.append("macOS needs Screen Recording and Accessibility permissions for the app.")
    storage = get_storage(app_root)
    if storage["filesystem"].lower() in ("vfat", "fat32", "fat"):
        warnings.append("USB is FAT32: files over 4 GB fail. Reformat as exFAT.")
    tess = find_tesseract(app_root)
    if not tess:
        warnings.append("Tesseract OCR not found (needed from Phase 2).")
    if total == 0:
        warnings.append("Could not read RAM; model auto-selection will use the smallest model.")
    return {
        "os": system, "os_version": platform.version(), "arch": platform.machine(),
        "python": platform.python_version(), "display_server": display,
        "cpu_cores": os.cpu_count() or 1,
        "ram_total_gb": round(total / GB, 2), "ram_available_gb": round(avail / GB, 2),
        "storage": storage, "tesseract": tess, "warnings": warnings,
    }
