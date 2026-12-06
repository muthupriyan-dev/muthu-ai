# User guide

## The idea
Write an instruction on your screen between `<<<` and `>>>` (in any app: editor, notes, browser), then press the hotkey
(default **ctrl+alt+m**). MUTHU AI reads the screen, understands the instruction with the local AI, and does it.
Emergency stop: **ctrl+alt+x**.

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
