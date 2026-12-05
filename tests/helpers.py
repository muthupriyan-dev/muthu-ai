"""TEST-ONLY scripted engine. Never imported by application code."""
from ai_engine.base import GenResult, LLMEngine

class MockEngine(LLMEngine):
    loaded = True
    def __init__(self, *responses):
        self.responses, self.calls = list(responses), []
    def generate(self, messages, max_tokens=512, schema=None, cancel=None, temperature=0.1):
        self.calls.append({"messages": messages, "schema": schema, "max_tokens": max_tokens})
        r = self.responses.pop(0)
        if isinstance(r, Exception):
            raise r
        return GenResult(r, 1, 0.0)
