"""MUTHU AI entry point. Phase 1: environment + model check (CLI)."""
import argparse, json, sys
from config import settings
from core import system_check
from ai_engine import model_selector
from ai_engine import factory
from ai_engine.base import AIError
from ai_engine.json_utils import extract_json
from action_planner.planner import ActionPlanner, PlanError

def main(argv=None):
    ap = argparse.ArgumentParser(prog="MUTHU AI")
    ap.add_argument("--check", action="store_true", help="Run system compatibility check")
    ap.add_argument("--ai-test", metavar="PROMPT", help="Load the local model and answer PROMPT (real inference test)")
    ap.add_argument("--plan", metavar="INSTRUCTION", help="Plan actions for INSTRUCTION with the local model (nothing is executed)")
    ap.add_argument("--json", action="store_true", help="Output JSON")
    args = ap.parse_args(argv)
    cfg = settings.load()
    report = system_check.build_report(settings.APP_ROOT)
    model, reason = model_selector.select_model(
        report["ram_available_gb"], settings.APP_ROOT / cfg["models_dir"], cfg["model_override"])
    report["model"] = model["id"] if model else None
    report["ai_backends"] = factory.detect_backends(settings.APP_ROOT)
    report["model_reason"] = reason
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print("=== MUTHU AI - System Check ===")
        for k in ("os", "arch", "python", "display_server", "cpu_cores", "ram_total_gb", "ram_available_gb"):
            print(f"{k:18}: {report[k]}")
        s = report["storage"]
        print(f"{'storage':18}: {s['free_gb']}/{s['total_gb']} GB free ({s['filesystem']})")
        print(f"{'tesseract':18}: {report['tesseract'] or 'NOT FOUND'}")
        print(f"{'model':18}: {report['model'] or 'NONE'} - {reason}")
        b = report["ai_backends"]
        print(f"{'ai backend':18}: server={b['server'] or 'NO'} python={'yes' if b['python'] else 'NO'}")
        for w in report["warnings"]:
            print("WARNING:", w)
    if args.ai_test:
        return run_ai_test(cfg, report, args.ai_test)
    if args.plan:
        return run_plan(cfg, report, args.plan)
    return 0

def run_plan(cfg, report, instruction):
    try:
        engine, model, backend = factory.create_engine(settings.APP_ROOT, cfg, report["ram_available_gb"], report["cpu_cores"])
        print(f"Loading {model['id']} via {backend} ...")
        engine.load()
        try:
            plan = ActionPlanner(engine, cfg["plan_max_actions"], cfg["ai_max_tokens"], cfg["ai_code_max_tokens"],
                                 cfg["ai_temperature"]).plan(instruction)
        finally:
            engine.unload()
        print("SUMMARY:", plan.summary)
        for a in plan.actions:
            print(" -", a["action"], a["args"], "(needs confirmation)" if a["destructive"] else "")
        if not plan.actions:
            print(" (no actions)")
        return 0
    except (AIError, PlanError) as e:
        print("PLAN ERROR:", e)
        return 2

def run_ai_test(cfg, report, prompt):
    schema = {"type": "object", "properties": {"answer": {"type": "string"}}, "required": ["answer"]}
    msgs = [{"role": "system", "content": 'Reply ONLY with JSON like {"answer": "..."}.'},
            {"role": "user", "content": prompt}]
    try:
        engine, model, backend = factory.create_engine(settings.APP_ROOT, cfg, report["ram_available_gb"], report["cpu_cores"])
        print(f"Loading {model['id']} via {backend} ...")
        engine.load()
        try:
            r = engine.generate(msgs, cfg["ai_max_tokens"], schema, temperature=cfg["ai_temperature"])
        finally:
            engine.unload()
        print("RAW:", r.text)
        print("JSON:", extract_json(r.text))
        print(f"{r.tokens} chunks in {r.seconds}s ({r.tokens / max(r.seconds, 0.01):.1f}/s)")
        return 0
    except AIError as e:
        print("AI ERROR:", e)
        return 2

if __name__ == "__main__":
    sys.exit(main())
