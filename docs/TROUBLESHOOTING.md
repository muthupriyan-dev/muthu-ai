# Troubleshooting
First step, always: launcher menu **3** (or `python launch.py --usb-check`). It lists what is missing and how to fix it.

| What you see | Likely cause | Fix |
|---|---|---|
| "No <<< instruction >>> found on screen" | Text too small/blurry, or delimiters misread | Enlarge the text, use a plain font. Note lines under the result explain unclosed/stray delimiters. |
| "Nothing new to do" | That instruction already ran this session | Change the instruction, or "Forget remembered instructions". |
| "Already working on a request" | A run is still active | Wait, or press the stop hotkey / STOP. |
| "Screen scan failed: Tesseract not found" | OCR program missing | Put Tesseract in tools/tesseract/ or install it (docs/USB_SETUP.md). |
| "AI model not ready: No GGUF model..." | No model in models/ | docs/MODEL_SETUP.md. |
| "Not enough free RAM" | Model too big for free memory | Close programs, or use a smaller model file. |
| "No AI backend found" | No llama-server / llama-cpp-python | Put llama.cpp release files in tools/llama.cpp/. |
| "llama-server is not executable" (Linux/macOS) | exFAT USB has no exec permission | Remount the USB with `exec`, or copy tools/llama.cpp/ to your home folder. Read logs/llama-server.log. |
| Silent mode: no dot appears after double-click | PySide6 missing, `silent_dot` false, or it did not start | Read `logs/silent.log`. On Windows without PySide6 a message box explains what is missing. Fix: `python usb_prepare.py ...` (installs PySide6-Essentials). |
| Dot is red | A run failed or was blocked (or it could not start) | Read `logs/last_result.txt`. Press ctrl+alt+m for a new run or ctrl+alt+n to clear it. |
| Dot is in the way | Corner/size | Change `dot_corner` / `dot_size`, or set `silent_dot` false. |
| Tamil text on screen is not read / "missing: tam" | tam.traineddata not installed | Put `tam.traineddata` into `tools/tesseract/tessdata/` (menu 3 shows this). English and Tanglish still work. |
| Tamil instruction is read but done wrong | The small AI model does not understand it well | Write the instruction in simple English words; file names and text can stay Tamil. |
| Silent mode: "already running" | A copy is still active (even though hidden) | Press the quit hotkey or double-click `Stop_MUTHU_AI.bat`. |
| Cannot eject the pendrive | MUTHU AI still runs in the background | Quit hotkey (ctrl+alt+q) or `Stop_MUTHU_AI.bat`, then eject. |
| Hotkey does nothing | Wayland, missing permission, or another program owns the key | Linux: use an X11 session. macOS: allow Accessibility. Windows: run at the same privilege as the target window. Change `hotkey` in settings. |
| "Hotkeys unavailable" in the window log | pynput missing or no desktop session | `python usb_prepare.py ...`, or pip install pynput. Buttons in the window still work. |
| Nothing typed / typed in the wrong window | Focus changed during the AI's thinking time | Click where it should go, then press the hotkey, and keep that window focused. Raise `typing_start_delay`. |
| Typed code has stacked indentation | Your editor auto-indents new lines | Turn auto-indent off, or have it saved to a file instead ("... and save it as x.py"). |
| "BLOCKED: outside the permitted folders" | Path not in workspace / allowed folders | Use a file name only. Host folders are off in portable mode (docs/SETTINGS.md). |
| "BLOCKED: ... protected" / "blocked (programs/scripts)" | Safety rule | By design. .exe/.bat/.ps1 and secret files are never written. |
| "[NO] You declined" / popup closed | You pressed Deny, or no answer in 60 s | Press the hotkey again; declined instructions are retried. |
| Silent mode: delete/overwrite refused | It cannot ask you | By design. Use the window for those. |
| "Destructive actions are DENIED in hotkey mode" | `--service` without a window | Use the window (`--ui`), or set `"service_confirm": "console"`. |
| "SETTINGS ERROR" | Wrong type/value in user_settings.json | The message names the key. Fix or delete that line. |
| "SETTINGS WARNING: Unknown setting 'x' (did you mean 'y'?)" | Typo in a key | Fix the name: the typo'd setting is NOT applied. |
| Windows: SmartScreen / antivirus complains | Unsigned scripts/tools on a USB | Allow it if you trust your own USB; never run it from an unknown USB. |
| Windows: PySide6 will not start | Missing VC++ Redistributable | Install "Microsoft Visual C++ 2015-2022 Redistributable". |
| Anything else | | Read logs/actions.jsonl and logs/llama-server.log. |
