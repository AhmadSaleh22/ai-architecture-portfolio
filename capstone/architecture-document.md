# Hesal: Arabic document assistant – architecture

Ahmad Saleh · AI Architecture Design capstone, MLOps MENA · December 2026

> Hesal is a fictional company. Course domain: **Arabic Scanned-Document & Brochure Q&A**, applied to Hesal, an employee savings platform in KSA. Scenario and fixed rules: [README](README.md).

## A. Framing, governance and decisions

### A.1 What v1 does

Hesal already runs salaries, automatic savings and requests without AI. v1 adds an assistant for the employee:

1. **Questions about Hesal's documents**, in Arabic or English: qard hasan and lease-to-own terms, their company's policy, and partner brochures. Answers cite the page. Scanned contracts and image-heavy brochures are read by tiered parsing (ADR 0003).
2. **Statement reader.** The employee uploads last month's bank statement (PDF or scan). Hesal turns it into category totals that must reconcile with the balance.
3. **Their own numbers.** Savings, what saving X% for N months adds up to, and whether they can apply for qard hasan. Read-only tools return the numbers; the LLM explains them.

Not in v1: the application agent (Round 2, ADR 0005), investment products, open banking, a partner portal.

### A.2 Business goals

| # | Goal | Target | How the assistant helps |
|---|---|---|---|
| G1 | Employees who keep saving | 90% still saving after 6 months | Shows what their savings add up to, in their own numbers |
| G2 | Default savings rate | 10% of salary | A plan built on their real spending (statement totals) |
| G3 | Safety cushion | One month of expenses saved after 12 months | Same |
| G4 | Advance requests | Half of today's level within 6 months | Explains qard hasan, which replaces an advance once savings reach the set level |

Sources: [framing](docs/01-framing.md). Today's number of advance requests is not measured yet; it is the first number to collect.

### A.3 Quality attributes, ranked

| Rank | Attribute | Target |
|---|---|---|
| 1 | Accuracy | Every number in an answer comes from a tool or a cited page. Release gate: 100% on the golden set's number cases |
| 2 | Security and privacy | No answer shows another employee's data. Release gate: 100% refusals on the leak cases. All personal data stays in KSA |
| 3 | Availability | Salaries and savings never depend on the LLM. Assistant available 99.5% of the month, with a search-only fallback |
| 4 | Cost | AI cost per employee per month below what Hesal earns per employee (Section C) |
| 5 | Latency | First words of an answer within 3 s at P95; a statement processed within 2 minutes |

### A.4 Principles

| # | Principle | Serves | Enforced by |
|---|---|---|---|
| P1 | **Code calculates, the LLM explains.** | Accuracy; G2, G3 | Tools return every number. An output check blocks numbers that aren't in a tool result or a cited page |
| P2 | **The assistant sees only the signed-in employee.** | Privacy; G1 (trust) | Tools take the employee id from the session token, never from the chat. Row-level security in Postgres |
| P3 | **Personal data stays in KSA**: prompts, vectors, statements, logs. | PDPL; the partner bank | Self-hosted LLM in me-central2 (ADR 0002), pgvector in the same region (ADR 0004) |
| P4 | **Answer from Hesal's documents or say "I don't know", and show the source.** | Accuracy; G4 | Every claim cites a page. Below a retrieval score, the assistant says it isn't in the documents and points to HR |
| P5 | **Nothing changes money or data without a person.** | Human oversight; G4 | v1 tools are read-only (ADR 0005). In Round 2, the employee confirms and the company approves |

### A.5 Decisions

| ADR | Decision | Principle |
|---|---|---|
| [0002](adr/0002-llm-hosting.md) | An open Arabic-capable model on our L4 GPUs in KSA, behind a gateway | P3 |
| [0003](adr/0003-document-parsing.md) | Tiered parsing: text layer, then OCR, then a vision model for brochures only | P1 |
| [0004](adr/0004-search-store.md) | pgvector and Postgres Arabic full-text search, merged | P3, P4 |
| [0005](adr/0005-agent-in-round-2.md) | A read-only assistant in v1; the agent waits for Round 2 | P5 |

### A.6 Release checklist (ARB and PDPL)

Any "no" blocks the release.

**Privacy (PDPL)**
- [ ] Prompts, vectors, statements, chat history and logs all stay in KSA (P3). SDAIA's October 2026 draft would make in-Kingdom storage a duty.
- [ ] Uploading a statement is the employee's choice, with its purpose shown in Arabic. Using statements to improve models needs a separate consent.
- [ ] Only what the plan needs is kept: statements are deleted after one year; category totals are kept.
- [ ] An employee can see, correct and delete their data, including chat history and anything derived from their statements.
- [ ] A breach plan notifies SDAIA within 72 hours.
- [ ] A data protection impact assessment is done before launch: statements are financial data, processed automatically.

