"""Silent mode has no window, so the status dot (automation/dot.py) and two log files tell you what happened:
logs/silent.log (everything) and logs/last_result.txt (the last run, human readable)."""
import time

class SilentFeedback:
    """Pipeline listener: pipeline events -> log + logs/last_result.txt + the dot."""
    def __init__(self, log, last_result_path, model, indicator):
        self.log, self.last_result_path, self.model, self.indicator = log, last_result_path, model, indicator

    def __call__(self, event, data):
        if event == "started":
            self.log("scan started")
        elif event == "scanned":
            self.log(f"screen scanned: {data['found']} instruction(s), {data['new']} new")
        elif event == "planning":
            self.log(f"planning: {data['instruction']}")
        elif event == "executing":
            self.log(f"running: {data.get('summary') or 'plan'}")
        elif event == "stop_requested":
            self.log("stop key pressed")
        elif event == "finished":
            try:
                text = data["report"].render(include_output=False)      # logs on the USB never hold file contents
            except TypeError:
                text = data["report"].render()
            self.log(text)
            try:
                with open(self.last_result_path, "w", encoding="utf-8") as f:
                    f.write(time.strftime("%Y-%m-%d %H:%M:%S") + "\n" + text + "\n")
            except OSError:
                pass
        update = self.model.on_event(event, data)
        if update is not None:
            self.indicator.push(update)
