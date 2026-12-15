"""Instruction text -> validated Plan, using the local model."""
import re
from ai_engine.base import AIError, StopRequested
from ai_engine.json_utils import extract_json
from instruction_detector.detector import clean_text
from .prompts import planner_messages, code_messages
from .schema import plan_json_schema
from .validator import validate_plan, PlanValidationError

class PlanError(RuntimeError):
    pass

_FENCE = re.compile(r"```[ \t]*[\w+#.-]*[ \t]*\r?\n(.*?)```", re.S)

def strip_code_fences(text):
    m = _FENCE.search(text)
    return (m.group(1) if m else text).strip("\n").rstrip()

class ActionPlanner:
    def __init__(self, engine, max_actions=8, max_tokens=512, code_max_tokens=1024,
                 temperature=0.1, max_attempts=2, max_instruction_chars=500):
        self.engine, self.max_actions = engine, max_actions
        self.max_tokens, self.code_max_tokens = max_tokens, code_max_tokens
        self.temperature, self.max_attempts = temperature, max_attempts
        self.max_instruction_chars = max_instruction_chars

    def plan(self, instruction, cancel=None):
        instruction = clean_text(instruction)
        if not instruction:
            raise PlanError("Empty instruction.")
        if len(instruction) > self.max_instruction_chars:
            raise PlanError("Instruction is too long.")
        messages = planner_messages(instruction)
        schema = plan_json_schema(self.max_actions)
        last_error = ""
        for attempt in range(self.max_attempts):
            result = self.engine.generate(messages, self.max_tokens, schema, cancel, self.temperature)
            try:
                plan = validate_plan(extract_json(result.text), self.max_actions)
                plan.raw = result.text
                return plan
            except StopRequested:
                raise
            except (AIError, PlanValidationError) as e:
                last_error = str(e)
                messages = messages + [
                    {"role": "assistant", "content": result.text[:2000]},
                    {"role": "user", "content": f"That plan was invalid: {last_error}. "
                                                "Reply again with ONLY the corrected JSON plan."}]
        raise PlanError(f"Model could not produce a valid plan: {last_error}")

    def generate_code(self, language, task, cancel=None):
        """Second step for generate_code actions: free-text code, no JSON escaping needed."""
        result = self.engine.generate(code_messages(language, task), self.code_max_tokens, None, cancel, self.temperature)
        if getattr(result, "truncated", False):
            raise PlanError("The generated code was cut off by the token limit. Ask for something smaller, "
                            "or raise \"ai_code_max_tokens\" in config/user_settings.json.")
        code = strip_code_fences(result.text)
        if not code.strip():
            raise PlanError("Model returned no code.")
        return code
