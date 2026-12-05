"""Tesseract wrapper. Offline; supports a portable copy in tools/tesseract."""
import os
from dataclasses import dataclass, field
from pathlib import Path
from core.system_check import find_tesseract

class OcrError(RuntimeError):
    pass

@dataclass
class Word:
    text: str
    conf: float
    left: int
    top: int
    width: int
    height: int
    line_key: tuple = (0, 0, 0)

@dataclass
class OcrResult:
    text: str
    words: list = field(default_factory=list)

class OcrEngine:
    def __init__(self, app_root, lang="eng", psm=6, min_conf=30):
        self.lang, self.psm, self.min_conf = lang, psm, min_conf
        self.cmd = find_tesseract(app_root)
        if not self.cmd:
            raise OcrError("Tesseract not found. Install it or place it in tools/tesseract/ (see docs/INSTALL).")
        tessdata = Path(app_root) / "tools" / "tesseract" / "tessdata"
        if tessdata.is_dir():
            os.environ["TESSDATA_PREFIX"] = str(tessdata)

    def read(self, gray_image):
        import pytesseract
        from pytesseract import Output
        pytesseract.pytesseract.tesseract_cmd = self.cmd
        cfg = f"--psm {self.psm} -c preserve_interword_spaces=1"
        try:
            d = pytesseract.image_to_data(gray_image, lang=self.lang, config=cfg, output_type=Output.DICT)
        except pytesseract.TesseractError as e:
            raise OcrError(f"Tesseract failed: {e}")
        except pytesseract.TesseractNotFoundError:
            raise OcrError(f"Tesseract executable not runnable: {self.cmd}")
        words, lines, order = [], {}, []
        for i, t in enumerate(d["text"]):
            t = t.strip()
            conf = float(d["conf"][i])
            if not t or conf < self.min_conf:
                continue
            key = (d["block_num"][i], d["par_num"][i], d["line_num"][i])
            w = Word(t, conf, d["left"][i], d["top"][i], d["width"][i], d["height"][i], key)
            words.append(w)
            if key not in lines:
                lines[key] = []; order.append(key)
            lines[key].append(t)
        text = "\n".join(" ".join(lines[k]) for k in order)
        return OcrResult(text=text, words=words)
