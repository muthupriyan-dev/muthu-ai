# Settings reference
Put only the keys you want to change in `config/user_settings.json` (a JSON object). Wrong types or bad values stop the app
with a message; unknown keys give a warning. Everything else keeps its default.

| Key | Default | Meaning |
|---|---|---|
| hotkey | "ctrl+alt+m" | Scan the screen and run `<<< instructions >>>`. Needs ctrl/alt/win + one key. |
| emergency_stop_hotkey | "ctrl+alt+n" | Stops the work that is running right now (AI, actions, typing, open confirmation). MUTHU AI keeps listening for the next scan. Must differ from the other hotkeys. |
| quit_hotkey | "ctrl+alt+q" | Silent mode only: closes MUTHU AI completely (needed before you eject the pendrive). |
| silent_dot | true | Silent mode: a small status dot in a screen corner (gray = idle/stopped, green = running, red = problem). false = no dot, read logs/last_result.txt. Needs PySide6. |
| dot_corner | "bottom-right" | Where the dot sits: top-left, top-right, bottom-left or bottom-right. |
| dot_size | 18 | Dot size in pixels (6 to 64). |
| model_override | null | Force a model id, e.g. "qwen2.5-coder-3b-q4". null = pick by free RAM. |
| models_dir | "models" | Folder with the .gguf files (relative to the USB). |
| logs_dir | "logs" | Folder for logs/actions.jsonl and llama-server.log. |
| workspace_dir | "workspace" | Default folder for relative paths. |
| allowed_delete_dirs | ["workspace"] | delete_file only works inside these (relative to the USB). |
| home_folders | ["Desktop","Documents","Downloads"] | Folders of the PC's home that may be used. Forced to [] in portable mode unless `portable_allow_host_folders`. |
| portable_allow_host_folders | false | true = launched from the USB may also use the PC's home_folders. |
| extra_permitted_dirs | [] | Extra absolute folders you explicitly allow. Never a whole drive or your whole home folder. |
| blocked_extensions | .exe .dll .bat .cmd .com .scr .msi .lnk .vbs .vbe .reg .sys .ps1 .jar .js .jse .wsf .wsh .wsc .hta .pyw .url .scf .cpl .pif .msc .psm1 .psd1 .ps1xml .appref-ms .desktop .command | MUTHU AI never writes these. |
| confirm_script_files | true | Ask before creating or appending/prepending to script files (see script_extensions). Silent mode cannot ask, so it refuses them; set false to allow. |
| script_extensions | .py .sh .bash .zsh .rb .pl .php | Which file types count as scripts for confirm_script_files. |
| typing_blocked_windows | terminal, cmd, powershell ... | Multi-line typing is refused while a window whose class/app name (or title start) matches one of these is focused. [] = no guard. Needs xdotool on Linux; unknown window = allowed. |
| max_file_bytes | 1000000 | Biggest file it will write or edit. |
| max_read_bytes | 1000000 | Biggest file it will read. |
| max_read_chars | 20000 | read_file output is cut to this. |
| max_search_results | 25 | search_file stops after this many hits. |
| backup_before_destructive | true | Copy a file to backup_dir before delete / overwrite / replace. |
| backup_dir | "backups" | Where backups go (inside the USB, not reachable by the AI). |
| backup_max_bytes | 5000000 | Files bigger than this are not backed up (you are told). |
| backup_keep | 100 | Only the newest N backups are kept. |
| confirm_type_text | false | true = ask before EVERY typing action (recommended on screens you do not fully trust, see SECURITY.md). |
| confirm_timeout_seconds | 60 | UI: no answer in this time = Deny. |
| service_confirm | "deny" | Hotkey mode without the window: "deny" (destructive actions are refused) or "console" (ask in the terminal). |
| auto_execute | true | false = approve every whole plan before it runs. |
| ocr_lang | "eng+tam" | Languages read from the screen: eng = English and Tanglish (Tamil in English letters), tam = Tamil script. Needs tessdata/tam.traineddata; if it is missing MUTHU AI quietly reads English only and the check (menu 3) tells you. Use "eng" to turn Tamil off. |
| capture_monitor | 0 | 0 = all screens, 1..n = one monitor. |
| typing_backend | "auto" | "auto", "pynput" (any language incl. Tamil) or "pyautogui" (ASCII only). |
| typing_interval | 0.005 | Seconds per typed character. |
| typing_start_delay | 0.6 | Pause before typing so you can release the hotkey. |
| ui_log_lines | 500 | Lines kept in the window log. |
| ai_backend | "auto" | "auto" (llama-server first), "server" or "python". |
| ai_n_ctx | null | Context size; null = chosen from free RAM. |
| ai_temperature | 0.1 | Lower = more predictable plans. |
| ai_max_tokens | 512 | Longest plan the AI may write. |
| ai_code_max_tokens | 1024 | Longest code the AI may write. |
| ai_load_timeout | 180 | Seconds to wait for the model to load. |
| plan_max_actions | 8 | Most actions in one plan. |
| max_instruction_chars | 500 | Longer instructions on screen are ignored. |
| max_instructions_per_scan | 5 | Run this many per hotkey press; the rest wait for the next press. |
| duplicate_window_seconds | null | null = an instruction that ran is remembered for the whole session; a number = forget after that many seconds. |
