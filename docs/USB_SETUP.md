# USB setup (portable, offline)

Idea: ONE USB drive (exFAT) holds everything. You need internet only once, to fill it. After that it runs offline.

## Folder layout on the USB
```
Start_MUTHU_AI.bat        Windows: double-click
start_muthu_ai.sh         Linux/macOS: bash start_muthu_ai.sh
Start_MUTHU_AI.command    macOS: double-click (or: bash Start_MUTHU_AI.command)
Start_MUTHU_AI_Silent.bat Windows: start with NO window (a status dot shows gray/green/red, see docs/USER_GUIDE.md)
Stop_MUTHU_AI.bat         Windows: close the silent copy (or press the quit hotkey)
launch.py, app.py, ...    the program
tools/python/             portable Python (python.exe on Windows, bin/python3 on Linux/macOS)   [optional]
tools/site-packages/      Python packages per OS, made by usb_prepare.py
tools/tesseract/          tesseract.exe (or tesseract) + tessdata/eng.traineddata
tools/llama.cpp/          llama-server(.exe) + the DLLs/libs from the llama.cpp release
models/                   the .gguf model (see docs/MODEL_SETUP.md)
workspace/                the ONLY folder MUTHU AI may write to while running from the USB
config/user_settings.json your settings (created by you, optional)
```
`tools/`, `models/` and `workspace/` contents are NOT in git (too big / personal); copy them onto the USB yourself.

## Steps (on a PC with internet, USB plugged in)
1. Format the USB as **exFAT** (FAT32 cannot hold the model file). Copy the project onto it.
2. **Python packages:** `python usb_prepare.py --python 3.12 --platforms windows linux`
   (use the Python version you will run with; add `macos-arm64` / `macos-x86_64` if needed). `--dry-run` shows the commands first.
3. **Portable Python (Windows, optional):** (silent mode needs `pythonw.exe` too: it is inside the embeddable package)
   download the "Windows embeddable package (64-bit)" of the SAME version from python.org,
   unzip into `tools/python/` so `tools/python/python.exe` exists. Without it, the launcher uses a Python installed on the PC.
4. **Tesseract** (for Tamil script also copy `tam.traineddata` into `tools/tesseract/tessdata/`; English and Tanglish need only `eng`): Windows: install it on any PC, copy the installed folder's contents into `tools/tesseract/`
   (needs `tessdata/eng.traineddata`). Linux: install `tesseract-ocr` on the target PC, or copy a build into `tools/tesseract/`.
5. **llama.cpp + model:** follow docs/MODEL_SETUP.md.
6. Start it: Windows double-click `Start_MUTHU_AI.bat`; Linux/macOS `bash start_muthu_ai.sh`. Choose **3** first: it lists what is missing and how to fix it.

## What the launcher does for safety
- **Portable mode:** MUTHU AI can only use the USB's `workspace/` folder. The PC's Desktop/Documents/Downloads are OFF.
  To allow them: put `{"portable_allow_host_folders": true}` in `config/user_settings.json`.
- Nothing is installed on the PC, no network is used, no `.pyc` files are written. The local AI server listens on 127.0.0.1 only.
- Hotkey mode and the window use the same safety rules as before (confirmation for delete/overwrite, protected files, no programs written).
- Logs (`logs/actions.jsonl`) and backups (`backups/`) stay on the USB. They contain file names and paths you worked with: wipe them before lending the USB.

## Known limits (NOT verified from the build sandbox)
- The Windows `.bat` and the macOS `.command` were checked only for format (CRLF/LF, plain ASCII) and by reading; the Linux `.sh` was really run.
- `usb_prepare.py` builds the pip commands (tested) but was not run against the real package index. If one platform fails, install that package on that PC normally with pip.
- PySide6 on Windows may need the Microsoft Visual C++ Redistributable on the PC. Antivirus/SmartScreen may question tools from the USB.
- exFAT/FAT USB drives have no execute permission on Linux/macOS: use `bash start_muthu_ai.sh`, and `llama-server` may need the drive remounted with `exec` (see docs/MODEL_SETUP.md).
- Linux Wayland sessions block hotkeys/screen capture: choose "Ubuntu on Xorg" at login. macOS needs Screen Recording + Accessibility permission.
- Do not use this on a PC you do not control: screen capture sees everything shown on that screen.
