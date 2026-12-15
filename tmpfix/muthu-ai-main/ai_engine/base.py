"""Common interface for local LLM backends."""
from dataclasses import dataclass

class AIError(RuntimeError):
    """Any local-AI failure, with a message a user can act on."""

class StopRequested(AIError):
    """Generation cancelled by the user (emergency stop)."""

@dataclass
class GenResult:
    text: str
    tokens: int      # streamed chunks, close to token count
    seconds: float
    truncated: bool = False   # True = stopped by the token limit (output may be cut in the middle)

class LLMEngine:
    loaded = False
    def load(self): raise NotImplementedError
    def generate(self, messages, max_tokens=512, schema=None, cancel=None, temperature=0.1):
        """messages: [{"role": "system"|"user", "content": str}]. cancel: threading.Event."""
        raise NotImplementedError
    def unload(self): pass
