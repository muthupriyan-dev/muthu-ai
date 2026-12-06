#!/usr/bin/env bash
# macOS double-click launcher. If it will not open (no execute bit on exFAT), run:  bash Start_MUTHU_AI.command
cd "$(dirname "$0")" || exit 1
bash ./start_muthu_ai.sh "$@"
