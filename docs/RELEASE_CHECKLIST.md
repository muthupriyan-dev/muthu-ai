# Release checklist (what is still unverified)
The automated tests use fakes for the keyboard, the hotkey listener, the Qt toolkit and the real model, and the Windows/macOS
launchers were never run. Do this ONCE on a real PC (Windows first). When every box is ticked, change `core/version.py` to 1.0.0.

## A. Automated gates (any machine, takes seconds)
- [ ] `python release_check.py` prints no FAIL.

## B. Real PC, step by step (copy the output of every step if something fails)
1. [ ] Fill the USB (docs/USB_SETUP.md). Double-click `Start_MUTHU_AI.bat`. Menu option **3**: no `!!` lines.
2. [ ] `python app.py --ai-test "What is 2 plus 3?"` (or from the launcher folder): the model answers. Note the speed.
3. [ ] Open Notepad, type `<<< create a file named hello.txt with the text Hi >>>`, run `python app.py --once`. `workspace/hello.txt` exists.
4. [ ] Run it again: "Nothing new to do".
5. [ ] Menu option **1** (window): status changes while it works; log shows the steps.
6. [ ] Hotkey: click into Notepad, write `<<< write a C program to add two numbers >>>`, press ctrl+alt+m. Code is typed at the cursor.
7. [ ] Same with Tamil text typed by hand into the instruction: `<<< create a file named tamil.txt with the text வணக்கம் >>>`. File content is correct.
8. [ ] Emergency stop: start a long instruction, press ctrl+alt+x. Everything stops, window shows Stopped.
9. [ ] `<<< delete hello.txt >>>`: a popup appears. Press Deny -> file stays. Run again, Allow -> file gone, copy in `backups/`.
10. [ ] Let the popup time out (60 s): file stays.
11. [ ] Safety: `<<< create a file named test.exe >>>` is BLOCKED. `<<< create a file at C:\Windows\x.txt >>>` is BLOCKED.
12. [ ] Portable mode: `<<< create a file named a.txt in Desktop >>>` is BLOCKED while launched from the USB.
13. [ ] Close the window: tray icon stays and the hotkey still works. Tray > Quit stops everything.
14. [ ] Unplug nothing, close all: no file was written outside the USB (check the PC's Documents / Temp for new MUTHU files).
15. [ ] Repeat steps 1-9 on Linux (X11) and/or macOS if you plan to use them.

## C. Known accepted limits (see docs/SECURITY.md)
- Text on screen is an input. Typing goes to the focused window. Decide whether `confirm_type_text` should be true for you.
