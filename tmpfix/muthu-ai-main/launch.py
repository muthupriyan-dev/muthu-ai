"""Portable entry point used by the Start_* launchers. Works with the embeddable Python too
(which ignores PYTHONPATH): it sets up sys.path itself."""
import os, sys
sys.dont_write_bytecode = True
ROOT = os.path.dirname(os.path.abspath(__file__))
os.chdir(ROOT)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
from core.launcher import add_site_packages, ensure_streams, main   # noqa: E402
ensure_streams()          # pythonw.exe (silent mode) has no console
add_site_packages(ROOT)
if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
