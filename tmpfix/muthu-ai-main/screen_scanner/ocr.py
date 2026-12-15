"""Tesseract wrapper. Offline; supports a portable copy in tools/tesseract."""
import os
from dataclasses import dataclass, field
from pathlib import Path
from core.system_check import find_tesseract

class OcrError(RuntimeError):
    pass

def tessdata_dirs(app_root, cmd=None):
    """Where language files may be: the USB copy first, then env, then next to tesseract, then common system folders."""
    out = [Path(app_root) / "tools" / "tesseract" / "tessdata"]
    env = os.environ.get("TESSDATA_PREFIX")
    if env:
        out += [Path(env), Path(env) / "tessdata"]
    if cmd:
        out.append(Path(cmd).resolve().parent / "tessdata")
    out += [Path("/usr/share/tesseract-ocr") / v / "tessdata" for v in ("5", "4.00", "")]
    out += [Path("/usr/share/tessdata"), Path("/usr/local/share/tessdata"), Path("/opt/homebrew/share/tessdata"),
            Path("/data/data/com.termux/files/usr/share/tessdata")]
    return out

def available_languages(app_root, cmd=None, dirs=None):
    """Names of installed language files (e.g. {'eng', 'tam'}). Empty set = could not find out."""
    for d in (dirs if dirs is not None else tessdata_dirs(app_root, cmd)):
        try:
            found = {f.stem for f in Path(d).glob("*.traineddata")} - {"osd"}
        except OSError:
            continue
        if found:
            return found
    return set()

def resolve_languages(requested, available):
    """('eng+tam', {'eng'}) -> ('eng', ['tam']). A missing language file must never break OCR."""
    want = [l for l in requested.replace(",", "+").split("+") if l.strip()] or ["eng"]
    if not available:
        return "+".join(want), []                  # cannot tell: trust the setting
    usable = [l for l in want if l in available]
    missing = [l for l in want if l not in available]
    if not usable:
        usable = ["eng"] if "eng" in available else want
    return "+".join(usable), missing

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
        self.psm, self.min_conf, self.lang_requested = psm, min_conf, lang
        self.cmd = find_tesseract(app_root)
        if not self.cmd:
            raise OcrError("Tesseract not found. Install it or place it in tools/tesseract/ (see docs/USB_SETUP.md).")
        tessdata = Path(app_root) / "tools" / "tesseract" / "tessdata"
        if tessdata.is_dir():
            os.environ["TESSDATA_PREFIX"] = str(tessdata)
        self.lang, self.lang_missing = resolve_languages(lang, available_languages(app_root, self.cmd))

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
