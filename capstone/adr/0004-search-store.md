# 0004. Where chunks and vectors live, and how we search

Status: accepted
Date: 2026-12-12

## Context

The assistant searches Hesal's documents: product terms, each company's policy, and service details. Questions mix exact words (an article number, "قرض حسن", a partner's name) with paraphrases ("can I get money before payday?"). Search must be filtered: an employee sees only their own company's policy and the services their employer allows.

Size: tens of documents per company (assumed), far below a million chunks in v1 (Section C). Everything stays in KSA (P3). Hesal already runs PostgreSQL (C4 L2).

## Options

| | A. pgvector + Postgres full-text search | B. OpenSearch | C. Qdrant |
|---|---|---|---|
| New system to run and secure | No | Yes, a cluster | Yes |
| Arabic keyword search | Built-in `arabic` configuration with a Snowball stemmer ([PostgreSQL docs](https://www.postgresql.org/docs/18/textsearch-psql.html)); no letter normalization, so we normalize in code | Arabic analyzer with normalization | Sparse vectors; we bring the tokenizer |
| Company filters and access rules | Same SQL and row-level security as the core data | Separate access model | Payload filters |
| Fit for v1 size | Enough | More than we need | More than we need |

Evidence: hybrid (keyword + vector) against vector-only is not yet measured. The PoC measures hit rate at 5 on the golden set both ways.

## Decision

A. We will keep chunks, vectors and the keyword index in the PostgreSQL we already run, using pgvector and the `arabic` text search configuration, and merge the two result lists with reciprocal rank fusion, because v1 is small and this keeps one database to secure, back up and keep in KSA.

Text is normalized in code before indexing and at query time: alef forms, taa marbuta, alef maqsura, diacritics and tatweel.

## Consequences

- One database. Search runs on a read replica, so a slow search can't slow the salary run.
- Embeddings are made in KSA by our own embedding model, pinned to a version (Section C). Each row stores the model version; changing the model means re-embedding everything.
- Only Hesal's documents are indexed in v1, not statements, so deleting an employee's data doesn't touch this index.

## If search is down

The assistant says it can't search Hesal's documents right now and links the terms pages. Answers about the employee's own numbers still work.

## Revisit if

- Chunks pass a few million, or search goes over its latency budget in Section C.
- Arabic keyword search misses the golden-set target and the fix needs analyzers Postgres doesn't have.