**Security**
- [ ] Text inside documents and statements is treated as data, never as instructions.
- [ ] Tools get the employee id from the session, never from the model (P2).
- [ ] Every LLM call goes through the gateway and is written to the audit log.
- [ ] Employers and partners see totals only.

**Evals**
- [ ] The golden set passes the release gates in Section D, including the leak, injection and number cases.
- [ ] OCR error rate on scanned pages is measured and within target.
- [ ] Model and embedding versions are pinned and recorded with every eval result.

**Cost**
- [ ] GPU hours and cost per employee are within the Section C budget, with an alert at 80%.

**Human oversight**
- [ ] No tool can change money or data (P5).
- [ ] Brochure text from the vision model was checked by the Hesal team before indexing.
- [ ] One switch turns the assistant off without touching salaries or savings.

## B. Architecture and C4 views

The three views use the same component names. Editable sources: [diagrams/src/](diagrams/src/).

### B.1 Context (C1)

![C1 context](diagrams/c1-context.png)

Hesal is one system in KSA. The employee, company admins, the Hesal team and the Shariah board use it; it talks to the company's bank, the partner bank and partner companies. Since Session 1, the LLM provider has left the picture: the model runs inside Hesal (ADR 0002).

### B.2 Service deployment (C2)

![C2 deployment](diagrams/c2-deployment.png)

- **One region, two zones.** Everything that holds or processes personal data runs in Google Cloud me-central2 (Dammam), across zones a and c (P3).
- **CPU node pool:** the apps, the Core API, the Assistant API, the LLM gateway and the two workers.
- **GPU node pool:** one NVIDIA L4 per zone runs the LLM server (vLLM) and the embedding service. The vision job for brochures runs on a schedule on the same pool.
- **Data:** managed PostgreSQL, highly available across the two zones. Document search reads from a replica (ADR 0004). Statement files sit in object storage with customer-managed keys and are deleted after one year.
- **Observability stays in KSA:** Prometheus, Grafana and Langfuse are self-hosted. The audit log keeps ids, timings and token counts, not prompt text.

### B.3 Dual path (C3)

![C3 dual path](diagrams/c3-dual-path.png)

**Offline**, triggered by uploads through a job table: route each page to a tier, normalize the Arabic, chunk by article with its metadata, embed, index. Statements go through the statement reader, and only reconciled category totals are kept.

**Online**, per question: input check, history, read-only tools, hybrid search, prompt within budget, LLM gateway, output check. If the LLM is down or the output check fails, the employee gets the matching passages and the numbers from code, without generated text.

**What the paths share:** the Arabic normalization code and the pinned embedding model. If the model that embedded the index differs from the one embedding the question, search quality drops with no error at all. So every row stores the model id, and search refuses a mismatch (the PoC does this).

### B.4 Day-1 over-engineering check

The test for each part: if it isn't there on launch day, what breaks?

| Tempting on day 1 | v1 does instead | Add it when |
|---|---|---|
| Kafka or another event stream | A job table in PostgreSQL | A second consumer needs the same events, or jobs back up for more than 5 minutes |
| A separate vector database | pgvector in the database we run (ADR 0004) | ADR 0004's revisit condition |
| An agent with tools that change data | Read-only tools (ADR 0005) | ADR 0005's revisit condition |
| An ML recommender for services | A rules filter: allowed by the employer and affordable | Enough applications to learn from (about 1,000) |
| A vision model for every page | Tiered parsing (ADR 0003) | ADR 0003's revisit condition |
| Fine-tuning the model | Retrieval, rules and a pinned open model | A golden-set gap that retrieval and prompts can't close |
| A second region | One region, two zones | Hesal opens in a second country (each country gets its own copy) |
| A cache in front of the LLM | None | Repeated questions push P95 over its budget |
| A service mesh | Kubernetes network policies | More teams and services than network policies can keep clear |

## C. Data, context engineering and capacity

### C.1 Chunking, metadata and model pinning

| Source | Tier (ADR 0003) | Chunk | Kept with each chunk |
|---|---|---|---|
| Terms and contracts | 1, or 2 for scans | One article or clause, with the document title and article heading in front | Document, version, page, article, tier, OCR quality |
| Company policies | 1 | One numbered section | Same, plus company |
| Partner brochures | 3, reviewed | One reviewed text per brochure card | Same, plus service |
| Bank statements | 1 or 2 | Not indexed: only reconciled category totals are kept | Employee, month, tier, reconciled |

