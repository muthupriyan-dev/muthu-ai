#!/usr/bin/env bash
# Silent MUTHU AI (Linux/macOS): starts in the background, no window. Logs: logs/silent.log. Close: quit hotkey or Stop.
# Shows the status dot (needs PySide6 and a desktop); results are also in logs/last_result.txt.   Run with:  bash start_muthu_ai_silent.sh
cd "$(dirname "$0")" || exit 1
export PYTHONDONTWRITEBYTECODE=1 PYTHONUTF8=1 MUTHU_PORTABLE=1
PY=""
if [ -x "tools/python/bin/python3" ]; then PY="tools/python/bin/python3"
elif command -v python3 >/dev/null 2>&1; then PY="python3"
elif command -v python >/dev/null 2>&1; then PY="python"; fi
if [ -z "$PY" ] || ! "$PY" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)' >/dev/null 2>&1; then
  echo "Python 3.9 or newer was not found. See docs/USB_SETUP.md"; exit 1
fi
nohup "$PY" launch.py --silent >/dev/null 2>&1 &
echo "MUTHU AI started in the background (pid $!). Log: logs/silent.log"
