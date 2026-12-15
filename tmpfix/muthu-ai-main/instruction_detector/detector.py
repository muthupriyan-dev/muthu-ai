"""Phase 3: find <<< instruction >>> blocks in OCR text.

Design notes
- OCR often garbles delimiters, so we accept spaced forms ("< < <") and the
  guillemets « » / ‹ › that Tesseract sometimes substitutes.
- We do NOT accept bare "<<" / ">>": C++ (cout << x), shell and Python REPL
  (>>> prompt) text would trigger false instructions.
- Only text between a delimiter pair is ever returned. Everything else on screen
  is ignored. Extracted text is still UNTRUSTED: Phase 5/6 must validate actions.
"""
import re
import unicodedata
from dataclasses import dataclass

# EXACTLY three: "<<<<<<< HEAD" / ">>>>>>> branch" (git conflict markers) must not look like an instruction
OPEN_RE = re.compile(r"(?<![<‹])(?:[<‹]\s?){3}(?![<‹])|«\s?[<‹«]|[<‹]\s?«")
CLOSE_RE = re.compile(r"(?<![>›])(?:[>›]\s?){3}(?![>›])|»\s?[>›»]|[>›]\s?»")
_CTRL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")

@dataclass(frozen=True)
class Instruction:
    text: str      # cleaned instruction, delimiters removed
    index: int     # 0-based reading-order position in this scan

@dataclass(frozen=True)
class Issue:
    kind: str      # unclosed | stray_close | empty | too_long | duplicate_on_screen
    message: str
    snippet: str = ""

@dataclass
class DetectionResult:
    instructions: list
    issues: list

def clean_text(raw):
    t = unicodedata.normalize("NFKC", raw)
    t = _CTRL.sub(" ", t)
    return re.sub(r"\s+", " ", t).strip()

def _snip(s, n=60):
    s = clean_text(s)
    return s if len(s) <= n else s[:n] + "..."

def _line_before(text, pos):
    return text[text.rfind("\n", 0, pos) + 1:pos]

def _line_after(text, pos):
    end = text.find("\n", pos)
    return text[pos:] if end == -1 else text[pos:end]

def _is_repl_prompt(text, m):
    """'>>> print(1)': a Python prompt - '>>>' at the start of a line with code after it on the same line."""
    return m.group().strip() == ">>>" and not _line_before(text, m.start()).strip() and bool(_line_after(text, m.end()).strip())

def _is_here_string(text, m):
    """'cat <<< "hi"': a bash here-string - text before it on the line and a quote/$ right after it."""
    after = _line_after(text, m.end()).lstrip()
    return m.group().strip() == "<<<" and bool(_line_before(text, m.start()).strip()) and after[:1] in ('"', "'", "$")

class InstructionDetector:
    def __init__(self, max_chars=500):
        self.max_chars = max_chars

    def find(self, text):
        from .history import make_key
        tokens = [(m.start(), m.end(), "open") for m in OPEN_RE.finditer(text) if not _is_here_string(text, m)]
        tokens += [(m.start(), m.end(), "close") for m in CLOSE_RE.finditer(text) if not _is_repl_prompt(text, m)]
        tokens.sort()
        instructions, issues, seen = [], [], set()
        cur = None  # (start, end) of the currently open delimiter

        def accept(inner):
            c = clean_text(inner)
            if not c:
                issues.append(Issue("empty", "Delimiters found but nothing inside."))
            elif len(c) > self.max_chars:
                issues.append(Issue("too_long", f"Instruction longer than {self.max_chars} chars; ignored.", _snip(c)))
            else:
                k = make_key(c)
                if k in seen:
                    issues.append(Issue("duplicate_on_screen", "Same instruction appears twice; using the first.", _snip(c)))
                else:
                    seen.add(k)
                    instructions.append(Instruction(c, len(instructions)))

        for start, end, kind in tokens:
            if kind == "open":
                if cur is not None:
                    issues.append(Issue("unclosed", "Opening <<< without closing >>>.", _snip(text[cur[1]:start])))
                cur = (start, end)
            else:
                if cur is None:
                    issues.append(Issue("stray_close", "Closing >>> without an opening <<<.", _snip(text[max(0, start - 40):start])))
                    continue
                accept(text[cur[1]:start])
                cur = None
        if cur is not None:
            issues.append(Issue("unclosed", "Opening <<< without closing >>>.", _snip(text[cur[1]:])))
        return DetectionResult(instructions, issues)

def split_batch(instructions, limit):
    """Controlled order: run the first `limit` in reading order, defer the rest."""
    return list(instructions[:limit]), list(instructions[limit:])
