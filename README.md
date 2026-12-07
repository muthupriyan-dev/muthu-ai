# MUTHU AI - Your Intelligence. Your USB. No Internet.
Version 0.11.0 (release candidate, now with silent mode). All 10 phases are built; real-PC verification is still open: docs/RELEASE_CHECKLIST.md.

- Fill the USB once (internet needed): docs/USB_SETUP.md, then `python usb_prepare.py --python 3.12`
- Start: Windows double-click `Start_MUTHU_AI.bat`  |  Linux/macOS `bash start_muthu_ai.sh`  (menu option 3 = what is missing)
- No window (pendrive on any PC): double-click `Start_MUTHU_AI_Silent.bat` once, then ctrl+alt+m = scan, ctrl+alt+n = stop, ctrl+alt+q = close
- How to use: docs/USER_GUIDE.md   Settings: docs/SETTINGS.md   Problems: docs/TROUBLESHOOTING.md   Safety: docs/SECURITY.md
- Tests: `python -m unittest discover -s tests -t .`    Before a release / zip: `python release_check.py`
- Executor without a model: `python app.py --run-plan plan.json` (files land in workspace/)
- One scan of a screenshot: `python app.py --once-image shot.png`   Window: `python app.py --ui`   Hotkeys: `python app.py --service`
From the USB, MUTHU AI only uses the USB's workspace/ folder (the PC's Desktop/Documents/Downloads are off by default).
See docs/ARCHITECTURE.md and CHANGELOG.md.
