"""One hotkey press = one run: scan screen -> find <<< >>> -> skip repeats -> plan -> safety + execute.

Guarantees:
  * single-flight: a second hotkey press while a run is active is ignored ("busy")
  * emergency stop: sets an Event that reaches the AI engine, the executor and the typer
  * the model is only loaded when there is real work (nothing found = no model load)
  * an instruction is remembered as done only when it really ran (declined/stopped/model-failed
    instructions can be retried with the next hotkey press)
  * text we type ourselves is remembered, so typed <<< >>> can never start a loop
"""
import threading, time
from dataclasses import dataclass, field

from ai_engine.base import AIError, StopRequested
from action_planner.planner import PlanError
from instruction_detector.detector import split_batch

class TrackingTyper:
    """Wraps a typer: everything typed is registered with the duplicate history first."""
    def __init__(self, inner, detector, history):
        self.inner, self.detector, self.history = inner, detector, history
    def type_text(self, text, cancel=None):
        self.history.mark_text_seen(self.detector, text)
        self.inner.type_text(text, cancel)

@dataclass
class ItemReport:
    text: str
    status: str                      # ok | failed | plan_error | stopped
    message: str
    summary: str = ""
    execution: object = None         # ExecutionReport

@dataclass
class RunReport:
    status: str                      # ok | partial | failed | nothing | busy | stopped | error
    message: str
    items: list = field(default_factory=list)
    found: int = 0
    duplicates: int = 0
    deferred: int = 0
    issues: list = field(default_factory=list)
    seconds: float = 0.0

    def render(self, include_output=True):
        lines = [f"[{self.status.upper()}] {self.message}"]
        for i in self.issues:
            lines.append(f"  note: {i}")
        for it in self.items:
            lines.append(f"- <<< {it.text[:80]} >>> -> {it.status}: {it.message}")
            if it.execution is not None:
                lines.extend("    " + l for l in it.execution.render(include_output).splitlines())
        return "\n".join(lines)

def _should_remember(report):
    if report is None or not report.results:
        return False
    if any(r.status in ("declined", "stopped") for r in report.results):
        return False
    # remember only what really ran ("done") or was refused by the safety layer ("denied"); a plain failure
    # (window not focused, disk error, model hiccup) stays retryable - silent mode has no "forget" button
    return any(r.status in ("done", "denied") for r in report.results)

class AssistantPipeline:
    def __init__(self, scanner, detector, history, planner, executor, cfg, prepare=None, listeners=None):
        self.scanner, self.detector, self.history = scanner, detector, history
        self.planner, self.executor, self.cfg = planner, executor, cfg
        self.prepare = prepare                  # called once there is work (loads the model)
        self.listeners = list(listeners or [])
        self.cancel = threading.Event()
        self._lock = threading.Lock()

    # ---------------------------------------------------------------- controls
    def stop(self):
        self.cancel.set()
        self._emit("stop_requested", {})

    def reset_history(self):
        self.history.clear()

    @property
    def busy(self):
        return self._lock.locked()

    def _emit(self, event, data):
        for fn in list(self.listeners):
            try:
                fn(event, data)
            except Exception:
                pass                              # a broken UI must never break a run

    def run_async(self, image=None, on_done=None):
        def work():
            rep = self.run_once(image)
            if on_done:
                on_done(rep)
        t = threading.Thread(target=work, daemon=True, name="muthu-run")
        t.start()
        return t

    # ---------------------------------------------------------------- the run
    def run_once(self, image=None):
        if not self._lock.acquire(blocking=False):
            return RunReport("busy", "Already working on a request. Press the stop hotkey to cancel it.")
        t0 = time.monotonic()
        self.cancel.clear()
        try:
            rep = self._run(image)
        except Exception as e:                    # last line of defence: report, never crash the service
            rep = RunReport("error", f"Unexpected error ({type(e).__name__}).")
        finally:
            self._lock.release()
        rep.seconds = round(time.monotonic() - t0, 2)
        self._emit("finished", {"report": rep})
        return rep

    def _run(self, image):
        self._emit("started", {})
        try:
            scan = self.scanner.scan(image) if image is not None else self.scanner.scan()
        except Exception as e:
            return RunReport("error", f"Screen scan failed: {e}")
        det = self.detector.find(scan.text)
        issues = [i.message + (f" ({i.snippet})" if i.snippet else "") for i in det.issues]
        new, dup = self.history.filter_new(det.instructions)
        batch, deferred = split_batch(new, self.cfg["max_instructions_per_scan"])
        self._emit("scanned", {"found": len(det.instructions), "new": len(batch)})
        base = dict(found=len(det.instructions), duplicates=len(dup), deferred=len(deferred), issues=issues)
        if not batch:
            why = "Nothing new to do." if det.instructions else "No <<< instruction >>> found on screen."
            return RunReport("nothing", why, **base)
        if self.prepare:
            try:
                self.prepare()
            except AIError as e:
                return RunReport("error", f"AI model not ready: {e}", **base)
        items = []
        for ins in batch:
            if self.cancel.is_set():
                items.append(ItemReport(ins.text, "stopped", "Stopped before it started."))
                break
            items.append(self._do_one(ins))
            if items[-1].status == "stopped":
                break
        ok = sum(1 for i in items if i.status == "ok")
        if any(i.status == "stopped" for i in items):
            status, msg = "stopped", "Stopped."
        elif ok == len(items):
            status, msg = "ok", f"Done: {ok} instruction(s)."
        elif ok:
            status, msg = "partial", f"{ok} of {len(items)} instruction(s) done."
        else:
            status, msg = "failed", "No instruction completed."
        if deferred:
            msg += f" {len(deferred)} more waiting - press the hotkey again."
        return RunReport(status, msg, items=items, **base)

    def _do_one(self, ins):
        self._emit("planning", {"instruction": ins.text})
        try:
            plan = self.planner.plan(ins.text, self.cancel)
        except StopRequested:
            return ItemReport(ins.text, "stopped", "Stopped while planning.")
        except (PlanError, AIError) as e:
            return ItemReport(ins.text, "plan_error", str(e))          # not remembered: can be retried
        if not plan.actions:
            return ItemReport(ins.text, "plan_error", "The AI found nothing to do.", plan.summary)
        self._emit("executing", {"instruction": ins.text, "summary": plan.summary})
        report = self.executor.execute_plan(plan, self.cancel)
        if _should_remember(report):
            self.history.mark_done(ins)
        if self.cancel.is_set() or any(r.status == "stopped" for r in report.results):
            status = "stopped"                 # emergency stop wins, even if it surfaced as a denied confirmation
        else:
            status = "ok" if report.ok else "failed"
        item = ItemReport(ins.text, status, plan.summary or status, plan.summary, report)
        self._emit("item_done", {"item": item})
        return item
