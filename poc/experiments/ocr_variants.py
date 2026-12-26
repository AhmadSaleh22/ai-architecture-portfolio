"""Experiment behind ADR 0003, tier 2: how much does cleaning a scan help Tesseract on Arabic,
and does reading table cells one by one beat reading the whole statement page?

    python experiments/ocr_variants.py      # writes experiments/ocr_results.md
"""
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import pypdfium2 as pdfium  # noqa: E402
import pytesseract  # noqa: E402
from PIL import ImageFilter, ImageOps  # noqa: E402
from rapidfuzz.distance import Levenshtein  # noqa: E402

from hesal_poc.arabic import normalize  # noqa: E402
from hesal_poc.statement import MONEY, read_statement  # noqa: E402

DATA = ROOT / "data"


def cer(a, b):
    a, b = normalize(a), normalize(b)
    return Levenshtein.distance(a, b) / len(b)


def main():
    truth = (DATA / "truth" / "ijara_contract_scan.txt").read_text(encoding="utf-8")
    page = pdfium.PdfDocument(str(DATA / "docs" / "ijara_contract_scan.pdf"))[0].render(scale=300 / 72).to_pil().convert("L")
    variants = {
        "raw": page,
        "median filter": page.filter(ImageFilter.MedianFilter(3)),
        "median filter + threshold": ImageOps.autocontrast(page.filter(ImageFilter.MedianFilter(3))).point(lambda v: 255 if v > 150 else 0),
    }
    rows = []
    for name, img in variants.items():
        for lang in ("ara", "ara+eng"):
            for psm in (4, 6):
                t0 = time.time()
                txt = pytesseract.image_to_string(img, lang=lang, config=f"--psm {psm}")
                rows.append((name, lang, psm, cer(txt, truth), time.time() - t0))
    best = min(rows, key=lambda r: r[3])

    # Statement: whole-page OCR vs cell by cell.
    import json
    st_truth = json.loads((DATA / "truth" / "statement_e1_2026_10_scanned.json").read_text(encoding="utf-8"))
    st_page = pdfium.PdfDocument(str(DATA / "statements" / "e1_2026_10_scanned.pdf"))[0].render(scale=300 / 72).to_pil().convert("L")
    whole = pytesseract.image_to_string(st_page.filter(ImageFilter.MedianFilter(3)), lang="ara+eng", config="--psm 6")
    wanted = {f"{r['balance']:,.2f}" for r in st_truth["rows"]}
    found_whole = len(wanted & set(MONEY.findall(whole)))
    st = read_statement(DATA / "statements" / "e1_2026_10_scanned.pdf")
    found_cells = sum(1 for a, b in zip(st.rows, st_truth["rows"]) if abs(a["balance"] - b["balance"]) < 0.01)

    tess = subprocess.run(["tesseract", "--version"], capture_output=True, text=True).stdout.splitlines()[0]
    out = [f"# OCR experiment ({tess})", "",
           "Scanned lease-to-own contract (synthetic: 200 dpi, speckles, blur, JPEG). Character error rate (CER) after Arabic normalization.", "",
           "| Image | Language | Page mode | CER | Seconds |", "|---|---|---|---|---|"]
    out += [f"| {n} | {l} | psm {p} | {c:.1%} | {s:.1f} |" for n, l, p, c, s in rows]
    out += ["", f"Best: {best[0]}, {best[1]}, psm {best[2]}: CER {best[3]:.1%}. Used in `hesal_poc/parse.py`.", "",
            "Scanned statement (9 rows): running balances read correctly.", "",
            "| Method | Balances correct |", "|---|---|",
            f"| Whole page, ara+eng | {found_whole}/{len(wanted)} |",
            f"| Table cells one by one (digits model for amounts, Arabic for descriptions) | {found_cells}/{len(wanted)} |", ""]
    (ROOT / "experiments" / "ocr_results.md").write_text("\n".join(out), encoding="utf-8")
    print("\n".join(out))


if __name__ == "__main__":
    main()
