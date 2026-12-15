"""The real status dot window (PySide6). Thin on purpose: colours and timing logic live in automation/dot.py.
The window is click-through and never takes focus, so typing and clicking go to the app you are working in."""
from PySide6.QtCore import QObject, QTimer, Qt, Signal
from PySide6.QtGui import QColor, QGuiApplication, QPainter
from PySide6.QtWidgets import QApplication, QWidget

from automation.dot import COLORS, GRAY, corner_position

class Bridge(QObject):
    update = Signal(object)

class DotWidget(QWidget):
    def __init__(self, size, corner, margin=6):
        super().__init__()
        self.size_px, self.corner, self.margin = size, corner, margin
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool |
                            Qt.WindowTransparentForInput | Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.resize(size, size)
        self.color = QColor(COLORS[GRAY])

    def place(self):
        g = QGuiApplication.primaryScreen().availableGeometry()
        x, y = corner_position(self.corner, (g.x(), g.y(), g.width(), g.height()), self.size_px, self.margin)
        self.move(x, y)

    def set_color(self, name):
        self.color = QColor(COLORS[name])
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(255, 255, 255, 230))                       # thin white ring: visible on dark and light screens
        p.drawEllipse(0, 0, self.size_px, self.size_px)
        p.setBrush(self.color)
        p.drawEllipse(2, 2, self.size_px - 4, self.size_px - 4)
        p.end()

class QtDotIndicator:
    visible = True

    def __init__(self, corner="bottom-right", size=18):
        self.app = QApplication.instance() or QApplication([])
        self.app.setQuitOnLastWindowClosed(False)
        self.model = None                                            # set by run_silent (shared with the feedback)
        self.widget = DotWidget(size, corner)
        self.bridge = Bridge()
        self.bridge.update.connect(self._on_update)
        self._keep_on_top = QTimer()
        self._keep_on_top.timeout.connect(self.widget.raise_)       # other always-on-top windows must not hide the dot
        self._keep_on_top.start(2000)
        self._poll = None

    def show(self, color=GRAY):
        self.widget.set_color(color)
        self.widget.place()
        self.widget.show()

    def push(self, update):
        self.bridge.update.emit(update)                              # safe from any thread

    def _on_update(self, update):
        if update.delay > 0:
            QTimer.singleShot(int(update.delay * 1000), lambda u=update: self._apply(u))
        else:
            self._apply(update)

    def _apply(self, update):
        if self.model is None or self.model.commit(update):
            self.widget.set_color(update.color)

    def run_until(self, event):
        """Runs the Qt event loop on the main thread until `event` (the quit hotkey) is set."""
        self._poll = QTimer()
        self._poll.timeout.connect(lambda: self.app.quit() if event.is_set() else None)
        self._poll.start(100)
        self.app.exec()

    def flash(self, color, seconds):
        """Show a colour for a few seconds, then return (used when MUTHU AI cannot start)."""
        self.show(color)
        QTimer.singleShot(int(seconds * 1000), self.app.quit)
        self.app.exec()

    def close(self):
        self._keep_on_top.stop()
        self.widget.hide()
        self.widget.close()
