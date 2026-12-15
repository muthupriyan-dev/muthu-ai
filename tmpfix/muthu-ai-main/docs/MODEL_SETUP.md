# Model & AI backend setup

MUTHU AI needs two things on the USB: a GGUF model and a llama.cpp backend.
Download them ONCE with internet; after that everything runs offline.

## 1. Model (GGUF, Q4_K_M)
Put the file in `models/`. Names MUST match `CATALOG` in `ai_engine/model_selector.py`:
- qwen2.5-coder-1.5b-instruct-q4_k_m.gguf  (low-end PCs)
- qwen2.5-coder-3b-instruct-q4_k_m.gguf    (recommended start)
- qwen2.5-coder-7b-instruct-q4_k_m.gguf    (8 GB+ free RAM)

Source: Hugging Face, search "Qwen2.5-Coder-3B-Instruct-GGUF" (official Qwen repo).
File names were not verified from this environment; if a file is named differently,
rename it or edit CATALOG. Keep the USB formatted exFAT (files over 4 GB).
Only the models that fit the free RAM are chosen automatically.

## 2. Backend (pick one)
A. **llama-server (recommended, no compiler):** download the prebuilt llama.cpp release for
   your OS from github.com/ggml-org/llama.cpp/releases and copy ALL files from the zip into
   `tools/llama.cpp/` (so `tools/llama.cpp/llama-server.exe` exists on Windows).
   Use a separate folder per OS if you carry several (Windows / Linux builds are different).
B. **llama-cpp-python:** `pip install llama-cpp-python` (may need a C++ compiler on Windows).

`ai_backend` in settings: `auto` (server first), `server`, or `python`.

## 3. Test real inference on your PC
```
python app.py --check
python app.py --ai-test "What is 2 plus 3?"
```
Expected: "Loading ... via llama-server", then RAW / JSON output and speed.
If it fails, read `logs/llama-server.log`.

## Linux note
exFAT/FAT USB drives are usually mounted WITHOUT exec permission. If you see
"llama-server is not executable", remount the USB with `exec` or copy `tools/llama.cpp/` to your home folder.
