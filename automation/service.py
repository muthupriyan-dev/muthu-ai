"""Wires everything together for hotkey mode (and for the one-shot CLI runs)."""
import threading
from pathlib import Path

from ai_engine import factory
from ai_engine.base import LLMEngine
from action_planner.planner import ActionPlanner
from action_executor import build_executor
from instruction_detector.detector import InstructionDetector
from instruction_detector.history import InstructionHistory
from safety import cli_confirm, deny_all
from screen_scanner.scanner import ScreenScanner
from .hotkeys import HotkeyManager
from .pipeline import AssistantPipeline, TrackingTyper
from .typer import create_typer

class LazyEngine(LLMEngine):
    """Creates and loads the model on first use, so starting the service is instant and RAM-free."""
    def __init__(self, create):
        self._create, self._engine, self._lock = create, None, threading.Lock()
    @property
    def loaded(self):
        return self._engine is not None
    def load(self):
        with self._lock:
            if self._engine is None:
                engine = self._create()
                engine.load()
                self._engine = engine
    def generate(self, *a, **kw):
        self.load()
        return self._engine.generate(*a, **kw)
    def unload(self):
        with self._lock:
            if self._engine is not None:
                self._engine.unload()
                self._engine = None

def print_listener(event, data):
    if event == "scanned":
        print(f"[scan] {data['found']} instruction(s) found, {data['new']} new")
    elif event == "planning":
        print(f"[plan] {data['instruction'][:80]}")
    elif event == "executing":
        print(f"[run ] {data.get('summary') or 'executing'}")
    elif event == "stop_requested":
        print("[stop] emergency stop pressed")
    elif event == "finished":
        print(data["report"].render())

def build_pipeline(cfg, app_root, system_report, confirm=None, typer=None, scanner=None, listeners=None, engine_factory=None):
    """Returns (pipeline, lazy_engine, typer_reason)."""
    app_root = Path(app_root)
    lazy = LazyEngine(engine_factory or (lambda: factory.create_engine(app_root, cfg, system_report["ram_available_gb"],
                                                                       system_report["cpu_cores"])[0]))
    detector = InstructionDetector(cfg["max_instruction_chars"])
    history = InstructionHistory(cfg["duplicate_window_seconds"])
    planner = ActionPlanner(lazy, cfg["plan_max_actions"], cfg["ai_max_tokens"], cfg["ai_code_max_tokens"],
                            cfg["ai_temperature"], max_instruction_chars=cfg["max_instruction_chars"])
    reason = "custom"
    if typer is None:
        typer, reason = create_typer(cfg)
    if typer is not None:
        typer = TrackingTyper(typer, detector, history)
    executor = build_executor(cfg, app_root, confirm=confirm or deny_all, typer=typer,
                              code_generator=planner.generate_code)
    scanner = scanner or ScreenScanner(app_root, monitor=cfg["capture_monitor"], lang=cfg["ocr_lang"])
    pipeline = AssistantPipeline(scanner, detector, history, planner, executor, cfg,
                                 prepare=lazy.load, listeners=listeners)
    return pipeline, lazy, reason

class AssistantService:
    def __init__(self, pipeline, hotkeys, lazy_engine=None):
        self.pipeline, self.hotkeys, self.lazy = pipeline, hotkeys, lazy_engine
    def start(self):
        self.hotkeys.start()
    def wait(self):
        self.hotkeys.join()
    def stop(self):
        self.hotkeys.stop()
        self.pipeline.stop()
        if self.lazy:
            self.lazy.unload()

def build_service(cfg, app_root, system_report, listener_factory=None, listeners=None, on_run=None,
                  extra_hotkeys=None, console=True, **kw):
    """console=False (silent mode): no terminal prompts, so destructive actions are refused instead of asked."""
    confirm = cli_confirm if (console and cfg.get("service_confirm") == "console") else deny_all
    pipeline, lazy, reason = build_pipeline(cfg, app_root, system_report, confirm=confirm,
                                            listeners=listeners if listeners is not None else [print_listener], **kw)
    hotkeys = HotkeyManager(cfg["hotkey"], cfg["emergency_stop_hotkey"], on_run=on_run or pipeline.run_once,
                            on_stop=pipeline.stop, listener_factory=listener_factory, extra=extra_hotkeys)
    return AssistantService(pipeline, hotkeys, lazy), reason
