"""Arabic text helpers: normalization, fixing text layers that come out in visual order,
tokens for keyword search, and number extraction for the output check."""
import re
import unicodedata

from bidi.algorithm import get_display

AR = r"\u0600-\u06FF\uFB50-\uFDFF\uFE70-\uFEFF"  # Arabic + presentation forms
DIACRITICS = re.compile(r"[ؐ-ًؚ-ٰٟۖ-ۭ]")
TATWEEL = "ـ"
ARABIC_INDIC = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
# Lam-alef ligatures. In a visual-order string they must be split as alef+lam so that
# reversing the line gives lam+alef again.
LAM_ALEF_VISUAL = {"ﻵ": "آل", "ﻶ": "آل", "ﻷ": "أل", "ﻸ": "أل",
                   "ﻹ": "إل", "ﻺ": "إل", "ﻻ": "ال", "ﻼ": "ال"}


def normalize(text: str) -> str:
    """Normalization used for indexing and queries (same code on both paths)."""
    t = unicodedata.normalize("NFKC", text).translate(ARABIC_INDIC)
    t = DIACRITICS.sub("", t).replace(TATWEEL, "")
    t = re.sub("[إأآٱ]", "ا", t)
    t = t.replace("ى", "ي").replace("ة", "ه").replace("ؤ", "و").replace("ئ", "ي")
    t = t.replace("،", ",").replace("؛", ";").replace("؟", "?")
    return re.sub(r"\s+", " ", t).strip().lower()


def arabic_tokens(text: str):
    return re.findall(rf"[{AR}]+", text)


LOGICAL_HINT = re.compile(r"^(و|ب|ف|ك|ل)?ال|[ةى]$")
VISUAL_HINT = re.compile(r"لا(و|ب|ف|ك|ل)?$|^[ةى]")


def _direction_votes(text: str):
    # Words with a lam-alef ligature are ambiguous after splitting, so they don't vote.
    words = [w for w in text.split() if not any(l in w for l in LAM_ALEF_VISUAL)]
    toks = [t for t in arabic_tokens(unicodedata.normalize("NFKC", " ".join(words))) if len(t) > 2]
    logical = sum(bool(LOGICAL_HINT.search(t)) for t in toks)
    visual = sum(bool(VISUAL_HINT.search(t)) for t in toks)
    s = text.strip()
    if s[:1] in ".،:":      # a sentence's final full stop shows up first in visual order
        visual += 2
    elif s[-1:] in ".،":
        logical += 2
    return logical, visual


def looks_visual(line: str) -> bool:
    """True if an Arabic line seems to be in visual (reversed) order. Two hints: logical Arabic
    has words starting with the article 'ال' and ending with 'ة' or 'ى'; reversed text has
    them the other way round."""
    logical, visual = _direction_votes(line)
    return visual > logical


def fix_visual_line(line: str) -> str:
    for lig, rep in LAM_ALEF_VISUAL.items():
        line = line.replace(lig, rep)
    line = unicodedata.normalize("NFKC", line)
    return get_display(line, base_dir="R")


def fix_text_layer(text: str):
    """Returns (fixed_text, share_of_arabic_lines_that_were_reversed).
    Lines with no clear hint follow the majority of the page."""
    lines = text.splitlines()
    votes = [(_direction_votes(l) if arabic_tokens(l) else None) for l in lines]
    page_visual = sum(1 for v in votes if v and v[1] > v[0]) > sum(1 for v in votes if v and v[0] > v[1])
    out, flipped, ar_lines = [], 0, 0
    for line, v in zip(lines, votes):
        if v is not None:
            ar_lines += 1
            logical, visual = v
            if visual > logical or (visual == logical and page_visual):
                flipped += 1
                line = fix_visual_line(line)
            else:
                line = unicodedata.normalize("NFKC", line)
        out.append(line)
    return "\n".join(out), (flipped / ar_lines if ar_lines else 0.0)


def fix_words(words, page_reversed: bool):
    """Fix single words from a text layer, using the page's direction (one word has too few hints)."""
    out = []
    for w in words:
        if page_reversed and arabic_tokens(w):
            out.append(fix_visual_line(w))
        else:
            out.append(unicodedata.normalize("NFKC", w))
    return out


def text_quality(text: str) -> float:
    """Rough 0..1 score of an extracted Arabic text layer. Broken shaping splits words into
    single letters; reversed text fails the definite-article test."""
    toks = arabic_tokens(text)
    if not toks:
        return 1.0 if re.search(r"[A-Za-z]{3,}", text) else 0.0
    single = sum(len(t) == 1 for t in toks) / len(toks)
    logical, visual = _direction_votes(text)
    direction = 1.0 if logical >= visual else 0.0
    return round(max(0.0, 1.0 - 2 * single) * (0.5 + 0.5 * direction), 3)


# ---- tokens for keyword search (stands in for Postgres' arabic config) ----
STOP = set(normalize(w) for w in """في من على الى إلى عن ان أن او أو و ثم هل ما ماذا كم لا لم هذه هذا التي الذي مع بعد قبل كل اي أي
 هو هي هم انا أنا انت أنت لي لك له لها عند كان يكون the a an of to and or in on for is are be can my your what how do does i""".split())
PREFIXES = ("وال", "بال", "كال", "فال", "لل", "ال")
SUFFIXES = ("هما", "كما", "ات", "ون", "ين", "ها", "هم", "كم", "نا", "ه", "ي")


def stem(tok: str) -> str:
    if re.match(rf"^[{AR}]+$", tok):
        for p in PREFIXES:
            if tok.startswith(p) and len(tok) - len(p) >= 3:
                tok = tok[len(p):]
                break
        for s in SUFFIXES:
            if tok.endswith(s) and len(tok) - len(s) >= 3:
                tok = tok[: -len(s)]
                break
        if len(tok) >= 4 and tok[-1] in "اه":   # سلفة / سلفًا -> سلف
            tok = tok[:-1]
    return tok


def search_tokens(text: str):
    toks = re.findall(rf"[{AR}]+|[a-z]+|\d+", normalize(text))
    return [stem(t) for t in toks if t not in STOP and (len(t) > 1 or t.isdigit())]


# ---- numbers, for the output check ----
NUM = re.compile(r"\d[\d,٬]*(?:\.\d+)?")


def numbers_in(text: str):
    """All numbers in a text as canonical strings ('10,000.00' -> '10000')."""
    t = unicodedata.normalize("NFKC", text).translate(ARABIC_INDIC)
    out = set()
    for m in NUM.findall(t):
        v = m.replace(",", "").replace("٬", "")
        try:
            f = float(v)
        except ValueError:
            continue
        out.add(str(int(f)) if f == int(f) else f"{f:.2f}".rstrip("0").rstrip("."))
    return out