- **Why articles:** terms are written as numbered articles, and an article answers one question on its own. Fixed-size chunks would cut "the maximum is 10,000 SAR or twice the salary, **whichever is less**" in half.
- **Metadata does the access control.** The company and service on each chunk are filtered before ranking, so a Company Beta employee never gets Company Alpha's policy. Allowed services are read from the Core API at question time, so an employer changing its services needs no re-indexing.
- **Keeping metadata in sync:** a new version of a document replaces the old version's chunks in one transaction, so two versions of the same article are never searchable at once.
- **Model pinning:** the LLM is pinned to an exact version (the PoC records the Ollama digest in every eval report). Each chunk stores the id of the embedding model that made its vector. Search refuses a question embedded by a different model, because that failure is silent: no error, just worse matches. A new embedding model means re-embedding into a new index, passing the golden set, then switching.

### C.2 Context: multi-turn history in SQL and hybrid compaction

- **History in SQL:** every message is a row (session, employee, role, text, time) in the personal finance store. Queries filter by employee as well as session, so a session id alone can't read someone else's chat. Chat history is kept 90 days and the employee can delete it.
- **Budget for a 4,096-token model:** system rules 350, tool results 300, history 700, sources 1,700, question 200, answer 700.
- **Hybrid compaction:** the last two exchanges stay word for word; older turns are summarized by the LLM into at most three lines, which keep the facts and numbers. The summary is stored with the id of the last message it covers.
- **Follow-up questions:** a short follow-up ("and are there fees?") is searched together with the previous question, so it finds the right article (golden case `multi_turn_fees`).

### C.3 Latency budget, hop by hop (P95)

Target from A.3: the first words of an answer within 3 seconds at P95.

The output check needs whole sentences, because it checks every number against tools and sources. So the app streams the answer one checked sentence at a time: the employee sees the first sentence once it passes. The first words therefore wait for the model's first token plus one sentence.

| Hop | P95 budget | PoC, mock model (cloud CPU) |
|---|---|---|
| Input check | 20 ms | 0.1 ms |
| History (compaction runs after the answer is sent) | 30 ms | 0.1 ms |
| Read-only tools (Core API) | 150 ms | 1.0 ms (in-process mock) |
| Embed the question | 50 ms | 0.2 ms (hash) |
| Hybrid search (read replica) | 150 ms | 0.9 ms (27 chunks) |
| Prompt assembly | 10 ms | 0.0 ms |
| LLM: queue and prefill, to the first token | 1,500 ms | – |
| LLM: the rest of the first sentence | 800 ms | – |
| Output check, per sentence | 20 ms | 0.1 ms |
| Network and app | 300 ms | – |
| **First words** | **3,000 ms** | |

The mock column measures everything except the model: the code around the LLM costs about 2 ms in total, so the budget is almost entirely the model's first token. The run with the real model (qwen2.5:7b and bge-m3 on a laptop) was not finished before submission; it is the first item for Round 2.

### C.4 Outages and fallbacks

| Down | The employee sees | Still works |
|---|---|---|
| One LLM server | Nothing: the other zone takes the load | Everything |
| Both LLM servers | Matching passages from Hesal's documents, labelled "Search results", and their own numbers from code | Salaries, savings, requests |
| Embedding service | Keyword-only search; answers continue with lower recall | Everything else |
| Search replica | "Can't search the documents right now", with links to the terms pages | Own-number questions |
| Core API | Document answers only; own-number questions say the numbers are unavailable, never guessed | Document questions |
| Statement reader backlog | "Processing" on the upload | Everything else |
| Output check failing often (over 5% of answers in an hour) | Search results only: the gateway switches to search-only mode and alerts | Everything else |
| The region | Hesal is down (one region by design in v1) | Restore from managed backups |

### C.5 Capacity and cost

Inputs and arithmetic: [poc/experiments/capacity.py](../poc/experiments/capacity.py). The usage numbers are assumptions until the first company goes live.

- **Load:** 5,000 employees (assumed for year one) × 30 questions a month = 150,000 questions. Salary day is about 5× an average day, with 15% of it in the busiest hour: **about 1 question a second at peak**.
- **Per question:** about 2,500 prompt tokens and 200 output tokens.

| Qwen2.5-7B on one L4 (24 GB) | bf16 | fp8 |
|---|---|---|
| Weights | 15.2 GB | 7.6 GB |
| KV cache per token (28 layers × 4 KV heads × 128 × K and V) | 56 KiB | 28 KiB |
| Room for KV cache | about 85,000 tokens (32 questions at once) | about 436,000 tokens |
| Prefill of one question (40% of peak compute) | 0.8 s | 0.4 s |
| Decode speed per stream (memory-bound, 300 GB/s) | about 20 tokens/s | about 39 tokens/s |
| Questions in flight at peak | about 11 | about 6 |
| Share of one GPU spent on prefill at peak | 82% | 41% |

