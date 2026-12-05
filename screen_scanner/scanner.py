"""ScreenScanner: capture -> preprocess -> OCR. Phase 3 consumes ScanResult.text."""
import time
from dataclasses import dataclass
from .capture import capture_screen
from .preprocess import preprocess
from .ocr import OcrEngine

@dataclass
class ScanResult:
    text: str
    words: list
    image_size: tuple
    seconds: float

class ScreenScanner:
    def __init__(self, app_root, monitor=0, lang="eng", psm=6):
        self.monitor = monitor
        self.ocr = OcrEngine(app_root, lang=lang, psm=psm)

    def scan(self, image=None):
        """Scan the live screen, or a supplied PIL image (used by tests)."""
        t0 = time.time()
        img = image if image is not None else capture_screen(self.monitor)
        res = self.ocr.read(preprocess(img))
        return ScanResult(res.text, res.words, img.size, round(time.time() - t0, 2))
