# MUTHU AI - Your Intelligence. Your USB. No Internet.
Phases 1-8 complete (env check, OCR, <<< >>> detection, local AI, action planning, safety + executor, hotkey + automation, UI).
Run: `python app.py --check`   Tests: `python -m unittest discover -s tests -t .`

- Executor without a model: `python app.py --run-plan plan.json` (files land in workspace/)
- One scan of a screenshot: `python app.py --once-image shot.png` (needs Tesseract + a GGUF model)
- Hotkey mode on a PC: `python app.py --service`  (ctrl+alt+m = run, ctrl+alt+x = emergency stop; see config/settings.py)
- Window: `python app.py --ui`  (needs `pip install PySide6` on a desktop; asks before destructive actions)
See docs/ARCHITECTURE.md.
