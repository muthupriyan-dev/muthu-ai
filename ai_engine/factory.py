"""Chooses model + backend for this machine."""
import os
import shutil
from pathlib import Path
from .base import AIError
from .model_selector import select_model
from .llama_server import LlamaServerEngine
from .llama_python import LlamaPythonEngine

def find_server_binary(app_root):
    name = "llama-server.exe" if os.name == "nt" else "llama-server"
    p = Path(app_root) / "tools" / "llama.cpp" / name
    if p.exists():
        return str(p)
    return shutil.which("llama-server")

def python_backend_available():
    try:
        import llama_cpp  # noqa: F401
        return True
    except ImportError:
        return False

def detect_backends(app_root):
    return {"server": find_server_binary(app_root), "python": python_backend_available()}

def create_engine(app_root, cfg, available_ram_gb, cpu_cores):
    """Returns (engine, model_dict, backend_name). Raises AIError with a fix-it message."""
    models_dir = Path(app_root) / cfg["models_dir"]
    model, reason = select_model(available_ram_gb, models_dir, cfg.get("model_override"))
    if model is None:
        raise AIError(reason)
    n_ctx = cfg.get("ai_n_ctx") or (2048 if available_ram_gb < 4 else 4096)
    threads = max(1, cpu_cores - 1)
    path = models_dir / model["file"]
    mode = cfg.get("ai_backend", "auto")
    server = find_server_binary(app_root) if mode in ("auto", "server") else None
    if server:
        log = Path(app_root) / cfg["logs_dir"] / "llama-server.log"
        return LlamaServerEngine(server, path, log, n_ctx, threads, cfg["ai_load_timeout"]), model, "llama-server"
    if mode in ("auto", "python") and python_backend_available():
        return LlamaPythonEngine(path, n_ctx, threads), model, "llama-cpp-python"
    raise AIError("No AI backend found. Put the llama.cpp release in tools/llama.cpp/ (needs llama-server) "
                  "or run: pip install llama-cpp-python. See docs/MODEL_SETUP.md.")
