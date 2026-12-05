"""MUTHU AI entry point. Phase 1: environment + model check (CLI)."""
import argparse, json, sys
from config import settings
from core import system_check
from ai_engine import model_selector

def main(argv=None):
    ap = argparse.ArgumentParser(prog="MUTHU AI")
    ap.add_argument("--check", action="store_true", help="Run system compatibility check")
    ap.add_argument("--json", action="store_true", help="Output JSON")
    args = ap.parse_args(argv)
    cfg = settings.load()
    report = system_check.build_report(settings.APP_ROOT)
    model, reason = model_selector.select_model(
        report["ram_available_gb"], settings.APP_ROOT / cfg["models_dir"], cfg["model_override"])
    report["model"] = model["id"] if model else None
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
        for w in report["warnings"]:
            print("WARNING:", w)
    return 0

if __name__ == "__main__":
    sys.exit(main())
