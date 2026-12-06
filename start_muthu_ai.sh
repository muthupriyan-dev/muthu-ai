#!/usr/bin/env bash
# MUTHU AI portable launcher (Linux / macOS). Run with:  bash start_muthu_ai.sh
# (USB drives formatted exFAT/FAT have no execute bit, so "bash" in front is the reliable way.)
SCRIPT_DIR="${BASH_SOURCE[0]%/*}"
cd "$SCRIPT_DIR" || exit 1
export PYTHONDONTWRITEBYTECODE=1 PYTHONUTF8=1 MUTHU_PORTABLE=1

PY=""
if [ -x "tools/python/bin/python3" ]; then
  PY="tools/python/bin/python3"
elif command -v python3 >/dev/null 2>&1; then
  PY="python3"
elif command -v python >/dev/null 2>&1; then
  PY="python"
fi

if [ -z "$PY" ] || ! "$PY" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)' >/dev/null 2>&1; then
  echo
  echo "Python 3.9 or newer was not found."
  echo "Install python3, or put a portable Python in tools/python/ (bin/python3). See docs/USB_SETUP.md"
  [ -t 0 ] && read -r -p "Press Enter to close..." _
  exit 1
fi

"$PY" launch.py "$@"
code=$?
if [ "$code" -ne 0 ] && [ -t 0 ]; then
  echo
  echo "MUTHU AI stopped with code $code."
  read -r -p "Press Enter to close..." _
fi
exit "$code"
