# Security notes (read this before using MUTHU AI on a screen you do not fully control)

## The one big risk: text on your screen is an input
MUTHU AI reads `<<< ... >>>` from WHATEVER is on the screen when you press the hotkey: a web page, a chat message, an email,
a PDF. Anyone who can show text on your screen can write an instruction. The safety layer limits the damage, but it cannot
read minds. So:
- Press the hotkey only when you have looked at the screen and the `<<< >>>` text is yours.
- **Typing is the sharpest tool.** `type_text` / `generate_code` send keystrokes to whichever window is focused. If that is a
  terminal, a typed newline is Enter. Set `"confirm_type_text": true` (docs/SETTINGS.md) if you ever use it near a terminal
  or on screens with other people's content. The window then shows the exact text before it is typed.
  As a second layer, multi-line typing is refused while a terminal-like window is focused (`typing_blocked_windows`).
  Script files (`.py`, `.sh` ...) need a confirmation too (`confirm_script_files`); silent mode refuses them.

## Silent mode (no window)
- Nothing can ask you a question, so delete / overwrite / replace are refused (not auto-approved).
- It listens to the keyboard globally (to see its hotkeys). Antivirus tools on school/lab PCs often flag any program that does this and
  also types text; some labs block programs running from a USB. If you are not allowed to run it on a PC, do not.
- It keeps running hidden until you quit it (ctrl+alt+q or `Stop_MUTHU_AI.bat`). `Stop_MUTHU_AI.bat` only closes a `pythonw.exe` with the id saved in `logs/silent.pid`.

- The status dot is a tiny always-on-top window. It never takes keyboard focus and clicks pass through it, so it cannot swallow typing or clicks.

## What is enforced (all in code, all tested)
- The AI can only ask for 9 fixed tools. There is no "run a command", no shell, no program launch, no network.
- Paths: only permitted folders; `..`, UNC, drive tricks, hidden streams, reserved Windows names refused; symlinks are resolved first.
- Protected: the app's own files, system folders, secrets (.ssh, .env, *.pem, ...). Program/script types (.exe .bat .ps1 ...) are never written.
- Delete / overwrite / replace need your OK (default answer = No, timeout = No, emergency stop = No). The target is re-checked after
  you say yes; a changed file or swapped symlink aborts. Originals go to `backups/` first.
- From the USB, only `workspace/` is usable (portable mode). The PC's Desktop/Documents/Downloads are off.
- The local AI server listens on 127.0.0.1 only, on a random port. Nothing is sent anywhere.
- Calculator is a tiny parser, not eval. Typed text with control characters is refused.
- Logs never contain file contents, only names, sizes and results (`silent.log` / `last_result.txt` leave out `read_file` output too).

## What is NOT covered
- Someone with access to your running PC session can already do more than MUTHU AI can.
- A race between the safety check and the write is possible only for someone who can already change files inside the permitted folder.
- The AI model can be wrong. It cannot do anything outside the 9 tools, but inside them it can create or edit the wrong text file.
- `logs/` and `backups/` on the USB keep names and copies of files you worked with. Wipe them before lending the USB.
- Screen capture sees everything on screen, including passwords shown in plain text. Do not run it on a PC you do not control.
