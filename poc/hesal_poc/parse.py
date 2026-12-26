"""Tiered parsing (ADR 0003).

Tier 1: the PDF's own text layer, fixed for visual order, if its quality is good enough.
Tier 2: OCR (Tesseract, Arabic + English) for pages without a usable text layer.
Tier 3: brochure pages (image-heavy). The PoC does not run a vision model: it routes the page
        to tier 3 and indexes the text the Hesal team reviewed. Production runs a vision model
        in a batch job, and the team checks its output before indexing.
"""
import shutil
from dataclasses import dataclass, field

import pdfplumber
import pypdfium2 as pdfium

from .arabic import fix_text_layer, fix_words, text_quality

TIER1_MIN_CHARS = 40
TIER1_MIN_QUALITY = 0.6
OCR_DPI = 300
OCR_LANG = "ara"
OCR_PSM = 4


@dataclass
class Page:
    number: int
    text: str
    tier: str            # "1-text", "2-ocr", "3-reviewed"
    quality: float       # tier 1: text-layer quality; tier 2: mean OCR confidence 0..1
    reversed_share: float = 0.0
    words: list = field(default_factory=list)   # (text, x0, top, x1, bottom), for tables


def ocr_available() -> bool:
    return shutil.which("tesseract") is not None


def _tier1(pdf_path, i):
    with pdfplumber.open(pdf_path) as pdf:
        p = pdf.pages[i]
        raw = p.extract_text() or ""
        words = p.extract_words(keep_blank_chars=False, use_text_flow=False)
    fixed, rev = fix_text_layer(raw)
    texts = fix_words([w["text"] for w in words], page_reversed=rev > 0.5)
    wl = [(t, w["x0"], w["top"], w["x1"], w["bottom"]) for t, w in zip(texts, words)]
    return fixed, rev, wl


def preprocess(img):
    """Measured in experiments/ocr_variants.py: a median filter removes scan speckles, and a
    fixed threshold cleans the background. On the scanned contract this cut CER from about
    22% (raw, ara+eng) to about 4% (cleaned, ara only)."""
    from PIL import ImageFilter, ImageOps
    g = img.convert("L").filter(ImageFilter.MedianFilter(3))
    return ImageOps.autocontrast(g).point(lambda v: 255 if v > 150 else 0)


def _tier2(pdf_path, i, lang=OCR_LANG, psm=OCR_PSM):
    import pytesseract
    img = preprocess(pdfium.PdfDocument(str(pdf_path))[i].render(scale=OCR_DPI / 72).to_pil())
    data = pytesseract.image_to_data(img, lang=lang, config=f"--psm {psm}", output_type=pytesseract.Output.DICT)
    lines, words, confs = {}, [], []
    scale = 72 / OCR_DPI
    for k, txt in enumerate(data["text"]):
        txt = (txt or "").strip()
        conf = float(data["conf"][k])
        if not txt or conf < 0:
            continue
        key = (data["block_num"][k], data["par_num"][k], data["line_num"][k])
        lines.setdefault(key, []).append((data["left"][k], txt))
        confs.append(conf)
        x, y, w, h = data["left"][k], data["top"][k], data["width"][k], data["height"][k]
        words.append((txt, x * scale, y * scale, (x + w) * scale, (y + h) * scale))
    # Tesseract returns Arabic words in reading order within a line already.
    text = "\n".join(" ".join(t for _, t in ws) for _, ws in sorted(lines.items()))
    return text, (sum(confs) / len(confs) / 100 if confs else 0.0), words


def parse_pdf(pdf_path, kind="terms", reviewed_text=None, force_tier=None):
    pages = []
    n = len(pdfium.PdfDocument(str(pdf_path)))
    for i in range(n):
        if kind == "brochure":
            pages.append(Page(i + 1, reviewed_text or "", "3-reviewed", 1.0))
            continue
        text, rev, words = _tier1(pdf_path, i)
        q = text_quality(text)
        if force_tier != "2" and len(text.strip()) >= TIER1_MIN_CHARS and q >= TIER1_MIN_QUALITY:
            pages.append(Page(i + 1, text, "1-text", q, rev, words))
            continue
        if not ocr_available():
            raise RuntimeError(f"{pdf_path} page {i+1} needs OCR (tier 2) but tesseract is not installed")
        text, conf, words = _tier2(pdf_path, i)
        pages.append(Page(i + 1, text, "2-ocr", round(conf, 3), 0.0, words))
    return pages
