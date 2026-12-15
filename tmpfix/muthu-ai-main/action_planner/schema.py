"""The ONLY actions MUTHU AI can ever perform. Anything else is rejected.
Each arg: (type, required, default). Types: str | bool | enum:a|b|c"""

TOOLS = {
    "create_file": {
        "doc": "Create a text file. args: path, content (optional), overwrite (optional, default false)",
        "args": {"path": ("str", True, None), "content": ("str", False, ""), "overwrite": ("bool", False, False)},
    },
    "read_file": {
        "doc": "Read a text file and show it. args: path",
        "args": {"path": ("str", True, None)},
    },
    "search_file": {
        "doc": "Find files by name and show their location. args: name, directory (optional)",
        "args": {"name": ("str", True, None), "directory": ("str", False, "")},
    },
    "edit_file": {
        "doc": "Change a file. args: path, mode (replace|append|prepend), content, find (needed for replace)",
        "args": {"path": ("str", True, None), "mode": ("enum:replace|append|prepend", True, None),
                 "content": ("str", True, None), "find": ("str", False, "")},
    },
    "delete_file": {
        "doc": "Delete one file (needs confirmation). args: path",
        "args": {"path": ("str", True, None)},
    },
    "create_folder": {
        "doc": "Create a folder. args: path",
        "args": {"path": ("str", True, None)},
    },
    "type_text": {
        "doc": "Type literal text at the cursor. args: text",
        "args": {"text": ("str", True, None)},
    },
    "generate_code": {
        "doc": "Write code for a task, typed at the cursor or saved to a file. args: language, task, "
               "output (cursor|file, default cursor), path (needed if output is file)",
        "args": {"language": ("str", True, None), "task": ("str", True, None),
                 "output": ("enum:cursor|file", False, "cursor"), "path": ("str", False, "")},
    },
    "calculate": {
        "doc": "Evaluate an arithmetic expression. args: expression (numbers and + - * / % ( ) only)",
        "args": {"expression": ("str", True, None)},
    },
}

MAX_LEN = {"path": 260, "content": 20000, "text": 20000, "task": 1000, "expression": 200, "find": 2000}
DEFAULT_MAX_LEN = 300

def describe_tools():
    return "\n".join(f"- {name}: {t['doc']}" for name, t in TOOLS.items())

def is_destructive(action):
    """Actions that must ask for explicit confirmation (enforced in Phase 6)."""
    a, args = action["action"], action["args"]
    return (a == "delete_file"
            or (a == "create_file" and args.get("overwrite") is True)
            or (a == "edit_file" and args.get("mode") == "replace"))

def _arg_schema(typ):
    if typ == "str": return {"type": "string"}
    if typ == "bool": return {"type": "boolean"}
    return {"type": "string", "enum": typ.split(":", 1)[1].split("|")}

def plan_json_schema(max_actions=8):
    """JSON Schema handed to llama.cpp so the model can only emit this shape."""
    props = {}
    for t in TOOLS.values():
        for name, (typ, _, _) in t["args"].items():
            props[name] = _arg_schema(typ)
    return {
        "type": "object",
        "properties": {
            "summary": {"type": "string"},
            "actions": {
                "type": "array", "maxItems": max_actions,
                "items": {
                    "type": "object",
                    "properties": {"action": {"type": "string", "enum": list(TOOLS)},
                                   "args": {"type": "object", "properties": props, "additionalProperties": False}},
                    "required": ["action", "args"], "additionalProperties": False,
                },
            },
        },
        "required": ["summary", "actions"], "additionalProperties": False,
    }
