"""Duplicate prevention. The same instruction stays on screen after it runs,
so every hotkey press would re-run it without this."""
import hashlib
import re
import time
import unicodedata

_CHAR_MAP = str.maketrans({"1": "l", "I": "l", "|": "l", "0": "o", "O": "o", "\\": "/"})
_MEANING_SYMBOLS = "+-*/%="           # "5+3" and "5-3", "a/b.txt" and "ab.txt" are different instructions

def make_key(text):
    """OCR-noise-tolerant fingerprint: ignores case, spacing, punctuation and
    classic confusions (rn/m, vv/w, 1/l/I, 0/O). Different names/numbers
    ("a.txt" vs "b.txt", "file1" vs "file2") still give different keys."""
    t = unicodedata.normalize("NFKC", text).translate(_CHAR_MAP).lower()
    # keep letters, digits and combining marks of EVERY script (Tamil vowel signs are marks);
    # an ASCII-only filter would make all Tamil instructions look identical
    t = "".join(c for c in t if unicodedata.category(c)[0] in "LNM" or c in _MEANING_SYMBOLS)
    t = t.replace("rn", "m").replace("vv", "w")
    return hashlib.sha256(t.encode()).hexdigest()[:16]

class InstructionHistory:
    def __init__(self, window_seconds=None, clock=time.monotonic):
        self.window = window_seconds
        self._clock = clock
        self._done = {}

    def _alive(self, key):
        t = self._done.get(key)
        if t is None:
            return False
        if self.window is not None and self._clock() - t > self.window:
            del self._done[key]
            return False
        return True

    def is_duplicate(self, instruction):
        return self._alive(make_key(instruction.text))

    def mark_done(self, instruction):
        self._done[make_key(instruction.text)] = self._clock()

    def filter_new(self, instructions):
        new, skipped = [], []
        for i in instructions:
            (skipped if self.is_duplicate(i) else new).append(i)
        return new, skipped

    def mark_text_seen(self, detector, generated_text):
        """Call with text we typed onto the screen. If it contains <<< >>> itself
        (e.g. a bash here-string), it must not trigger a loop on the next scan."""
        for i in detector.find(generated_text).instructions:
            self.mark_done(i)

    def clear(self):
        self._done.clear()
