"""Small models sometimes wrap JSON in prose or code fences. Recover it safely."""
import json
from .base import AIError

def extract_json(text):
    t = text.strip()
    try:
        return json.loads(t)
    except ValueError:
        pass
    if "```" in t:
        for block in t.split("```")[1::2]:
            block = block.strip()
            if block.lower().startswith("json"):
                block = block[4:]
            try:
                return json.loads(block.strip())
            except ValueError:
                continue
    start = t.find("{")
    while start != -1:
        depth, in_str, esc = 0, False, False
        for i in range(start, len(t)):
            c = t[i]
            if in_str:
                if esc: esc = False
                elif c == "\\": esc = True
                elif c == '"': in_str = False
            elif c == '"': in_str = True
            elif c == "{": depth += 1
            elif c == "}":
                depth -= 1
                if depth == 0:
                    try:
                        return json.loads(t[start:i + 1])
                    except ValueError:
                        break
        start = t.find("{", start + 1)
    raise AIError("Model did not return valid JSON.")
