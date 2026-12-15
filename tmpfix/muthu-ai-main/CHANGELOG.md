# Changelog

## [0.13.0] - safety + USB fixes
- USB build: `setup_usb.py` models (`qwen2.5-1.5b/3b-instruct`) are now in the model catalog, and `MUTHU_AI_MODELS_DIR` / `MUTHU_AI_PORTABLE` (set by its launcher) are really read. Before, a fresh USB said "model missing".
- Backups: a backup of an old file was pruned immediately (copy2 kept the old mtime). Now the backup gets the current time.
- Duplicate fingerprint keeps `+ - * / % =` and `/`: "calculate 5+3" and "5-3" (or "a/b.txt" and "ab.txt") are different instructions.
- Detector needs EXACTLY three `<` / `>`: git conflict markers are ignored. A `>>>` Python prompt and a bash `<<< "..."` here-string are ignored too.
- An instruction that only FAILED (typing error, disk error ...) is no longer remembered as done, so the next hotkey press retries it.
- Code cut by the token limit is refused with a clear message instead of being typed/saved half-written (`GenResult.truncated`).
- Multi-line typing is refused while a terminal-like window is focused (`typing_blocked_windows`).
- Script files (`confirm_script_files`, `script_extensions`) need a yes to create/append/prepend; refused in silent mode. More script types are blocked (`blocked_extensions`).
- logs/silent.log and last_result.txt no longer contain file contents (read_file output).
- setup_usb.py: prints and records SHA-256 of every download (`KNOWN_SHA256` to enforce), `--llama-tag` pins a llama.cpp release.
- Small: atomic writes keep file permissions, `/mnt/usb` vs `/mnt/usb2` mount detection, missing-doc hint, llama-server atexit/log handling.

## [0.12.0] - status dot + Tamil
- Silent mode now shows a small status dot in a screen corner instead of beeping: gray = idle/stopped, green = running, red = problem.
  Ctrl+Alt+Q removes the dot, starting `Start_MUTHU_AI_Silent.bat` again brings it back. Click-through, never takes focus.
  New settings `silent_dot`, `dot_corner`, `dot_size`; removed `silent_beeps`. Failed start = red dot for ~10 s (or a message box on Windows with no PySide6).
- Tamil and Tanglish: new setting `ocr_lang` (default "eng+tam"; missing `tam.traineddata` falls back to English quietly and menu 3 reports it).
  Planner prompt now explains Tamil / Tanglish and defaults files to `workspace/`.
- Bug fix: the duplicate-instruction fingerprint dropped every non-Latin letter, so ALL Tamil-script instructions looked identical and only the
  first one would ever run. It now keeps letters, digits and marks of every script.
- Fix: `alt+ctrl+m` and `ctrl+alt+m` are the same chord (was treated as different).

## [0.11.0] - silent mode
- Silent mode for the pendrive use case: `Start_MUTHU_AI_Silent.bat` (no window, no console), `Stop_MUTHU_AI.bat`, `python app.py --silent`.
  Feedback = beeps (Windows) + `logs/silent.log` + `logs/last_result.txt`. One copy at a time. Delete/overwrite/replace are refused (it cannot ask).
- New hotkey defaults: scan `ctrl+alt+m`, stop the CURRENT work `ctrl+alt+n` (was ctrl+alt+x), new `quit_hotkey` `ctrl+alt+q` (silent mode).
- New settings `quit_hotkey`, `silent_beeps`. Windows keys (Win+M / Win+N) are not supported: Windows owns them.

## [0.10.0] - release candidate
First complete build. NOT 1.0.0 yet: 1.0.0 is for after docs/RELEASE_CHECKLIST.md passes on a real PC.
- Phase 10: end-to-end tests (real OCR -> real llama-server protocol -> safety -> executor), `release_check.py`, docs
  (USER_GUIDE, SETTINGS, SECURITY, TROUBLESHOOTING, RELEASE_CHECKLIST).
- Settings are now validated: wrong types / bad values stop the app with a clear message; unknown keys give a warning
  with a "did you mean" hint (a typo in a safety setting used to be ignored silently).
- Removed the settings `delimiter_open` / `delimiter_close`: nothing read them. The delimiters are always `<<<` and `>>>`.
- Backups are pruned to the newest `backup_keep` (default 100) so the USB cannot fill up.
- `--version`.

## Phase 9 - USB launchers
Start_MUTHU_AI.bat / start_muthu_ai.sh / Start_MUTHU_AI.command, portable mode (host folders off), `usb_prepare.py`, readiness checks.

## Phase 8 - UI
PySide6 window, tray, confirmation dialog (deny by default, timeout = deny, stop closes it), Qt-free controller.

## Phase 7 - Hotkey + automation
Pipeline (scan -> detect -> dedupe -> plan -> execute), single-flight, emergency stop, typer, global hotkeys.

## Phase 6 - Safety + executor
Path policy, protected files, blocked program extensions, confirmation for destructive actions, backups, safe calculator, audit log.

## Phases 1-5
System check, screen capture + OCR, `<<< >>>` detection + duplicate prevention, local AI engine (llama-server / llama-cpp-python), action planner.
