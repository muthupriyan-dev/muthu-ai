"""Picks a GGUF model that fits in the RAM that is actually free."""
from pathlib import Path

# size_gb = approximate Q4_K_M file size (verify against the actual download).
CATALOG = [
    {"id": "qwen2.5-coder-7b-q4", "size_gb": 4.7, "file": "qwen2.5-coder-7b-instruct-q4_k_m.gguf"},
    {"id": "qwen2.5-coder-3b-q4", "size_gb": 2.0, "file": "qwen2.5-coder-3b-instruct-q4_k_m.gguf"},
    # the general Qwen2.5 models that setup_usb.py downloads (same family, same chat template)
    {"id": "qwen2.5-3b-q4", "size_gb": 2.1, "file": "qwen2.5-3b-instruct-q4_k_m.gguf"},
    {"id": "qwen2.5-coder-1.5b-q4", "size_gb": 1.1, "file": "qwen2.5-coder-1.5b-instruct-q4_k_m.gguf"},
    {"id": "qwen2.5-1.5b-q4", "size_gb": 1.1, "file": "qwen2.5-1.5b-instruct-q4_k_m.gguf"},
]

def required_ram_gb(model):
    """Weights + KV cache/runtime overhead (~30%) + 1 GB headroom for the OS."""
    return round(model["size_gb"] * 1.3 + 1.0, 2)

def select_model(available_ram_gb, models_dir, override=None):
    """Returns (model_dict or None, reason). Only models whose file exists are chosen."""
    models_dir = Path(models_dir)
    installed = [m for m in CATALOG if (models_dir / m["file"]).exists()]
    if override:
        for m in CATALOG:
            if m["id"] == override:
                if m not in installed:
                    return None, f"Override '{override}' selected but file {m['file']} is missing."
                return m, "Manual override."
        return None, f"Unknown model id '{override}'."
    if not installed:
        return None, "No GGUF model installed in models/. See docs/MODEL_SETUP.md."
    for m in installed:  # catalog is ordered biggest first
        if available_ram_gb >= required_ram_gb(m):
            return m, f"Fits in {available_ram_gb} GB free RAM (needs {required_ram_gb(m)} GB)."
    smallest = installed[-1]
    return None, (f"Not enough free RAM ({available_ram_gb} GB). Smallest installed model "
                  f"{smallest['id']} needs {required_ram_gb(smallest)} GB. Close apps or install a smaller model.")
