"""Phase 2: screen capture. Returns PIL images in real (physical) pixels."""
import platform

class CaptureError(RuntimeError):
    pass

def _make_dpi_aware():
    """Windows: without this, scaled displays (125%/150%) give cropped/blurry captures."""
    if platform.system() == "Windows":
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:
            try:
                ctypes.windll.user32.SetProcessDPIAware()
            except Exception:
                pass

def capture_screen(monitor=0):
    """monitor=0 -> all screens combined, 1..n -> a single monitor."""
    from PIL import Image
    _make_dpi_aware()
    try:
        import mss
        with mss.mss() as sct:
            if monitor >= len(sct.monitors):
                raise CaptureError(f"Monitor {monitor} not found ({len(sct.monitors) - 1} available).")
            shot = sct.grab(sct.monitors[monitor])
            return Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
    except ImportError:
        pass
    try:
        from PIL import ImageGrab
        return ImageGrab.grab(all_screens=(monitor == 0)).convert("RGB")
    except Exception as e:
        hint = ""
        if platform.system() == "Linux":
            hint = " On Linux use an X11 session (Wayland blocks screen capture)."
        elif platform.system() == "Darwin":
            hint = " Grant Screen Recording permission in System Settings."
        raise CaptureError(f"Screen capture failed: {e}.{hint} Try: pip install mss")

def load_image(path):
    from PIL import Image
    try:
        return Image.open(path).convert("RGB")
    except Exception as e:
        raise CaptureError(f"Cannot open image {path}: {e}")
