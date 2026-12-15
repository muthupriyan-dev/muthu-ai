"""MUTHU AI entry point. Phase 1: environment + model check (CLI)."""
import argparse, json, sys
from config import settings
from core.version import __version__
from core import system_check
from ai_engine import model_selector
from ai_engine import factory
from ai_engine.base import AIError
from ai_engine.json_utils import extract_json
from action_planner.planner import ActionPlanner, PlanError
from action_planner.validator import validate_plan, PlanValidationError
from action_executor import build_executor
from safety import cli_confirm
from automation.hotkeys import HotkeyError

def main(argv=None):
    ap = argparse.ArgumentParser(prog="MUTHU AI")
    ap.add_argument("--check", action="store_true", help="Run system compatibility check")
    ap.add_argument("--ai-test", metavar="PROMPT", help="Load the local model and answer PROMPT (real inference test)")
    ap.add_argument("--plan", metavar="INSTRUCTION", help="Plan actions for INSTRUCTION with the local model (nothing is executed)")
    ap.add_argument("--run", metavar="INSTRUCTION", help="Plan with the local model, then EXECUTE (asks before destructive actions)")
    ap.add_argument("--run-plan", metavar="FILE", help="Execute a JSON plan file ('-' = stdin). No AI model needed; good for testing the executor")
    ap.add_argument("--once", action="store_true", help="Scan the live screen ONCE, run any <<< >>> instructions, then exit")
    ap.add_argument("--once-image", metavar="FILE", help="Same as --once but reads a screenshot file instead of the live screen")
    ap.add_argument("--ui", action="store_true", help="Open the MUTHU AI window (needs PySide6 and a desktop)")
    ap.add_argument("--service", action="store_true", help="Hotkey mode in a terminal (hotkeys are in settings)")
    ap.add_argument("--silent", action="store_true", help="Silent hotkey mode: no window, no console; a status dot in a screen corner + logs/silent.log (use Start_MUTHU_AI_Silent.bat)")
    ap.add_argument("--json", action="store_true", help="Output JSON")
    ap.add_argument("--version", action="version", version=f"MUTHU AI {__version__}")
    args = ap.parse_args(argv)
    try:
        cfg = settings.load()
    except ValueError as e:
        print("SETTINGS ERROR:", e)
        return 2
    for w in settings.LAST_WARNINGS:
        print("SETTINGS WARNING:", w)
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
    if args.run:
        return run_instruction(cfg, report, args.run)
    if args.run_plan:
        return run_plan_file(cfg, args.run_plan)
    if args.once or args.once_image:
        return run_once_cli(cfg, report, args.once_image)
    if args.service:
        return run_service(cfg, report)
    if args.ui:
        return run_ui_cli(cfg, report)
    if args.silent:
        from automation.silent import run_silent
        return run_silent(cfg, settings.APP_ROOT, report)
    return 0

def run_ui_cli(cfg, report):
    try:
        from ui.qt_app import run_ui
    except ImportError as e:
        print("UI ERROR: PySide6 is not installed or cannot load (", e, ")\n  Fix: pip install PySide6  (needs a desktop, not Termux)")
        return 2
    from ui.controller import build_controller
    return run_ui(build_controller(cfg, settings.APP_ROOT, report))

def run_once_cli(cfg, report, image_path):
    from automation.service import build_pipeline, print_listener
    from screen_scanner.ocr import OcrError
    image = None
    try:
        if image_path:
            from PIL import Image
            image = Image.open(image_path).convert("RGB")
        pipeline, lazy, reason = build_pipeline(cfg, settings.APP_ROOT, report, confirm=cli_confirm)
    except (OSError, OcrError, ImportError) as e:
        print("START ERROR:", e)
        return 2
    try:
        result = pipeline.run_once(image)
    finally:
        lazy.unload()
    print(result.render())
    return 0 if result.status in ("ok", "nothing") else 1

def run_service(cfg, report):
    from automation.service import build_service
    from screen_scanner.ocr import OcrError
    try:
        service, typer_reason = build_service(cfg, settings.APP_ROOT, report)
        service.start()
    except (HotkeyError, OcrError, ImportError) as e:
        print("SERVICE ERROR:", e)
        return 2
    print(f"MUTHU AI is running. Typing backend: {typer_reason}")
    print(f"  {cfg['hotkey']} = scan screen and run <<< instructions >>>")
    print(f"  {cfg['emergency_stop_hotkey']} = emergency stop      Ctrl+C = quit")
    if cfg.get("service_confirm") != "console":
        print("  Destructive actions (delete/overwrite/replace) are DENIED in hotkey mode until the Phase 8 UI.")
    try:
        service.wait()
    except KeyboardInterrupt:
        pass
    finally:
        service.stop()
    return 0

def run_plan_file(cfg, path):
    try:
        text = sys.stdin.read() if path == "-" else open(path, encoding="utf-8").read()
        plan = validate_plan(json.loads(text), cfg["plan_max_actions"])
    except (OSError, ValueError, PlanValidationError) as e:
        print("PLAN FILE ERROR:", e)
        return 2
    executor = build_executor(cfg, settings.APP_ROOT, confirm=cli_confirm)
    report = executor.execute_plan(plan)
    print(report.render())
    return 0 if report.ok else 1

def run_instruction(cfg, report, instruction):
    try:
        engine, model, backend = factory.create_engine(settings.APP_ROOT, cfg, report["ram_available_gb"], report["cpu_cores"])
        print(f"Loading {model['id']} via {backend} ...")
        engine.load()
        try:
            planner = ActionPlanner(engine, cfg["plan_max_actions"], cfg["ai_max_tokens"], cfg["ai_code_max_tokens"],
                                    cfg["ai_temperature"])
            plan = planner.plan(instruction)
            print("SUMMARY:", plan.summary)
            executor = build_executor(cfg, settings.APP_ROOT, confirm=cli_confirm, code_generator=planner.generate_code)
            result = executor.execute_plan(plan)
        finally:
            engine.unload()
        print(result.render())
        return 0 if result.ok else 1
    except (AIError, PlanError) as e:
        print("RUN ERROR:", e)
        return 2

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
