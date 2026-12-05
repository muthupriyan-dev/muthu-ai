"""Image cleanup before OCR (OpenCV)."""
import numpy as np

def preprocess(pil_image, min_height=1400, max_scale=3.0):
    """Grayscale, upscale small renders, fix dark themes. Returns a numpy uint8 array."""
    import cv2
    img = np.array(pil_image.convert("RGB"))
    gray = cv2.cvtColor(img, cv2.COLOR_RGB2GRAY)
    h = gray.shape[0]
    if h < min_height:
        scale = min(max_scale, min_height / h)
        gray = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    if gray.mean() < 127:          # dark theme: Tesseract prefers dark text on light
        gray = cv2.bitwise_not(gray)
    return gray
