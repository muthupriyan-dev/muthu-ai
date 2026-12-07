# MUTHU AI - Architecture & Analysis (Phase 1)

## Pipeline
hotkey -> screen_scanner (capture + OCR) -> instruction_detector (<<< >>>)
-> ai_engine (llama.cpp, JSON only) -> action_planner (schema validation)
-> safety (path/permission checks) -> action_executor -> ui + logs

The LLM never runs shell commands. It only returns JSON like
{"action":"create_file","args":{...}}; each action is validated, then run by a fixed tool.

## Technical limitations (honest list)
- OCR is imperfect: "<<<" / ">>>" may be misread. Detector must tolerate (e.g. "<<" / "«") and reject malformed input.
- Small local models (1.5B-3B) make mistakes in code and JSON. Use grammar-constrained JSON output and retry.
- Linux Wayland blocks global hotkeys and screen capture: X11 session needed.
- macOS requires Screen Recording + Accessibility permissions (future platform, untested).
- Windows: global hotkeys can fail inside elevated/admin windows unless MUTHU AI also runs elevated.
- No single binary runs everywhere: separate llama.cpp / Tesseract builds per OS.
- Prompt injection: text on screen is untrusted. Only text inside <<< >>> is used, and every action is still validated.
- Typing at the cursor requires the target window to keep focus.

## 16 GB USB storage budget (usable ~14.5 GiB)
| Item | Approx size |
|---|---|
| Qwen2.5-Coder 1.5B Q4_K_M | 1.1 GB |
| Qwen2.5-Coder 3B Q4_K_M | 2.0 GB |
| Qwen2.5-Coder 7B Q4_K_M | 4.7 GB |
| llama.cpp builds (Win/Linux/mac) | ~0.3 GB |
| Tesseract + eng data (Win portable) | ~0.2 GB |
| Python runtime + wheels (PySide6, OpenCV) | ~1.2 GB |
| App code, docs, logs | <0.1 GB |
| **Total** | **~9.6 GB** |
| Free reserve (logs, workspace, flash wear) | ~4.9 GB |

Format the USB as **exFAT** (FAT32 cannot store files over 4 GB). Sizes are estimates; verify on download.

## Model choice by FREE RAM
Required = file size x 1.3 + 1 GB.
- 7B Q4: ~7.1 GB free (8 GB+ machines)
- 3B Q4: ~3.6 GB free (4-6 GB machines)
- 1.5B Q4: ~2.4 GB free (low-end)
Without a GPU expect slow generation (roughly 2-10 tokens/s on CPU).

## Phase status
- Phase 1 (architecture, environment detection, model selector): done, 9 unit tests pass on Linux.
- Phase 2 (screen capture, preprocess, Tesseract OCR): code done. Tested on rendered images only
  (light theme, dark theme, small font, blank screen, missing-Tesseract error): 7 tests pass on Linux.
- Phase 3 (<<< >>> detection, malformed handling, duplicate prevention): done. 23 tests pass, including
  rendered-image -> OCR -> detector end to end. Accepts spaced/guillemet delimiters; rejects bare << / >>
  (C++ and Python REPL text). Duplicate key ignores OCR noise but keeps a.txt vs b.txt distinct.
- Phase 4 (local AI): code done. LlamaServerEngine runs the prebuilt `llama-server` on 127.0.0.1 only,
  streams tokens, supports emergency-stop cancel (even before the first token), JSON-schema output with
  fallback + `extract_json` recovery, clear errors (missing binary/model, crash log, load timeout, no exec
  permission). Tested against a TEST-ONLY fake server that speaks the same HTTP protocol (19 tests).
  llama-cpp-python backend is written but NOT tested (package not installable here).
- NOT verified: real model output quality/speed, real llama-server flags on your build, JSON-schema
  support in your llama.cpp version (fallback exists). Use `python app.py --ai-test "..."` on your PC.