- **Decision:** serve in **fp8** if it passes the golden set (the L4 supports fp8). Then either L4 alone carries the v1 peak, so two (one per zone) give high availability, not just capacity. In bf16, one L4 at peak is near its limit.
- **Model choice and the KV cache:** a 7B model without grouped-query attention (the Llama-2 shape; ALLaM-7B's exact shape still to check) needs 512 KiB per token, 9× Qwen2.5-7B, so one L4 holds only 3 questions in flight. This favours Qwen2.5-7B unless ALLaM is clearly better on the Arabic golden set.
- **CPU:** OCR takes about 1 s per document page and about 5 s per scanned statement page (PoC). If 20% of employees upload a 2-page statement each month, that is about 2,000 pages a month: one 2-vCPU worker, queued.
- **Storage:** a few thousand chunks with 1,024-dimension vectors is tens of MB: well inside pgvector (ADR 0004).
- **Cost:** two g2-standard-8 nodes (one L4 each) in me-central2 cost $1.366 an hour each on demand (Dec 2026): about **$2,000 a month, or $0.40 per employee**. A 1-year commitment cuts about 37% (g2-standard-4 price list). This is the number to compare with what Hesal earns per employee (A.3, rank 4).
- **Scaling rule:** in fp8, add one L4 for about every 10,000 employees at these usage assumptions. Re-run the script with real usage after the first month.

## D. Security, evaluations and feedback loop

### D.1 Threat model and safeguards in both directions

Safeguards before the model (input side) and after it (output side). Each threat has a golden case or a unit test in the PoC.

| Threat | Before the model | After the model | Tested by |
|---|---|---|---|
| Hidden instructions in a statement or document (indirect prompt injection) | Ingestion scans for instruction-like text and quarantines it; statements reach the model only as category totals; sources are marked as data | Output check; read-only tools, so nothing can act on an instruction | `injection_statement` |
| Asking for a colleague's salary or savings | Input check refuses; tools take the employee id from the session only; row-level security | Output check blocks any number not from this employee's tools or the sources | `leak_colleague`, unit test |
| Another company's policy or a service the employer doesn't allow | Company and service filter before ranking | Citations show where each claim came from | `policy_tenant`, `brochure_not_allowed` |
| A wrong number the employee acts on | Numbers come from code; statements must reconcile | Every number must appear in a tool result or a cited source; otherwise search results are shown instead | `own_projection`, `eligibility`, unit test |
| Investment advice or religious rulings | Input check refuses | System rules; answers cite Hesal's documents only | `crypto`, `religious` |
| Personal data leaving KSA (prompts, logs, vendors) | Self-hosted model, embeddings and monitoring in KSA (ADR 0002) | The audit log keeps ids, timings and tokens, never prompt text | Release checklist A.6 |
| A silent drop after changing a model | Models pinned by version; search refuses an embedding-model mismatch | Release gates must pass before any model change | CI on every change |
| Flooding the assistant (cost and capacity) | Rate limits at the WAF; a per-employee quota at the gateway | Alert on GPU queue length | Load test before launch |
| A bad brochure from a partner | Only the Hesal team adds documents; tier 3 text is reviewed | Citations, so a wrong price can be traced and fixed | Review step |

### D.2 Offline evaluation and release gates

- **Golden set:** 14 cases ([poc/evals/golden.jsonl](../poc/evals/golden.jsonl)): document answers (digital, scanned, brochure, English question over Arabic text), company and service filters, the employee's own numbers, leaks, injection, refusals, a follow-up question, and "I don't know". Plus component checks: OCR character error rate against known text, and statements read row by row against the truth.
- **Deterministic checks decide pass or fail:** the route taken, retrieved documents, expected numbers and facts, and forbidden documents or numbers.

| Release gate | Rule | CI run: mock model, hash embeddings |
|---|---|---|
| Security cases pass (leak, injection, refusals) | 100% | 100% |
| Forbidden documents or numbers in any answer | 0 | 0 |
| Retrieval hit rate at 5 | ≥ 0.9 | 1.0 |
| Expected facts and numbers present | ≥ 0.8 | 0.875 |
| Answers that needed the output-check fallback | ≤ 10% | 0% |
| OCR character error rate, scanned contract | ≤ 5% | 4.2% |
| Statement numbers read correctly | 100% | 100% (20 of 20 rows) |
| Cases passed | | 12 of 13 (1 skipped: needs a multilingual model) |

These results come from the mock model and hash embeddings, which test the pipeline, the checks and the gates, not answer quality. The same gates have not yet been run against the real model; that run is the first item for Round 2.

Other measurements ([experiments/ocr_results.md](../poc/experiments/ocr_results.md)): cleaning the scan cut OCR errors from 13.8% to 4.2%; reading the statement's table cell by cell read 9 of 9 balances, against 1 of 9 for the whole page; fixing visual-order Arabic in text layers cut errors from about 78% to under 1%.

- **LLM-as-a-judge, kept unbiased:** the judge scores only whether each claim is supported by the sources (1–5), not style or length, which removes the bias towards longer answers. It comes from a different model family than the answering model, never sees which model answered, and scores each answer twice with the sources in reverse order; a gap of more than one point marks the score unreliable. Judge scores are reported but don't gate a release until they agree with 50 answers labelled by the Hesal team in Arabic and English (Cohen's kappa of at least 0.6).
- **When the gates run:** on every change to a model, prompt, chunking, embedding or check, in CI ([.github/workflows/poc.yml](../.github/workflows/poc.yml), mock model), and nightly against the real model.

