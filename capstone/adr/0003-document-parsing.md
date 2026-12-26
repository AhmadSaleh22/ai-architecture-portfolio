# 0003. Reading Arabic documents: tiered parsing

Status: accepted
Date: 2026-12-12

## Context

Three kinds of files reach Hesal:

| Input | From | Personal data | Text layer |
|---|---|---|---|
| Qard hasan and lease-to-own terms, company policies | Hesal team, employers | No | Usually (digital PDF); older signed contracts are scans |
| Partner service brochures | Hesal team | No | Often images: prices and tables inside pictures |
| Bank statements | Employee upload | Yes | A PDF from the bank app, or a scan or phone photo |

Numbers matter most in statements: a misread digit becomes a wrong plan (P1, risk 3 in the README). Arabic OCR quality on these documents is not measured yet.

## Options

| | A. Tiered | B. Vision model for every page | C. OCR for every page |
|---|---|---|---|
| Pages with a text layer | Use the text layer | Vision model anyway | OCR anyway, which can add errors |
| Scanned pages | OCR | Vision model | OCR |
| Brochures (images, tables) | Vision model, then the Hesal team checks the text | Vision model | Tables and layout lost |
| GPU time | Brochure pages only | Every page | None |
| Statements stay in KSA | Yes (tiers 1 and 2 run in KSA) | Only if the vision model is self-hosted too | Yes |

Evidence: not yet measured. The PoC measures OCR character error rate (CER) on scanned Arabic pages whose true text is known, the share of pages per tier, and time per page.

## Decision

A. We will send each page to the cheapest tier that can read it, because most pages already have a text layer, and the pages that need a vision model are brochures the Hesal team adds by hand.

- **Tier 1:** the PDF's own text, when the page has enough Arabic or Latin letters.
- **Tier 2:** OCR (Tesseract with Arabic) for pages without text. Each page keeps its OCR confidence.
- **Tier 3:** a vision model for brochure pages only, in a batch job. The Hesal team checks the extracted text before it is indexed.
- **Statements use tiers 1 and 2 only, and must reconcile:** opening balance + credits − debits = closing balance. If they don't, the employee is asked to upload the PDF from their bank app or fix the flagged rows. No plan is built on a statement that doesn't reconcile.

Every chunk keeps its tier and OCR confidence, so an answer from a low-confidence page can say so.

## Consequences

- Three paths to test instead of one; each is small and measured on its own.
- The reconciliation check catches most misread numbers in statements without any model.
- Tier 3 is one more model. Brochures are few and contain no personal data, so it runs as an occasional batch.

## Revisit if

- More than 1 in 10 uploaded statements fail reconciliation (then test a vision model for statements).
- OCR on real scanned contracts misses the CER target in Section D.
