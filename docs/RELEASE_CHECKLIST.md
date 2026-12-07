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
7. [ ] Tamil is tested in step 26 (it needs `tam.traineddata` first).
8. [ ] Emergency stop: start a long instruction, press ctrl+alt+n. The work stops, window shows Stopped, and the next ctrl+alt+m works again.
9. [ ] `<<< delete hello.txt >>>`: a popup appears. Press Deny -> file stays. Run again, Allow -> file gone, copy in `backups/`.
10. [ ] Let the popup time out (60 s): file stays.
11. [ ] Safety: `<<< create a file named test.exe >>>` is BLOCKED. `<<< create a file at C:\Windows\x.txt >>>` is BLOCKED.
12. [ ] Portable mode: `<<< create a file named a.txt in Desktop >>>` is BLOCKED while launched from the USB.
13. [ ] Close the window: tray icon stays and the hotkey still works. Tray > Quit stops everything.
14. [ ] Unplug nothing, close all: no file was written outside the USB (check the PC's Documents / Temp for new MUTHU files).
15. [ ] Repeat steps 1-9 on Linux (X11) and/or macOS if you plan to use them.

## B2. Silent mode (Windows, the pendrive use case)
16. [ ] Double-click `Start_MUTHU_AI_Silent.bat`: no window stays open; a gray dot appears in the corner; `logs/silent.log` says "ready".
17. [ ] Double-click it again: a red dot blinks for about 3 seconds, log says "already running" (no second dot stays, no second copy).
18. [ ] Notepad: write `<<< create a file named s.txt with the text Hi >>>`, press ctrl+alt+m: the dot goes green, then gray. `workspace/s.txt` exists, `logs/last_result.txt` says OK.
19. [ ] Press ctrl+alt+m again: green blink, back to gray (nothing new); not red.
20. [ ] Long instruction + ctrl+alt+n while it works: dot turns gray at once; then ctrl+alt+m still works.
21. [ ] `<<< delete s.txt >>>`: dot turns red, file stays, last_result says declined (silent mode cannot ask). Next ctrl+alt+m or ctrl+alt+n clears the red.
22. [ ] Click and type "through" the dot area (move it over a button with `dot_corner`): clicks and typing are not blocked, focus does not change.
23. [ ] ctrl+alt+q: the dot disappears; Task Manager shows no `pythonw.exe` from the pendrive; the pendrive can be ejected. Start again: the dot is back. Also test `Stop_MUTHU_AI.bat`.
24. [ ] Check Windows Security / the PC's antivirus did not block or quarantine anything. Try a full-screen app or video: is the dot still visible or does it hide?
25. [ ] Win+M / Win+N are NOT supported (document what you see if you set them in `hotkey`).
26. [ ] Tamil: copy `tam.traineddata` into `tools/tesseract/tessdata/`, menu 3 shows "reading: eng+tam". Write `<<< create a file named tamil.txt with the text வணக்கம் >>>` on screen and run it. Note whether the file name and text are right, and whether `<<< >>>` are still found (Tamil mode could misread the delimiters; if so set `"ocr_lang": "eng"`).
27. [ ] Tanglish: `<<< oru file create pannu notes.txt la Vanakkam nu eludhu >>>` creates `workspace/notes.txt` with Vanakkam. Note the model size you used.

## C. Known accepted limits (see docs/SECURITY.md)
- Text on screen is an input. Typing goes to the focused window. Decide whether `confirm_type_text` should be true for you.
