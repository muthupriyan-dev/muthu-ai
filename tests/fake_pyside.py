"""A tiny stand-in for PySide6 so ui/qt_app.py can be smoke-tested where Qt is not installed.
It only proves OUR code runs (no typos, signals wired, dialog logic). It cannot prove the real Qt API names are right."""
import sys, types
from unittest.mock import MagicMock

class _Meta(type):
    def __getattr__(cls, name):                       # QFont.Bold, QPainter.Antialiasing ...
        if name.startswith("__"): raise AttributeError(name)
        return MagicMock(name=name)

class _Bound:
    def __init__(self): self.slots = []
    def connect(self, fn): self.slots.append(fn)
    def emit(self, *a):
        for f in list(self.slots): f(*a)

class Signal:
    def __init__(self, *types): pass
    def __set_name__(self, owner, name): self.name = name
    def __get__(self, obj, owner=None):
        return self if obj is None else obj.__dict__.setdefault("_sig_" + self.name, _Bound())

class _Obj(metaclass=_Meta):
    def __init__(self, *a, **k): self._mock = MagicMock()
    def __getattr__(self, name):
        if name.startswith("__") or name == "_mock": raise AttributeError(name)
        m = getattr(self._mock, name)
        return m

def _sig_attr(name):
    return property(lambda self: self.__dict__.setdefault("_sig_" + name, _Bound()))

class QObject(_Obj): pass
class QWidget(_Obj): pass
class QMainWindow(QWidget): pass
class QLayout(_Obj): pass
class QVBoxLayout(QLayout): pass
class QHBoxLayout(QLayout): pass
class QMenu(_Obj): pass
class QAction(_Obj):
    triggered = _sig_attr("triggered")
class QLabel(_Obj):
    def __init__(self, text="", *a): super().__init__(); self._text = text
    def setText(self, t): self._text = t
    def text(self): return self._text
class QPushButton(QLabel):
    clicked = _sig_attr("clicked")
    def __init__(self, text="", *a): super().__init__(text); self.enabled = True
    def setEnabled(self, v): self.enabled = v
class QPlainTextEdit(_Obj):
    def __init__(self, text="", *a): super().__init__(); self.lines = [text] if text else []
    def appendPlainText(self, t): self.lines.append(t)
    def setReadOnly(self, v): pass
class QTimer(_Obj):
    timeout = _sig_attr("timeout")
    @staticmethod
    def singleShot(ms, fn): fn()                 # fires at once so delayed updates can be tested
class QDialog(QWidget):
    Accepted, Rejected = 1, 0
    exec_result = 1
    shown = []
    def __init__(self, *a, **k): super().__init__(); self.result = None; QDialog.shown.append(self)
    def accept(self): self.result = 1
    def reject(self): self.result = 0
    def exec(self): return QDialog.exec_result if self.result is None else self.result
class QSystemTrayIcon(QWidget):
    available = True
    @staticmethod
    def isSystemTrayAvailable(): return QSystemTrayIcon.available
class QMessageBox(_Obj):
    shown = []
    @staticmethod
    def information(*a): QMessageBox.shown.append(a)
class QApplication(_Obj):
    _inst = None
    def __init__(self, argv=None): super().__init__(); QApplication._inst = self; self.quit_calls = 0
    @staticmethod
    def instance(): return QApplication._inst
    def exec(self): return 0
    def quit(self): self.quit_calls += 1
class QUrl(_Obj):
    @staticmethod
    def fromLocalFile(p): return ("file", p)
class QDesktopServices(_Obj):
    opened = []
    @staticmethod
    def openUrl(u): QDesktopServices.opened.append(u)
class QPixmap(_Obj): pass
class QGuiApplication(_Obj): pass
class QPainter(_Obj): pass
class QColor(_Obj): pass
class QFont(_Obj): pass
class QIcon(_Obj): pass
class _Qt(MagicMock): pass

def install():
    mods = {"PySide6": types.ModuleType("PySide6"), "PySide6.QtCore": types.ModuleType("PySide6.QtCore"),
            "PySide6.QtGui": types.ModuleType("PySide6.QtGui"), "PySide6.QtWidgets": types.ModuleType("PySide6.QtWidgets")}
    for n in ("QObject", "QTimer", "QUrl", "Signal"):
        setattr(mods["PySide6.QtCore"], n, globals()[n])
    mods["PySide6.QtCore"].Qt = MagicMock(name="Qt")
    for n in ("QAction", "QColor", "QDesktopServices", "QFont", "QGuiApplication", "QIcon", "QPainter", "QPixmap"):
        setattr(mods["PySide6.QtGui"], n, globals()[n])
    for n in ("QApplication", "QDialog", "QHBoxLayout", "QLabel", "QMainWindow", "QMenu", "QMessageBox",
              "QPlainTextEdit", "QPushButton", "QSystemTrayIcon", "QVBoxLayout", "QWidget"):
        setattr(mods["PySide6.QtWidgets"], n, globals()[n])
    saved = {k: sys.modules.get(k) for k in list(mods) + ["ui.qt_app", "ui.dot_qt"]}
    sys.modules.update(mods); sys.modules.pop("ui.qt_app", None); sys.modules.pop("ui.dot_qt", None)
    def restore():
        for k, v in saved.items():
            if v is None: sys.modules.pop(k, None)
            else: sys.modules[k] = v
    return restore
