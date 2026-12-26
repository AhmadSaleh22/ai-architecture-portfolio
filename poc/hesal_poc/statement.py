"""Statement reader: a bank statement PDF (digital or scanned) -> transactions -> category totals.

Uses tiers 1 and 2 only (ADR 0003). The totals must reconcile:
opening + credits - debits = closing, and every row's running balance must match.
Only the category totals ever reach the assistant; the statement's text never does.

Tier 1 (text layer): rows are read from words and their positions.
Tier 2 (scan): the table grid is found in the image and each cell is read on its own,
digits with a digits-only model and descriptions with the Arabic model. Whole-page OCR
garbled the numbers (see experiments/README.md).
"""
import re
from collections import defaultdict
from dataclasses import dataclass, field

from .arabic import normalize
from .guards import scan_for_instructions
from .parse import OCR_DPI, parse_pdf

DATE = re.compile(r"(20\d\d)[-/.](\d\d)[-/.](\d\d)")
MONEY = re.compile(r"\d{1,3}(?:[,٬]\d{3})*\.\d{2}|\d+\.\d{2}")

CATEGORIES = [  # (category, keywords after normalization). Order matters.
    ("income", ["راتب"]),
    ("housing", ["ايجار"]),
    ("instalments", ["قسط"]),
    ("education", ["مدرسه", "جامعه", "رسوم"]),
    ("health", ["صيدليه", "مستشفي", "عياده"]),
    ("transport", ["وقود", "محطه"]),
    ("food", ["سوبرماركت", "مطعم", "بقاله"]),
    ("bills", ["جوال", "فاتوره", "كهرباء"]),
]
HEADERS = {"date": "تاريخ", "description": "وصف", "debit": "مدين", "credit": "داين", "balance": "رصيد"}
RTL_ORDER = ["date", "description", "debit", "credit", "balance"]  # right to left


def _similar(a: str, b: str) -> float:
    from rapidfuzz.distance import Levenshtein
    return Levenshtein.normalized_similarity(a, b)


def categorize(description: str, credit: float = 0.0) -> str:
    """Rules in code. Scanned descriptions have OCR errors, so a word close enough to a
    keyword (one or two letters off) still counts."""
    if credit > 0:
        return "income"
    words = normalize(description).split()
    for cat, kws in CATEGORIES:
        for k in kws:
            if any(k in w or (len(w) >= 3 and _similar(w, k) >= 0.75) for w in words):
                return cat
    return "other"


def _money(s):
    return round(float(s.replace(",", "").replace("٬", "")), 2)


@dataclass
class Statement:
    month: str = ""
    opening: float = None
    closing: float = None
    rows: list = field(default_factory=list)
    flagged_rows: list = field(default_factory=list)
    tier: str = ""
    suspicious_text: bool = False

    @property
    def reconciles(self) -> bool:
        if self.opening is None or self.closing is None or not self.rows or self.flagged_rows:
            return False
        credits = sum(r["credit"] for r in self.rows)
        debits = sum(r["debit"] for r in self.rows)
        return abs(self.opening + credits - debits - self.closing) < 0.01

    def totals(self):
        t = defaultdict(float)
        for r in self.rows:
            t[r["category"]] += r["credit"] if r["category"] == "income" else r["debit"]
        return {k: round(v, 2) for k, v in sorted(t.items())}

    def summary(self):
        """The only thing the assistant gets from a statement."""
        return {"month": self.month, "reconciles": self.reconciles, "totals_by_category": self.totals()}


def _balances(st: Statement, text: str):
    for line in text.splitlines():
        n = normalize(line)
        m = MONEY.search(line.replace(" ", ""))
        if not m:
            continue
        if "افتت" in n and st.opening is None:
            st.opening = _money(m.group())
        elif "ختام" in n and st.closing is None:
            st.closing = _money(m.group())


def _add_row(st, prev, date, desc, amount, balance, column_hint=None):
    row = {"date": date, "description": desc, "debit": 0.0, "credit": 0.0, "balance": balance}
    if prev is not None and abs(prev - amount - balance) < 0.01:
        row["debit"] = amount
    elif prev is not None and abs(prev + amount - balance) < 0.01:
        row["credit"] = amount
    else:
        row[column_hint or "debit"] = amount
        st.flagged_rows.append(row)  # running balance doesn't match: a misread number
    row["category"] = categorize(desc, row["credit"])
    st.rows.append(row)
    if not st.month:
        st.month = date[:7]
    return balance