- Phase 5 (action planning): code done. 9 whitelisted tools only (no shell). The model gets the instruction
  inside <request> tags (tag break-out stripped) plus a JSON schema; output is strictly validated (unknown
  tools/args, wrong types, oversize values, '..' paths, bad expressions rejected). Invalid output gets ONE
  retry with the error fed back. Code is generated in a second free-text call (no JSON escaping problems).
  Destructive actions are flagged for Phase 6 confirmation. 32 tests with a scripted TEST-ONLY engine.
- NOT verified: how well a real 1.5B-3B model follows the prompt/schema. Try `python app.py --plan "..."` on a PC.
- Not yet tested: live screen capture (mss not installed in sandbox), real LLM, GUI, hotkeys, Windows/macOS.
- Phase 6 (safety + executor): code done. `safety/` = path policy, safe calculator, confirmation, audit log;
  `action_executor/` = runs the 9 tools. Fail-closed: paths only inside permitted folders (workspace/ +
  Desktop/Documents/Downloads + folders you add), symlinks resolved first, '..'/UNC/':'/reserved names rejected,
  app files + secrets (.ssh, .env, *.pem ...) protected, .exe/.bat/.ps1 etc. never written, delete only inside
  workspace/ and only real files. Destructive actions (delete, overwrite, replace, generate_code over an existing
  file) ask first; default answer is NO; the target is re-checked after you say yes (file changed/symlink swapped =
  abort). Originals are copied to backups/ first. A plan stops at the first block/decline/error/emergency stop.
  Calculator is an own parser (no eval; ** and // rejected). type_text refuses control characters.
  55 unit tests (+ mutation-checked: removing symlink resolution or confirmation makes tests fail).
- NOT verified: Windows paths on real Windows (checks are tested lexically on Linux), exFAT USB quirks,
  type_text (needs Phase 7 typer), generate_code with a real model.
- KNOWN RISK: type_text sends keystrokes to whatever window has focus. If that is a terminal, a typed newline = Enter.
  Set "confirm_type_text": true in config/user_settings.json to be asked every time.
- Phase 7 (hotkey + automation): code done. `automation/pipeline.py` = one run: scan -> <<< >>> -> skip repeats ->
  plan -> Phase 6 safety/executor. Single-flight (2nd hotkey press while busy = ignored). Emergency-stop hotkey sets
  one Event that reaches the AI engine, the executor and the typer. The model loads lazily, only when an instruction
  is found. An instruction is remembered as done only if it really ran (declined / stopped / model-failed ones retry
  on the next press). Typed text is registered with the duplicate history, so a typed <<< >>> cannot start a loop.
  `automation/typer.py`: pynput (Unicode, Tamil OK) or PyAutoGUI (ASCII only). `automation/hotkeys.py`: pynput global
  hotkeys, config like "ctrl+alt+m" (needs ctrl/alt/win so normal typing can't trigger it). Events (`started`,
  `scanned`, `planning`, `executing`, `item_done`, `finished`, `stop_requested`) are the hook for the Phase 8 UI.
  CLI: `--once`, `--once-image shot.png`, `--service`. 33 unit tests (fake scanner/engine/keyboard/hotkey listener).
- Hotkey mode denies destructive actions (setting "service_confirm": "deny") until the Phase 8 UI can ask you;
  "console" asks in the terminal but you must see that window.
- NOT verified (needs a real PC): real global hotkeys, real keystroke typing, live screen capture, real model.
- KNOWN LIMITS: typed code goes to whichever window has focus when typing starts (editors with auto-indent will
  stack indentation; terminals treat newline as Enter). Wayland blocks hotkeys. Windows: run MUTHU AI at the same
  privilege level as the target window. The model stays loaded until you quit (RAM).
- Phase 8 (UI): code done. `ui/controller.py` (no Qt): UiController (state: idle/scanning/planning/executing/waiting/
  stopping, log buffer, buttons), ConfirmBroker (worker thread waits for the UI thread's answer; EVERY failure =
  DENY: no UI, UI crash, timeout `confirm_timeout_seconds`, emergency stop), safe_text (screen/AI text cleaned),
  LazyScanner (missing Tesseract shows in the log, window still opens). `ui/qt_app.py` (PySide6, thin): main window
  (status, Scan now, STOP, log, workspace folder), tray icon (closing the window keeps hotkeys alive), confirm dialog
  (Deny is the default button, Enter/Space never = Allow, countdown auto-denies, closes itself on emergency stop,
  plain text only). Hotkey mode in the UI now asks you instead of auto-denying. Start: `python app.py --ui`.
  Bug found by tests and fixed: emergency stop during a confirmation was reported as "failed" instead of "stopped".
- 26 tests for Phase 8. The Qt layer is only smoke-tested against a FAKE PySide6 (tests/fake_pyside.py): that proves
  our wiring and logic, NOT that the real Qt calls are right. First run on a real PC with PySide6 may need small fixes.
- Phase 9 (USB launchers): code done. `Start_MUTHU_AI.bat` (Windows), `start_muthu_ai.sh` (Linux/macOS),
  `Start_MUTHU_AI.command` (macOS) only find a Python (tools/python first) and run `launch.py`; all logic is testable
  Python in `core/launcher.py`: packages from `tools/site-packages/<os>-py<ver>/`, tools/tesseract + tools/llama.cpp on PATH
  for this process only, readiness checks with a plain fix for every gap, a small menu (window / hotkey mode / check).
  PORTABLE MODE (set by the launchers via MUTHU_PORTABLE=1): host Desktop/Documents/Downloads are OFF, only the USB's
  workspace/ is usable, unless `"portable_allow_host_folders": true`. `usb_prepare.py` (run once with internet) installs
  the packages for each OS onto the USB (`requirements-usb.txt`). `.gitattributes` keeps .bat=CRLF and .sh=LF.
  Setup guide: docs/USB_SETUP.md. 34 tests (the .sh launcher is really executed in them).
- NOT verified: the .bat and .command on real Windows/macOS, usb_prepare.py against the real package index
  (only the pip commands are tested), embeddable Python + PySide6 on a real Windows PC.
- Phase 10 (final testing + docs): `tests/test_phase10.py` has full-chain tests: a real screenshot -> real Tesseract -> real
  detector -> the REAL llama-server HTTP protocol (a scripted fake server) -> planner -> safety -> executor -> files, including a
  hostile screen text and a garbage model reply. `release_check.py` = automated gates (no .pyc, no personal data, no secrets/emails,
  launcher line endings, version = changelog, docs present, every setting documented, no 3.10+ syntax, all tests). Settings are
  validated (wrong type/value = stop with a message; unknown key = warning + "did you mean"); dead settings removed; backups pruned.
  Docs: USER_GUIDE, SETTINGS, SECURITY, TROUBLESHOOTING, RELEASE_CHECKLIST. Version 0.10.0 (1.0.0 only after the real-PC checklist).
- Phase 11-12 (silent mode, status dot, Tamil): `automation/silent.py` runs with no window: hotkeys (scan / stop-current-work / quit),
  single instance (Windows mutex / POSIX file lock), logs/silent.log + logs/last_result.txt, delete/overwrite refused (it cannot ask).
  Feedback is a status dot (`automation/dot.py` = Qt-free colour logic: gray idle, green running with a minimum visible blink, red
  problem until the next run/stop, stale delayed updates dropped; `ui/dot_qt.py` = click-through, never-focused PySide6 window).
  Failed start = red dot ~10 s, or a plain Windows message box when there is no Qt. Beeps were removed.
  Tamil: `ocr_lang` (default eng+tam) resolved against the installed .traineddata files (missing = quiet fallback + menu 3 notice);
  the duplicate fingerprint is Unicode-aware (it used to make every Tamil-only instruction identical); the planner prompt explains
  Tamil / Tanglish and defaults files to workspace/.
- NOT verified: real Tamil OCR (no tam.traineddata in the build sandbox), whether the small offline models understand Tamil/Tanglish,
  the dot window on a real Windows desktop (only a fake PySide6 was used), full-screen apps hiding the dot.
