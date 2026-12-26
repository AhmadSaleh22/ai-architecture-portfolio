"""Hybrid search: keyword (BM25 over Arabic-normalized, lightly stemmed tokens) + vectors,
merged with reciprocal rank fusion. The access filter runs before ranking."""
import math
import time
from collections import Counter

import numpy as np

from . import config, store
from .arabic import search_tokens

RRF_K = 60


class ModelMismatch(RuntimeError):
    pass


def _bm25(query_toks, docs_toks, k1=1.4, b=0.75):
    n = len(docs_toks)
    avg = sum(len(d) for d in docs_toks) / max(n, 1)
    df = Counter(t for d in docs_toks for t in set(d))
    scores = []
    for d in docs_toks:
        tf = Counter(d)
        s = 0.0
        for t in set(query_toks):
            if t in tf:
                idf = math.log(1 + (n - df[t] + 0.5) / (df[t] + 0.5))
                s += idf * tf[t] * (k1 + 1) / (tf[t] + k1 * (1 - b + b * len(d) / avg))
        scores.append(s)
    return scores


def search(db, embedder, session, query, k=config.TOP_K, mode="hybrid"):
    timings = {}
    t0 = time.perf_counter()
    index_model = store.get_meta(db, "embed_model")
    if index_model != embedder.id:
        raise ModelMismatch(f"index built with {index_model}, query embedder is {embedder.id}: re-run ingest")
    # Access filter: global documents, the employee's own company, and services their employer allows.
    rows = db.execute("SELECT * FROM chunks WHERE suspicious=0 AND (company_id IS NULL OR company_id=?)", (session.company_id,)).fetchall()
    rows = [r for r in rows if not r["service"] or r["service"] in session.allowed_services]
    timings["filter_ms"] = (time.perf_counter() - t0) * 1000

    t1 = time.perf_counter()
    q_toks = search_tokens(query)
    kw = _bm25(q_toks, [r["tokens"].split() for r in rows])
    timings["keyword_ms"] = (time.perf_counter() - t1) * 1000

    t2 = time.perf_counter()
    qv = embedder.embed([query])[0]
    timings["embed_query_ms"] = (time.perf_counter() - t2) * 1000
    t3 = time.perf_counter()
    mat = np.stack([np.frombuffer(r["embedding"], dtype=np.float32) for r in rows]) if rows else np.zeros((0, len(qv)))
    vec = (mat @ qv).tolist() if rows else []
    timings["vector_ms"] = (time.perf_counter() - t3) * 1000

    kw_rank = {i: r for r, i in enumerate(sorted(range(len(rows)), key=lambda i: -kw[i])) if kw[i] > 0}
    vec_rank = {i: r for r, i in enumerate(sorted(range(len(rows)), key=lambda i: -vec[i]))}
    if mode == "keyword":
        fused = {i: 1 / (RRF_K + r) for i, r in kw_rank.items()}
    elif mode == "vector":
        fused = {i: 1 / (RRF_K + r) for i, r in vec_rank.items()}
    else:
        fused = {i: (1 / (RRF_K + kw_rank[i]) if i in kw_rank else 0) + 1 / (RRF_K + vec_rank[i]) for i in range(len(rows))}
    top = sorted(fused, key=lambda i: -fused[i])[:k]
    timings["search_total_ms"] = (time.perf_counter() - t0) * 1000
    hits = [{"chunk_id": rows[i]["id"], "doc_id": rows[i]["doc_id"], "title": rows[i]["title"], "page": rows[i]["page"],
             "section": rows[i]["section"], "tier": rows[i]["tier"], "quality": rows[i]["quality"], "text": rows[i]["text"],
             "keyword_score": round(kw[i], 3), "vector_score": round(vec[i], 3), "rrf": round(fused[i], 5)} for i in top]
    return hits, timings
