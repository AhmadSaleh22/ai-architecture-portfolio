# Hesal PoC: Arabic document assistant

A small working slice of the [Hesal architecture](../capstone/architecture-document.md). All documents, people, companies and banks in `data/` are fictional.

## What it shows

**Offline path** (`hesal_poc/ingest.py`, `hesal_poc/statement.py`)

- Tiered parsing (ADR 0003): the PDF's text layer when it is usable, OCR for scans, reviewed text for brochures.
- Arabic text layers often come out in visual order (reversed). The PoC detects and fixes this; without the fix, the character error rate of the digital documents is about 78%.
- Chunks per article, with metadata (document, version, company, service, page, tier, quality) and the embedding model id.
- Bank statements become category totals that must reconcile; hidden instructions inside a statement are found and ignored.

**Online path** (`hesal_poc/assistant.py`)

input check → chat history with compaction → read-only tools → hybrid search with the company filter → prompt within a 4,096-token budget → LLM gateway → output check (every number must come from a tool or a source) → answer with sources. Each hop is timed.

**Evaluation** (`evals/`): 14 golden cases, component checks (OCR, statements) and release gates.

## Run it

```bash
cd poc
brew install tesseract tesseract-lang        # OCR, Arabic included
uv sync
uv run python -m pytest -q                   # rules that must never break
uv run python evals/run_evals.py             # mock LLM + hash embeddings, no downloads (what CI runs)
```

With real models on your laptop (Ollama):

```bash
ollama pull qwen2.5:7b && ollama pull bge-m3
export HESAL_LLM=ollama:qwen2.5:7b HESAL_EMBED=ollama:bge-m3
uv run python -m hesal_poc ingest
uv run python -m hesal_poc upload --token tok-e1 data/statements/e1_2026_11_digital.pdf
uv run python -m hesal_poc chat --token tok-e1
uv run python -m hesal_poc ask --token tok-e1 --llm-down "ما هو الحد الأعلى للقرض الحسن؟"   # fallback
uv run python evals/run_evals.py --llm ollama:qwen2.5:7b --embed ollama:bge-m3 --repeat 3
```

Tokens: `tok-e1` Sara (Company Alpha), `tok-e2` Khalid (Alpha), `tok-e3` Mona (Company Beta).

## Results

| Run | Cases | Gates | Report |
|---|---|---|---|
| Mock LLM + hash embeddings (CI) | 12/13 (1 skipped: needs a multilingual model) | 7/7 pass | [mock__hash.md](evals/results/mock__hash.md) |
| qwen2.5:7b + bge-m3 on an M3 MacBook Air | to run | | |

Measured on the synthetic data ([experiments/ocr_results.md](experiments/ocr_results.md)):

- OCR on the scanned contract: 13.8% → 4.2% character error rate after a median filter, a threshold and the Arabic-only model.
- Scanned statement: whole-page OCR read 1 of 9 balances; reading table cells one by one read 9 of 9, and the statement reconciles.
- Categories on the scanned statement: 7 of 9 right (OCR errors in descriptions). Rows in "other" go back to the employee to label.

## What is simpler than the architecture

| Architecture | PoC | Why it's fine here |
|---|---|---|
| PostgreSQL + pgvector + `arabic` text search (ADR 0004) | SQLite, own BM25 with the same Arabic normalization | Same tables and the same access filter; one file, no server |
| vLLM on L4 GPUs in KSA (ADR 0002) | Ollama on a laptop, or the mock | The gateway interface is the same; switching is a setting |
| Vision model for brochures, then human review | Reviewed text indexed directly | Shows the routing and the review step, not the vision model |
| The model chooses tools (Round 2) | Rules pick the read-only tools | v1 scope (ADR 0005) |
| Real scans and statements | Synthetic ones | OCR settings were picked on one synthetic scan; real scans may differ |

## Files

```
hesal_poc/   arabic.py (normalization, visual-order fix), parse.py (tiers), ingest.py, statement.py,
             search.py (hybrid + filter), core.py (mock core API, read-only tools), gateway.py,
             guards.py (input and output checks), assistant.py, __main__.py (CLI)
data/        documents, statements, ground truth, manifest, mock core data; make_data.py rebuilds them
evals/       golden.jsonl, dev.jsonl (threshold tuning, not scored), run_evals.py, results/
experiments/ ocr_variants.py and its results
tests/       unit tests
```