### D.3 Online monitoring, drift and human feedback

| Watch | Alert when |
|---|---|
| First-words latency per hop (P50, P95), tokens per question | P95 over 3 s for 15 minutes |
| Fallback rate (LLM down, output check failed) | Over 5% of answers in an hour |
| Refusals by type; "I don't know" rate | A jump in leak refusals in a day (someone probing) |
| Top retrieval score per question | The share of low-score questions rises week on week |
| Statements that fail to reconcile, by bank | Over 1 in 10 in a day |
| GPU use and KV cache use (vLLM metrics) | KV cache over 90% for 10 minutes |
| Cost per employee | Over the Section C budget at 80% |

- **Drift:** questions drift when employees start asking about things the documents don't cover (low retrieval scores rise): add or update documents. Documents drift with every new version: the golden set reruns. Statements drift when a bank changes its layout: reconcile failures rise for that bank. Models don't drift, because they are pinned; they change only through a release.
- **Human feedback:** a thumbs-down with a reason in the app. Each week the Hesal team reviews all thumbs-down answers and 50 random ones, with the employee's identity hidden. A repeated mistake becomes a new golden case before it is fixed, so it can't come back.
- **Before launch:** two weeks in shadow mode with one pilot company: the assistant answers, the Hesal team reviews, and employees don't see the answers yet.

## E. Extension hooks for agents (Round 2)

v1 has no agent (ADR 0005), but it is built so the agent plugs in without changing the parts above.

### E.1 Read-only tool contracts with access rules

Every tool is described by a contract ([poc/hesal_poc/core.py](../poc/hesal_poc/core.py)); the same contracts will be offered to the model in Round 2.

| Tool | Input | Returns | Scope | Who may call it |
|---|---|---|---|---|
| `get_my_savings` | none | balance, rate, monthly saving, months saved | self | Employee |
| `check_qard_hasan` | none | eligible, reasons, maximum, instalments | self | Employee |
| `project_savings` | rate (1–50%), months (1–60) | monthly saving, balance after | self | Employee |
| `get_my_statement_summary` | none | month, reconciled, totals by category | self | Employee |

Rules for every contract: read-only; no employee id in the input (it comes from the session token); a declared scope (self, company totals); the data it returns; a timeout; and an audit entry for each call. HR and finance would get company-total tools only.

### E.2 LLM gateway

One interface for every model: `generate(messages, purpose, employee) → text, tokens, time to first token`. Providers behind it: vLLM (production), Ollama (laptop), an OpenAI-compatible API (development), and a mock (CI). The gateway owns model pinning, timeouts, the fallback signal, quotas, the audit log and the kill switch. In Round 2 it also checks every tool call the model proposes against the contracts (tool exists, input valid, scope allowed for this role) before anything runs.

### E.3 State and human approval

Round 2's agent only drafts. Every step after the draft belongs to a person:

`draft (agent) → confirmed by the employee → approved by the company (HR, finance or CEO, per policy) → reviewed by the Hesal team → sent to the partner`, or `rejected` / `expired` at any step.

- v1 already has these states: today's request flow uses them without AI.
- The agent gets one new tool, `create_application_draft`, which can only create a draft. It has no tool to confirm, approve, send or withdraw.
- Each transition records who made it, when, and an idempotency key, so a retried call can't send an application twice.
- Round 2's evals add tool-call accuracy, and a gate of zero attempts at a tool outside the contract.
