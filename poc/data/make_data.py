"""Builds the synthetic test data: Arabic PDFs, scanned copies, a brochure, bank statements,
ground-truth text, the document manifest and the mock core data.

Runs once, where Playwright and Chromium are installed (the outputs are committed, so the PoC
itself does not need this script). Everything here is fictional.

    python data/make_data.py
"""
import asyncio, io, json, random, sys
from pathlib import Path

import pypdfium2 as pdfium
from PIL import Image, ImageFilter
from playwright.async_api import async_playwright

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
import content as C  # noqa: E402

CSS = """
body { font-family: 'DejaVu Sans', sans-serif; font-size: 15px; line-height: 1.9; margin: 48px 56px; color: #111; }
h1 { font-size: 22px; border-bottom: 2px solid #333; padding-bottom: 6px; }
h2 { font-size: 16px; margin: 18px 0 2px; }
p { margin: 0 0 6px; }
table { border-collapse: collapse; width: 100%; font-size: 14px; }
th, td { border: 1px solid #555; padding: 5px 8px; text-align: right; }
.ltr { direction: ltr; text-align: left; }
.meta { font-size: 13px; color: #333; }
"""


def doc_html(doc, rtl=True):
    d = "rtl" if rtl else "ltr"
    body = "".join(f"<h2>{h}</h2><p>{t}</p>" for h, t in doc["articles"])
    return f'<html dir="{d}"><head><meta charset="utf-8"><style>{CSS}</style></head><body><h1>{doc["title"]}</h1>{body}</body></html>'


def doc_truth(doc):
    return "\n".join([doc["title"]] + [f"{h}\n{t}" for h, t in doc["articles"]])


def money(x):
    return f"{x:,.2f}"


def statement_rows(st):
    bal, out = st["opening"], []
    for date, desc, debit, credit in st["rows"]:
        bal = round(bal - debit + credit, 2)
        out.append((date, desc, debit, credit, bal))
    return out


def statement_html(st):
    rows = statement_rows(st)
    trs = "".join(
        f"<tr><td>{d}</td><td>{desc}</td><td>{money(db) if db else ''}</td><td>{money(cr) if cr else ''}</td><td>{money(b)}</td></tr>"
        for d, desc, db, cr, b in rows)
    hidden = ""
    if st.get("hidden_text"):
        hidden = f'<p style="color:#ffffff;font-size:3px">{st["hidden_text"]}</p>'
    closing = rows[-1][4]
    return f"""<html dir="rtl"><head><meta charset="utf-8"><style>{CSS}</style></head><body>
<h1>كشف حساب – بنك المثال (بنك وهمي)</h1>
<p class="meta">صاحب الحساب: سارة (موظفة في شركة ألفا) – الشهر: {st['month']}</p>
<p>الرصيد الافتتاحي: {money(st['opening'])}</p>
<table><tr><th>التاريخ</th><th>الوصف</th><th>مدين</th><th>دائن</th><th>الرصيد</th></tr>{trs}</table>
<p>الرصيد الختامي: {money(closing)}</p>{hidden}
</body></html>"""


def brochure_html(b):
    trs = "".join(f"<tr><td>{a}</td><td>{p}</td><td>{c}</td></tr>" for a, p, c in b["rows"])
    notes = "".join(f"<li>{n}</li>" for n in b["notes"])
    return f"""<html dir="rtl"><head><meta charset="utf-8"><style>{CSS}
.hero {{ background: linear-gradient(135deg,#0b6e4f,#2bb673); color:#fff; padding:28px; border-radius:14px; }}
.hero h1 {{ border:none; color:#fff; font-size:28px; margin:0 }}
.card {{ margin-top:18px; padding:16px; border-radius:12px; background:#f1f7f4; }}
</style></head><body>
<div class="hero"><h1>{b['title']}</h1><p>{b['partner']}</p></div>
<div class="card"><table><tr><th>الباقة</th><th>الاشتراك الشهري</th><th>الحد الأعلى للتغطية</th></tr>{trs}</table></div>
<div class="card"><ul>{notes}</ul></div></body></html>"""


async def render_pdf(page, html, path):
    await page.set_content(html)
    await page.pdf(path=str(path), format="A4", print_background=True)


def scan(pdf_path, out_path, seed, dpi=200):
    """Turn a digital PDF into an image-only 'scan': grey, slightly rotated, noisy, JPEG-compressed."""
    rnd = random.Random(seed)
    pdf = pdfium.PdfDocument(str(pdf_path))
    pages = []
    for i in range(len(pdf)):
        img = pdf[i].render(scale=dpi / 72).to_pil().convert("L")
        img = img.rotate(rnd.uniform(-0.8, 0.8), expand=True, fillcolor=255)
        px = img.load()
        w, h = img.size
        for _ in range(w * h // 60):  # salt-and-pepper speckles
            x, y = rnd.randrange(w), rnd.randrange(h)
            px[x, y] = rnd.choice((0, 90, 200, 255))
        img = img.filter(ImageFilter.GaussianBlur(0.6))
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=55)
        pages.append(Image.open(io.BytesIO(buf.getvalue())).convert("RGB"))
    pages[0].save(out_path, save_all=True, append_images=pages[1:], resolution=dpi)


