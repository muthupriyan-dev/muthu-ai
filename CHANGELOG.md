# Changelog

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
