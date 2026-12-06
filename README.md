# MUTHU AI - Your Intelligence. Your USB. No Internet.
Phases 1-9 complete (env check, OCR, <<< >>> detection, local AI, action planning, safety + executor, hotkey + automation, UI, USB launchers).

- Fill the USB once (internet needed): see docs/USB_SETUP.md, then `python usb_prepare.py --python 3.12`
- Start: Windows double-click `Start_MUTHU_AI.bat`  |  Linux/macOS `bash start_muthu_ai.sh`  (menu option 3 = what is missing)
- Tests: `python -m unittest discover -s tests -t .`
- Executor without a model: `python app.py --run-plan plan.json` (files land in workspace/)
- One scan of a screenshot: `python app.py --once-image shot.png`   Window: `python app.py --ui`   Hotkeys: `python app.py --service`
From the USB, MUTHU AI only uses the USB's workspace/ folder (the PC's Desktop/Documents/Downloads are off by default).
See docs/ARCHITECTURE.md.
