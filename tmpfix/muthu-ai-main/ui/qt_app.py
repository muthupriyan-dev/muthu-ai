"""PySide6 front-end. Thin on purpose: all logic lives in ui/controller.py.

Rules kept here:
  * worker threads never touch widgets - they only emit Bridge signals (Qt queues them to the GUI thread)
  * everything that may come from the screen or the AI is shown as PLAIN text (QLabel would otherwise sniff HTML)
  * the confirmation dialog defaults to DENY, auto-denies on timeout, and closes itself on emergency stop
"""
import sys
from pathlib import Path

from PySide6.QtCore import QObject, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QAction, QColor, QDesktopServices, QFont, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (QApplication, QDialog, QHBoxLayout, QLabel, QMainWindow, QMenu, QMessageBox,
                               QPlainTextEdit, QPushButton, QSystemTrayIcon, QVBoxLayout, QWidget)

STATE_COLORS = {"idle": "#2e7d32", "scanning": "#1565c0", "planning": "#1565c0", "executing": "#1565c0",
                "waiting": "#ef6c00", "stopping": "#c62828"}

def make_icon(color="#1565c0"):
    pix = QPixmap(64, 64)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing)
    p.setBrush(QColor(color)); p.setPen(Qt.NoPen)
    p.drawEllipse(2, 2, 60, 60)
    p.setPen(QColor("white")); p.setFont(QFont("Sans", 28, QFont.Bold))
    p.drawText(pix.rect(), Qt.AlignCenter, "M")
    p.end()
    return QIcon(pix)

class Bridge(QObject):
    state = Signal(str, str)
    log = Signal(str)
    confirm = Signal(object)
    confirm_cancel = Signal(int)

class ConfirmDialog(QDialog):
    def __init__(self, pending, parent=None):
        super().__init__(parent)
        self.pending = pending
        self.setWindowTitle("MUTHU AI - please confirm")
        self.setModal(True)
        self.setWindowFlag(Qt.WindowStaysOnTopHint, True)
        self.resize(460, 260)
        lay = QVBoxLayout(self)
        title = QLabel(pending.title)
        title.setTextFormat(Qt.PlainText)
        title.setWordWrap(True)
        title.setStyleSheet("font-weight: bold; font-size: 15px;")
        lay.addWidget(title)
        details = QPlainTextEdit("\n".join(pending.details))
        details.setReadOnly(True)
        lay.addWidget(details)
        self.countdown = QLabel("")
        self.countdown.setTextFormat(Qt.PlainText)
        lay.addWidget(self.countdown)
        row = QHBoxLayout()
        self.allow = QPushButton("Allow")
        self.deny = QPushButton("Deny")
        self.allow.setAutoDefault(False)          # Enter / Space must never mean "allow"
        self.deny.setDefault(True)
        self.allow.clicked.connect(self.accept)
        self.deny.clicked.connect(self.reject)
        row.addWidget(self.allow); row.addWidget(self.deny)
        lay.addLayout(row)
        self.remaining = int(pending.timeout)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(1000)
        self._tick(first=True)
        self.deny.setFocus()

    def _tick(self, first=False):
        if not first:
            self.remaining -= 1
        self.countdown.setText(f"No answer in {max(self.remaining, 0)} s = Deny")
        if self.remaining <= 0:
            self.reject()

