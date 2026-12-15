"""Backend 2: llama-cpp-python (in-process). Needs `pip install llama-cpp-python`
(prebuilt CPU wheels exist for common platforms; otherwise a C++ compiler is needed)."""
import time
from .base import AIError, StopRequested, GenResult, LLMEngine

class LlamaPythonEngine(LLMEngine):
    def __init__(self, model_path, n_ctx=4096, threads=None):
        self.model_path, self.n_ctx, self.threads = str(model_path), n_ctx, threads
        self._llm = None

    def load(self):
        try:
            from llama_cpp import Llama
        except ImportError:
            raise AIError("llama-cpp-python is not installed. Run: pip install llama-cpp-python "
                          "(or put llama-server in tools/llama.cpp/).")
        try:
            self._llm = Llama(model_path=self.model_path, n_ctx=self.n_ctx, n_threads=self.threads, verbose=False)
        except Exception as e:
            raise AIError(f"Could not load model: {e}")
        self.loaded = True

    def generate(self, messages, max_tokens=512, schema=None, cancel=None, temperature=0.1):
        if not self.loaded:
            raise AIError("Model is not loaded.")
        t0, parts, n, finish = time.time(), [], 0, None
        kw = {"response_format": {"type": "json_object", "schema": schema}} if schema else {}
        try:
            for chunk in self._llm.create_chat_completion(messages=messages, max_tokens=max_tokens,
                                                          temperature=temperature, stream=True, **kw):
                if cancel is not None and cancel.is_set():
                    raise StopRequested("Stopped by user.")
                piece = chunk["choices"][0]["delta"].get("content")
                if piece:
                    parts.append(piece); n += 1
                finish = chunk["choices"][0].get("finish_reason") or finish
        except StopRequested:
            raise
        except Exception as e:
            raise AIError(f"Generation failed: {e}")
        return GenResult("".join(parts), n, round(time.time() - t0, 2), finish == "length")

    def unload(self):
        self._llm, self.loaded = None, False
