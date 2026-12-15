"""Confirmation requests. Default is DENY: if nothing is wired to ask the user, nothing destructive happens."""
from dataclasses import dataclass, field

@dataclass
class ConfirmRequest:
    kind: str                     # "destructive" | "plan" | "typing"
    title: str                    # one line, e.g. "Delete workspace/a.txt"
    details: list = field(default_factory=list)
    action: dict = None

def deny_all(request):
    return False

def cli_confirm(request, input_fn=input, output_fn=print):
    """Terminal prompt. Only an explicit 'y'/'yes' approves; Enter, EOF or anything else = no."""
    output_fn(f"\n[CONFIRM] {request.title}")
    for d in request.details:
        output_fn(f"   {d}")
    try:
        answer = input_fn("Proceed? [y/N]: ")
    except (EOFError, KeyboardInterrupt):
        return False
    return answer.strip().lower() in ("y", "yes")