class MainWindow(QMainWindow):
    def __init__(self, controller, bridge):
        super().__init__()
        self.ctl, self.bridge = controller, bridge
        self.tray = None
        self.tray_quit = False
        self._dialog = None
        self.setWindowTitle("MUTHU AI")
        self.setWindowIcon(make_icon())
        self.resize(560, 520)

        root = QWidget()
        self.setCentralWidget(root)
        lay = QVBoxLayout(root)
        self.status = QLabel("Ready")
        self.status.setTextFormat(Qt.PlainText)
        self.status.setAlignment(Qt.AlignCenter)
        self.status.setMinimumHeight(56)
        lay.addWidget(self.status)

        row = QHBoxLayout()
        self.run_btn = QPushButton("Scan screen now")
        self.stop_btn = QPushButton("STOP")
        self.stop_btn.setStyleSheet("background:#c62828; color:white; font-weight:bold;")
        self.run_btn.clicked.connect(lambda *_: self.ctl.run_now())
        self.stop_btn.clicked.connect(lambda *_: self.ctl.stop())
        row.addWidget(self.run_btn, 3); row.addWidget(self.stop_btn, 1)
        lay.addLayout(row)

        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(int(self.ctl.cfg.get("ui_log_lines", 500)))
        for line in self.ctl.log_lines:
            self.log.appendPlainText(line)
        lay.addWidget(self.log, 1)

        info = self.ctl.info()
        self.info = QLabel(f"Run: {info['hotkey']}   Stop: {info['stop_hotkey']}   Typing: {info['typing']}")
        self.info.setTextFormat(Qt.PlainText)
        self.info.setWordWrap(True)
        lay.addWidget(self.info)

        row2 = QHBoxLayout()
        clear = QPushButton("Forget remembered instructions")
        clear.clicked.connect(lambda *_: self.ctl.clear_remembered())
        folder = QPushButton("Open workspace folder")
        folder.clicked.connect(lambda *_: self.open_workspace())
        row2.addWidget(clear); row2.addWidget(folder)
        lay.addLayout(row2)

        bridge.state.connect(self.on_state)
        bridge.log.connect(self.log.appendPlainText)
        bridge.confirm.connect(self.on_confirm)
        bridge.confirm_cancel.connect(self.on_confirm_cancel)
        self.on_state(self.ctl.state, "Ready")

    # ---------------------------------------------------------------- slots (GUI thread)
    def on_state(self, state, text):
        color = STATE_COLORS.get(state, "#555555")
        self.status.setText(text)
        self.status.setStyleSheet(f"background:{color}; color:white; font-size:18px; font-weight:bold; border-radius:8px;")
        self.run_btn.setEnabled(state == "idle")
        if self.tray:
            self.tray.setIcon(make_icon(color))
            self.tray.setToolTip(f"MUTHU AI - {text}")

    def on_confirm(self, pending):
        self.show(); self.raise_(); self.activateWindow()
        self._dialog = ConfirmDialog(pending, self)
        allowed = self._dialog.exec() == QDialog.Accepted
        self._dialog = None
        self.ctl.answer_confirm(pending.id, allowed)      # no-op if it already timed out / was cancelled

    def on_confirm_cancel(self, pid):
        if self._dialog is not None and self._dialog.pending.id == pid:
            self._dialog.reject()

    def open_workspace(self):
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.ctl.workspace_path())))

    # ---------------------------------------------------------------- tray / closing
    def setup_tray(self, app):
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        self.tray = QSystemTrayIcon(make_icon(), self)
        menu = QMenu()
        for label, fn in (("Show", self.show), ("Scan screen now", self.ctl.run_now), ("Stop", self.ctl.stop),
                          ("Quit", lambda: self.quit_app(app))):
            act = QAction(label, self)
            act.triggered.connect(lambda *_, f=fn: f())
            menu.addAction(act)
        self.tray.setContextMenu(menu)
        self.tray.setToolTip("MUTHU AI - Ready")
        self.tray.show()

    def quit_app(self, app):
        self.tray_quit = True
        self.ctl.shutdown()
        app.quit()

    def closeEvent(self, event):
        if self.tray is not None and not self.tray_quit:
            event.ignore()
            self.hide()                                  # keep hotkeys alive in the tray
        else:
            event.accept()                               # no tray: closing the window quits (run_ui shuts down)

def run_ui(controller):
    app = QApplication.instance() or QApplication(sys.argv)
    bridge = Bridge()
    controller.subscribe(lambda kind, payload: {
        "state": lambda: bridge.state.emit(*payload),
        "log": lambda: bridge.log.emit(payload),
        "confirm": lambda: bridge.confirm.emit(payload),
        "confirm_cancel": lambda: bridge.confirm_cancel.emit(payload),
    }.get(kind, lambda: None)())
    win = MainWindow(controller, bridge)
    win.setup_tray(app)
    app.setQuitOnLastWindowClosed(win.tray is None)      # with a tray icon the app keeps running when the window closes
    problem = controller.start_hotkeys()
    win.show()
    if problem:
        QMessageBox.information(win, "MUTHU AI", problem + "\n\nThe buttons in this window still work.")
    code = app.exec()
    controller.shutdown()
    return code
