"""Silent mode has no window, so the computer tells you what happened with short beeps (Windows) and log files.

  1 short high beep ........ key received, scanning
  2 rising beeps ........... done
  1 long low beep .......... nothing to do (no <<< >>> on screen, or already done)
  3 quick low beeps ........ failed / blocked / error (read logs/last_result.txt)
  2 falling beeps .......... stopped
  2 very short mid beeps ... busy (still working on the last one)
  3 rising beeps ........... MUTHU AI is ready      3 falling beeps ... MUTHU AI closed
  2 long low beeps ......... could not start (read logs/silent.log)
Beeps are played by a small background thread so they never slow down a hotkey."""
import os, queue, threading, time

PATTERNS = {
    "ack": [(1000, 70)],
    "success": [(900, 90), (1300, 120)],
    "nothing": [(400, 300)],
    "fail": [(300, 150), (300, 150), (300, 150)],
    "stopped": [(900, 90), (500, 160)],
    "busy": [(600, 60), (600, 60)],
    "ready": [(700, 80), (1000, 80), (1400, 120)],
    "quit": [(1400, 80), (1000, 80), (700, 120)],
    "startup_error": [(250, 400), (250, 400)],
}
STATUS_TO_PATTERN = {"ok": "success", "nothing": "nothing", "stopped": "stopped",
                     "partial": "fail", "failed": "fail", "error": "fail"}

def winsound_player():
    """Returns fn(freq, ms) on Windows, else None (no sound; the log files still work)."""
    if os.name != "nt":
        return None
    import winsound
    return winsound.Beep

class Beeper:
    def __init__(self, player=None, enabled=True, threaded=True, gap=0.03, sleep=time.sleep):
        self.player = player if player is not None else (winsound_player() if enabled else None)
        self.enabled, self.gap, self._sleep = enabled and self.player is not None, gap, sleep
        self._q, self._thread = queue.Queue(), None
        if self.enabled and threaded:
            self._thread = threading.Thread(target=self._worker, daemon=True, name="muthu-beeps")
            self._thread.start()
        self._threaded = threaded

    def play(self, name):
        if not self.enabled or name not in PATTERNS:
            return
        if self._threaded:
            self._q.put(name)
        else:
            self._play_now(name)

    def _play_now(self, name):
        for freq, ms in PATTERNS[name]:
            try:
                self.player(freq, ms)
            except Exception:                 # no sound device, locked-down PC ... never break a run for a beep
                return
            self._sleep(self.gap)

    def _worker(self):
        while True:
            name = self._q.get()
            try:
                if name is None:
                    return
                self._play_now(name)
            finally:
                self._q.task_done()

    def drain(self):
        """Wait until queued beeps have been played."""
        if self._threaded and self.enabled:
            self._q.join()

    def close(self):
        self.drain()
        if self._thread:
            self._q.put(None)

class SilentFeedback:
    """Pipeline listener: pipeline events -> beeps + log + logs/last_result.txt."""
    def __init__(self, beeper, log, last_result_path):
        self.beeper, self.log, self.last_result_path = beeper, log, last_result_path
        self._stop_beeped = False

    def __call__(self, event, data):
        if event == "started":
            self._stop_beeped = False
            self.beeper.play("ack"); self.log("scan started")
        elif event == "scanned":
            self.log(f"screen scanned: {data['found']} instruction(s), {data['new']} new")
        elif event == "planning":
            self.log(f"planning: {data['instruction']}")
        elif event == "executing":
            self.log(f"running: {data.get('summary') or 'plan'}")
        elif event == "stop_requested":
            self._stop_beeped = True
            self.beeper.play("stopped"); self.log("stop key pressed")
        elif event == "finished":
            rep = data["report"]
            text = rep.render()
            self.log(text)
            try:
                with open(self.last_result_path, "w", encoding="utf-8") as f:
                    f.write(time.strftime("%Y-%m-%d %H:%M:%S") + "\n" + text + "\n")
            except OSError:
                pass
            pattern = STATUS_TO_PATTERN.get(rep.status, "fail")
            if not (pattern == "stopped" and self._stop_beeped):      # the stop key already beeped
                self.beeper.play(pattern)