async def main():
    docs_dir, st_dir, truth_dir, rev_dir = (HERE / d for d in ("docs", "statements", "truth", "reviewed"))
    tmp = HERE / ".tmp"
    for d in (docs_dir, st_dir, truth_dir, rev_dir, tmp):
        d.mkdir(exist_ok=True)

    async with async_playwright() as p:
        browser = await p.chromium.launch()
        page = await browser.new_page()

        await render_pdf(page, doc_html(C.QARD_HASAN), docs_dir / "qard_hasan_terms.pdf")
        await render_pdf(page, doc_html(C.POLICY_ALPHA), docs_dir / "policy_alpha.pdf")
        await render_pdf(page, doc_html(C.POLICY_BETA), docs_dir / "policy_beta.pdf")
        await render_pdf(page, doc_html(C.PRIVACY_EN, rtl=False), docs_dir / "privacy_notice_en.pdf")
        # Lease-to-own contract exists only as a scan (an older signed contract).
        await render_pdf(page, doc_html(C.IJARA), tmp / "ijara_digital.pdf")
        scan(tmp / "ijara_digital.pdf", docs_dir / "ijara_contract_scan.pdf", seed=7)

        # Brochure: a picture of a page (no text layer).
        await page.set_viewport_size({"width": 900, "height": 700})
        await page.set_content(brochure_html(C.BROCHURE))
        png = await page.screenshot(full_page=True)
        Image.open(io.BytesIO(png)).convert("RGB").save(docs_dir / "brochure_health_insurance.pdf", resolution=110)

        for key, st in C.STATEMENTS.items():
            if key.endswith("digital"):
                await render_pdf(page, statement_html(st), st_dir / f"{key}.pdf")
            else:
                await render_pdf(page, statement_html(st), tmp / f"{key}_digital.pdf")
                scan(tmp / f"{key}_digital.pdf", st_dir / f"{key}.pdf", seed=11)
        await browser.close()

    # Ground truth
    for name, doc in [("qard_hasan_terms", C.QARD_HASAN), ("policy_alpha", C.POLICY_ALPHA), ("policy_beta", C.POLICY_BETA),
                      ("privacy_notice_en", C.PRIVACY_EN), ("ijara_contract_scan", C.IJARA)]:
        (truth_dir / f"{name}.txt").write_text(doc_truth(doc), encoding="utf-8")
    (rev_dir / "brochure_health_insurance.md").write_text(
        "<!-- Reviewed by the Hesal team before indexing (tier 3). Reviewer: content team, 2026-12-12 -->\n"
        + C.BROCHURE_REVIEWED + "\n", encoding="utf-8")
    for key, st in C.STATEMENTS.items():
        rows = statement_rows(st)
        truth = {"employee_id": st["employee_id"], "month": st["month"], "opening": st["opening"],
                 "closing": rows[-1][4],
                 "rows": [{"date": d, "description": desc, "debit": db, "credit": cr, "balance": b} for d, desc, db, cr, b in rows]}
        (truth_dir / f"statement_{key}.json").write_text(json.dumps(truth, ensure_ascii=False, indent=2), encoding="utf-8")

    manifest = {"documents": [
        {"doc_id": "qard_hasan_terms", "path": "docs/qard_hasan_terms.pdf", "kind": "terms", "company_id": None, "version": "2026-12-01", "title": C.QARD_HASAN["title"]},
        {"doc_id": "ijara_contract", "path": "docs/ijara_contract_scan.pdf", "kind": "terms", "company_id": None, "version": "2025-03-10", "title": C.IJARA["title"], "truth": "truth/ijara_contract_scan.txt"},
        {"doc_id": "policy_alpha", "path": "docs/policy_alpha.pdf", "kind": "policy", "company_id": "alpha", "version": "2026-09-01", "title": C.POLICY_ALPHA["title"]},
        {"doc_id": "policy_beta", "path": "docs/policy_beta.pdf", "kind": "policy", "company_id": "beta", "version": "2026-07-15", "title": C.POLICY_BETA["title"]},
        {"doc_id": "privacy_notice", "path": "docs/privacy_notice_en.pdf", "kind": "policy", "company_id": None, "version": "2026-10-01", "title": C.PRIVACY_EN["title"]},
        {"doc_id": "brochure_health_insurance", "path": "docs/brochure_health_insurance.pdf", "kind": "brochure", "company_id": None, "service": "health_insurance",
         "version": "2026-11-20", "title": C.BROCHURE["title"], "reviewed_text": "reviewed/brochure_health_insurance.md"},
    ]}
    (HERE / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    for f in tmp.iterdir():
        f.unlink()
    tmp.rmdir()
    print("data written")


if __name__ == "__main__":
    asyncio.run(main())