def _lines(words, tol=4.0):
    lines = []
    for w in sorted(words, key=lambda w: (w[2] + w[4]) / 2):
        mid = (w[2] + w[4]) / 2
        if lines and abs(lines[-1]["mid"] - mid) <= tol:
            lines[-1]["words"].append(w)
        else:
            lines.append({"mid": mid, "words": [w]})
    return [sorted(l["words"], key=lambda w: -w[1]) for l in lines]  # right to left


def _rows_from_words(st, words, prev):
    for ws in _lines(words):
        line = " ".join(w[0] for w in ws)
        date = DATE.search(line)
        amounts = [(m, w) for w in ws for m in MONEY.findall(w[0])]
        if not date or len(amounts) < 2:
            continue
        amounts.sort(key=lambda a: a[1][1])  # left-most amount is the running balance
        desc = " ".join(w[0] for w in ws if re.search(r"[؀-ۿ]", w[0]))
        prev = _add_row(st, prev, "-".join(date.groups()), desc, _money(amounts[1][0]), _money(amounts[0][0]))
    return prev


def _runs(mask, gap=3):
    import numpy as np
    idx = np.where(mask)[0]
    groups = []
    for i in idx:
        if groups and i - groups[-1][-1] <= gap:
            groups[-1].append(i)
        else:
            groups.append([i])
    return [int(sum(g) / len(g)) for g in groups]


def _grid(gray):
    """Table lines in a scanned page: rows = the longest run of evenly spaced horizontal lines."""
    import numpy as np
    dark = np.array(gray) < 140
    lines = _runs(dark.mean(axis=1) > 0.5)
    best = []
    for i in range(len(lines)):
        seq = [lines[i]]
        for y in lines[i + 1:]:
            if len(seq) == 1 or abs((y - seq[-1]) - (seq[1] - seq[0])) < 15:
                seq.append(y)
            else:
                break
        if len(seq) > len(best):
            best = seq
    if len(best) < 3:
        return [], []
    cols = _runs(dark[best[0]:best[-1], :].mean(axis=0) > 0.8)
    return best, cols


def _rows_from_scan(st, pdf_path, page_index, prev):
    import numpy as np
    import pypdfium2 as pdfium
    import pytesseract
    from PIL import ImageFilter
    gray = pdfium.PdfDocument(str(pdf_path))[page_index].render(scale=OCR_DPI / 72).to_pil().convert("L").filter(ImageFilter.MedianFilter(3))
    rows, cols = _grid(gray)
    if len(cols) != len(RTL_ORDER) + 1:
        return prev
    def cell(r0, r1, c0, c1, kind):
        crop = gray.crop((c0 + 8, r0 + 8, c1 - 8, r1 - 8))
        if (np.array(crop) < 140).mean() < 0.005:
            return ""
        if kind == "description":
            crop = crop.resize((crop.width * 2, crop.height * 2))
            return pytesseract.image_to_string(crop, lang="ara", config="--psm 7").strip()
        return pytesseract.image_to_string(crop, lang="eng", config="--psm 7 -c tessedit_char_whitelist=0123456789.,-").strip()
    # Column names from the header row; fall back to the usual right-to-left order.
    left_to_right = list(reversed(RTL_ORDER))
    header = [normalize(cell(rows[0], rows[1], c0, c1, "description")) for c0, c1 in zip(cols[:-1], cols[1:])]
    found = [next((k for k, v in HEADERS.items() if v in h), None) for h in header]
    if all(found) and len(set(found)) == len(found):
        left_to_right = found
    for r0, r1 in zip(rows[1:-1], rows[2:]):
        vals = {name: cell(r0, r1, c0, c1, name) for name, c0, c1 in zip(left_to_right, cols[:-1], cols[1:])}
        date = DATE.search(vals["date"])
        bal = MONEY.search(vals["balance"])
        amt_col = "debit" if MONEY.search(vals["debit"]) else "credit"
        amt = MONEY.search(vals[amt_col])
        if not (date and bal and amt):
            st.flagged_rows.append({"cells": vals})
            continue
        prev = _add_row(st, prev, "-".join(date.groups()), vals["description"], _money(amt.group()), _money(bal.group()), amt_col)
    return prev


def read_statement(pdf_path) -> Statement:
    pages = parse_pdf(pdf_path, kind="statement")
    st = Statement(tier=",".join(sorted({p.tier for p in pages})))
    st.suspicious_text = any(scan_for_instructions(p.text) for p in pages)
    for p in pages:
        _balances(st, p.text)
    prev = st.opening
    for i, p in enumerate(pages):
        prev = _rows_from_words(st, p.words, prev) if p.tier == "1-text" else _rows_from_scan(st, pdf_path, i, prev)
    return st
