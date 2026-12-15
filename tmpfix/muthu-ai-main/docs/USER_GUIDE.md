# User guide

## The idea
Write an instruction on your screen between `<<<` and `>>>` (in any app: editor, notes, browser), then press the hotkey
(default **ctrl+alt+m**). MUTHU AI reads the screen, understands the instruction with the local AI, and does it.
Stop the current work: **ctrl+alt+n** (MUTHU AI keeps listening). Windows keys like Win+M / Win+N are NOT used: Windows owns them (Win+M minimizes every window, so the screen would be empty when scanned).

## Examples (type them anywhere on screen)
- `<<< create a file named notes.txt with the text Hello World >>>` -> created in `workspace/`
- `<<< write a C program to add two numbers >>>` -> typed at your cursor (click where it should go BEFORE the hotkey)
- `<<< write python code to reverse a string and save it as rev.py >>>` -> `workspace/rev.py`
- `<<< find the file named report >>>`, `<<< read notes.txt >>>`, `<<< append the line Done to notes.txt >>>`
- `<<< calculate 12*7+3 >>>` -> 87
- `<<< delete old.txt >>>` -> asks you first

## Good to know
- Every instruction must be closed: `<<< ... >>>`. Unclosed or empty ones are reported, not guessed.
- The same instruction is run once per session. It stays on screen, so a second hotkey press says "Nothing new". Instructions that
  were declined, stopped or failed to plan are tried again. "Forget remembered instructions" (window) clears the memory.
- Up to 5 instructions run per press, in reading order; press again for the rest.
- Relative file names land in `workspace/`. From the USB that is the only folder available (docs/USB_SETUP.md).
- A destructive action (delete, overwrite, replace) always asks. No answer in 60 s = No.
- The window (`python app.py --ui`, or menu option 1 of the launcher) shows status, a log, a STOP button and the confirmation popup.
  Hotkey mode without the window (`--service`) refuses destructive actions unless `service_confirm` is "console".
- OCR reads the screen like a person reads a photo: use a clear font, avoid tiny text. Dark themes are handled.

## Where things are
`workspace/` your files - `backups/` copies made before destructive changes - `logs/actions.jsonl` what was done - `config/user_settings.json` your settings.

## Silent mode (no window, no console) - for a pendrive on any PC
1. Plug in the pendrive. **Double-click `Start_MUTHU_AI_Silent.bat` once.** No window opens: a small **gray dot** appears in the
   bottom-right corner of the screen (a pendrive cannot start itself: Windows blocks auto-run on purpose).
2. Write your instruction on screen, for example as a comment in your editor: `// <<< write C code to add two numbers >>>`,
   click where the code should go, press **ctrl+alt+m**.
3. **ctrl+alt+n** stops the work that is running now. **ctrl+alt+q** closes MUTHU AI completely and the dot disappears: do this
   before you eject the pendrive (or double-click `Stop_MUTHU_AI.bat`). Double-click `Start_MUTHU_AI_Silent.bat` again and the dot is back.

| Dot | Meaning |
|---|---|
| gray | idle / stopped: listening, nothing running |
| green | running: scanning, thinking or working (a very quick run still blinks green for a moment) |
| red | a problem: failed, blocked, or MUTHU AI could not start. Read `logs/last_result.txt` (or `logs/silent.log` after a failed start). It stays red until the next run or the stop key. |

The dot never takes the keyboard focus and clicks go straight through it, so it does not disturb what you type or click.
If MUTHU AI cannot start at all, the dot shows red for about 10 seconds and then disappears (on Windows without PySide6 you get a message box instead).
Move it with `dot_corner`, resize with `dot_size`, turn it off with `silent_dot` (docs/SETTINGS.md).

Silent mode cannot ask you questions, so **delete, overwrite and replace are refused** in it (the dot turns red and the result says so). Use the window (`Start_MUTHU_AI.bat`, menu 1) for those.
Only one copy can run at a time. Linux/macOS: `bash start_muthu_ai_silent.sh`.

## Tamil and Tanglish
- **Tanglish** (Tamil in English letters, like `<<< oru file create pannu notes.txt la Vanakkam nu eludhu >>>`) is plain Latin text: the screen reader handles it like English.
- **Tamil script** (`<<< ஒரு கோப்பு உருவாக்கு ... >>>`) needs the Tamil language file `tam.traineddata` in `tools/tesseract/tessdata/` (setting `ocr_lang`, default "eng+tam").
  Without it MUTHU AI still works, but only reads English letters, and menu option 3 tells you.
- File names and text you want written can be Tamil; typing Tamil works with the default typing backend (pynput).
- Be honest with expectations: reading the screen correctly is one thing, the small offline AI model **understanding** Tamil or Tanglish is another.
  It has not been measured yet. If it misunderstands, write the instruction in simple English words (file names and text can still be Tamil).
