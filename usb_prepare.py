"""Run ONCE on a PC WITH internet, USB plugged in. Installs the Python packages for each OS into
tools/site-packages/<os>-py<ver>/ on the USB, so the USB then works fully offline on that OS.

    python usb_prepare.py --python 3.12 --platforms windows linux
    python usb_prepare.py --dry-run          # only prints the pip commands

--python must be the Python version that will RUN MUTHU AI on the target PC (e.g. the portable one in tools/python/).
Packages without a ready-made wheel for a platform make that platform fail; the others still install."""
import argparse, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PLATFORMS = {
    "windows": ["win_amd64"],
    "linux": ["manylinux2014_x86_64", "manylinux_2_17_x86_64", "manylinux_2_28_x86_64"],
    "macos-arm64": ["macosx_11_0_arm64", "macosx_12_0_arm64", "macosx_14_0_arm64"],
    "macos-x86_64": ["macosx_10_9_x86_64", "macosx_11_0_x86_64", "macosx_12_0_x86_64"],
}

def parse_python(text):
    try:
        major, minor = (int(x) for x in text.split("."))
    except ValueError:
        raise ValueError(f"--python must look like 3.12 (got '{text}')")
    if major != 3 or minor < 9:
        raise ValueError("Python 3.9 or newer is needed.")
    return major, minor

def target_dir(root, platform_name, py):
    return Path(root) / "tools" / "site-packages" / f"{platform_name}-py{py[0]}{py[1]}"

def build_command(root, platform_name, py, requirements=None, python_exe=None):
    if platform_name not in PLATFORMS:
        raise ValueError(f"Unknown platform '{platform_name}'. Choose from: {', '.join(PLATFORMS)}")
    reqs = requirements or Path(root) / "requirements-usb.txt"
    cmd = [python_exe or sys.executable, "-m", "pip", "install", "--upgrade", "--only-binary=:all:",
           "--target", str(target_dir(root, platform_name, py)),
           "--python-version", f"{py[0]}.{py[1]}", "--implementation", "cp", "--abi", f"cp{py[0]}{py[1]}"]
    for tag in PLATFORMS[platform_name]:
        cmd += ["--platform", tag]
    return cmd + ["-r", str(reqs)]

def main(argv=None, root=ROOT, runner=subprocess.call, output_fn=print):
    ap = argparse.ArgumentParser(description="Install MUTHU AI's Python packages onto the USB (needs internet, once).")
    ap.add_argument("--python", default=f"{sys.version_info[0]}.{sys.version_info[1]}", help="Python version that will run MUTHU AI, e.g. 3.12")
    ap.add_argument("--platforms", nargs="+", default=list(PLATFORMS), help="windows linux macos-arm64 macos-x86_64")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)
    try:
        py = parse_python(args.python)
        cmds = {p: build_command(root, p, py) for p in args.platforms}
    except ValueError as e:
        output_fn(f"ERROR: {e}")
        return 2
    failed = []
    for name, cmd in cmds.items():
        output_fn(f"\n=== {name} (Python {py[0]}.{py[1]}) ===")
        output_fn(" ".join(cmd))
        if args.dry_run:
            continue
        if runner(cmd) != 0:
            failed.append(name)
            output_fn(f"!! {name} failed. A package may have no ready-made wheel for it (often pynput on Linux).")
    if args.dry_run:
        return 0
    output_fn("\nDone: " + ", ".join(p for p in cmds if p not in failed) if len(failed) < len(cmds) else "\nNothing installed.")
    if failed:
        output_fn("Failed: " + ", ".join(failed))
    return 1 if failed else 0

if __name__ == "__main__":
    sys.exit(main())
