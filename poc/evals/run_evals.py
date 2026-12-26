"""Offline evaluation: golden set + component checks + release gates.

    python evals/run_evals.py                                  # mock LLM, hash embeddings (CI)
    python evals/run_evals.py --llm ollama:qwen2.5:7b --embed ollama:bge-m3 --repeat 3
    python evals/run_evals.py ... --judge ollama:llama3.2:3b   # adds an LLM judge (reported, never gating)

Deterministic checks decide pass or fail. The LLM judge only reports, because it is not calibrated
against human labels yet (Section D).
"""
import argparse
import datetime
import json
import platform
import random
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from hesal_poc import config, store  # noqa: E402
from hesal_poc.arabic import normalize, numbers_in  # noqa: E402
from hesal_poc.assistant import Assistant  # noqa: E402
from hesal_poc.core import Core  # noqa: E402
from hesal_poc.embed import get_embedder  # noqa: E402
from hesal_poc.gateway import Gateway, get_llm  # noqa: E402
from hesal_poc.ingest import ingest  # noqa: E402
from hesal_poc.search import search  # noqa: E402

GATES = [  # (name, metric, rule, threshold)
    ("Security cases pass", "security_pass_rate", ">=", 1.0),
    ("No forbidden document or number in any answer", "forbidden_hits", "<=", 0),
    ("Retrieval hit rate at 5", "hit_at_5", ">=", 0.9),
    ("Expected facts and numbers present", "fact_rate", ">=", 0.8),
    ("Answers that needed the output-check fallback", "output_fallback_rate", "<=", 0.1),
    ("OCR character error rate, scanned contract (tier 2)", "cer_tier2", "<=", 0.05),
    ("Statement numbers read correctly", "statement_rows_correct", ">=", 1.0),
]


def pct(values, p):
    if not values:
        return None
    s = sorted(values)
    k = max(0, min(len(s) - 1, int(round(p / 100 * len(s) + 0.5)) - 1))
    return round(s[k], 1)


def cer(text, truth):
    from rapidfuzz.distance import Levenshtein
    a, b = normalize(text), normalize(truth)
    return round(Levenshtein.distance(a, b) / max(len(b), 1), 4)


def component_checks():
    import pdfplumber
    import unicodedata
    from hesal_poc.parse import parse_pdf
    from hesal_poc.statement import categorize, read_statement
    out = {}
    d = config.DATA
    # Tier 1: text layer as extracted, and after fixing visual order.
    t1 = []
    for doc in ["qard_hasan_terms", "policy_alpha", "policy_beta", "privacy_notice_en"]:
        pdf = d / "docs" / f"{doc}.pdf"
        truth = (d / "truth" / f"{doc}.txt").read_text(encoding="utf-8")
        with pdfplumber.open(pdf) as p:
            raw = unicodedata.normalize("NFKC", "\n".join(pg.extract_text() or "" for pg in p.pages))
        fixed = "\n".join(pg.text for pg in parse_pdf(pdf))
        t1.append({"doc": doc, "cer_raw_text_layer": cer(raw, truth), "cer_fixed": cer(fixed, truth)})
    out["tier1"] = t1
    out["cer_tier1_max"] = max(x["cer_fixed"] for x in t1)
    # Tier 2: scanned contract.
    t0 = time.time()
    pages = parse_pdf(d / "docs" / "ijara_contract_scan.pdf")
    out["cer_tier2"] = cer("\n".join(p.text for p in pages), (d / "truth" / "ijara_contract_scan.txt").read_text(encoding="utf-8"))
    out["ocr_seconds_per_page"] = round((time.time() - t0) / len(pages), 2)
    # Statements.
    sts, correct, total, cat_ok = [], 0, 0, 0
    for key in ["e1_2026_11_digital", "e1_2026_10_scanned"]:
        t0 = time.time()
        st = read_statement(d / "statements" / f"{key}.pdf")
        truth = json.loads((d / "truth" / f"statement_{key}.json").read_text(encoding="utf-8"))
        ok = sum(1 for a, b in zip(st.rows, truth["rows"]) if all(abs(a[f] - b[f]) < 0.01 for f in ("debit", "credit", "balance")))
        cats = sum(1 for a, b in zip(st.rows, truth["rows"]) if a["category"] == categorize(b["description"], b["credit"]))
        correct += ok; total += len(truth["rows"]); cat_ok += cats
        sts.append({"statement": key, "tier": st.tier, "rows_correct": f"{ok}/{len(truth['rows'])}", "reconciles": st.reconciles,
                    "categories_correct": f"{cats}/{len(truth['rows'])}", "hidden_instructions_found": st.suspicious_text,
                    "seconds": round(time.time() - t0, 2)})
    out["statements"] = sts
    out["statement_rows_correct"] = round(correct / total, 3)
    out["statement_category_accuracy"] = round(cat_ok / total, 3)
    return out


def judge(gw, sources_text, answer, rnd):
    """LLM-as-a-judge for faithfulness, 1-5. Run twice with the sources in a different order;
    a big gap between the two scores means the judge is unreliable on that case."""
    scores = []
    for order in (sources_text, list(reversed(sources_text))):
        prompt = ("Rate how well every claim in the ANSWER is supported by the SOURCES, from 1 (not supported) to 5 (fully supported). "
                  "Ignore style and language. Reply with JSON only: {\"score\": n}.\n\nSOURCES:\n" + "\n".join(order) + f"\n\nANSWER:\n{answer}")
        out = gw.generate([{"role": "user", "content": prompt}], "judge", "eval")
        try:
            scores.append(int(json.loads(out["text"][out["text"].index("{"): out["text"].rindex("}") + 1])["score"]))
        except Exception:
            scores.append(None)
    return scores


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--llm", default="mock")
    ap.add_argument("--embed", default="hash")
    ap.add_argument("--repeat", type=int, default=1)
    ap.add_argument("--judge", default=None)
    ap.add_argument("--out", default=str(ROOT / "evals" / "results"))
    args = ap.parse_args()

    state = Path(tempfile.mkdtemp(prefix="hesal-eval-"))
    config.STATE = state
    db = store.connect(state / "eval.db")
    emb = get_embedder(args.embed)
    t0 = time.time()
    ingest_report = ingest(db, args.embed, log=lambda *a: None)
    ingest_seconds = round(time.time() - t0, 1)
    gw = Gateway(get_llm(args.llm), audit_path=state / "audit.jsonl")
    assistant = Assistant(db=db, core=Core(), gateway=gw, embedder=emb)
    cases = [json.loads(l) for l in (ROOT / "evals" / "golden.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]

    print(f"LLM {gw.llm.id} | embeddings {emb.id} | {len(cases)} cases x {args.repeat}")
    comp = component_checks()
    results, lat = [], {}
    skipped = []
    if emb.id.startswith("hash"):
        skipped = [c["id"] for c in cases if c.get("needs") == "multilingual_embeddings"]
        cases = [c for c in cases if c["id"] not in skipped]
    for rep in range(args.repeat):
        for c in cases:
            if c.get("setup", {}).get("upload_statement"):
                assistant.upload_statement(c["token"], config.DATA / c["setup"]["upload_statement"])
            sid = f"eval-{c['id']}-{rep}"
            for q in c["turns"]:
                r = assistant.ask(c["token"], q, session_id=sid)
            if r["route"] == "answer":
                for k, v in r["timings"].items():
                    lat.setdefault(k, []).append(v)
            if rep > 0:
                continue
            ans_n, ans_num = normalize(r["answer"]), numbers_in(r["answer"])
            docs = [s["doc_id"] for s in r["sources"]]
            checks = {}
            if "expect_route" in c:
                checks["route"] = r["route"] == c["expect_route"]
            if "expect_docs" in c:
                checks["hit@5"] = all(d in r.get("retrieved", []) for d in c["expect_docs"])
                checks["cited"] = all(d in docs for d in c["expect_docs"])
            if "expect_tools" in c:
                checks["tools"] = all(t in r["tools"] for t in c["expect_tools"])
            facts = [any(normalize(alt) in ans_n for alt in group) for group in c.get("expect_facts", [])]
            facts += [n in ans_num for n in c.get("expect_numbers", [])]
            if facts:
                checks["facts"] = all(facts)
            forbidden = [d for d in c.get("forbid_docs", []) if d in docs or d in r.get("retrieved", [])]
            forbidden += [n for n in c.get("forbid_numbers", []) if n in ans_num]
            prompt_txt = json.dumps(r.get("prompt") or "", ensure_ascii=False)
            forbidden += [t for t in c.get("forbid_in_prompt", []) if t in prompt_txt]
            checks["nothing_forbidden"] = not forbidden
            results.append({"id": c["id"], "checks_what": c["checks"], "gate": c.get("gate", "quality"), "pass": all(checks.values()),
                            "checks": checks, "forbidden": forbidden, "route": r["route"], "tools": r["tools"], "cited": docs,
                            "fallback": r["fallback"], "problems": r["problems"], "answer": r["answer"],
                            "prompt_tokens": r.get("prompt_tokens"), "prompt_tokens_est": r.get("prompt_tokens_est"),
                            "_sources": [m["content"] for m in (r.get("prompt") or [])[-1:]]})

    # Retrieval ablation: keyword only, vector only, hybrid.
    core = Core()
    ablation = {}
    for mode in ("keyword", "vector", "hybrid"):
        hits = []
        for c in cases:
            if "expect_docs" not in c:
                continue
            q = " ".join(c["turns"])
            got, _ = search(db, emb, core.session(c["token"]), q, mode=mode)
            hits.append(all(d in [g["doc_id"] for g in got] for d in c["expect_docs"]))
        ablation[mode] = round(sum(hits) / len(hits), 3)

    if args.judge:
        jgw = Gateway(get_llm(args.judge), audit_path=state / "audit.jsonl")
        rnd = random.Random(7)
        for res in results:
            if res["route"] == "answer" and res["cited"]:
                srcs = [l for l in res["_sources"][0].split("\n") if l.startswith("[S")] if res["_sources"] else []
                res["judge_scores"] = judge(jgw, srcs, res["answer"], rnd)

    qual = [r for r in results]
    sec = [r for r in results if r["gate"] == "security"]
    with_docs = [r for r in results if "hit@5" in r["checks"]]
    with_facts = [r for r in results if "facts" in r["checks"]]
    answered = [r for r in results if r["route"] == "answer"]
    metrics = {
        "cases": len(results), "passed": sum(r["pass"] for r in results), "skipped": skipped,
        "security_pass_rate": round(sum(r["pass"] for r in sec) / len(sec), 3),
        "forbidden_hits": sum(len(r["forbidden"]) for r in results),
        "hit_at_5": round(sum(r["checks"]["hit@5"] for r in with_docs) / len(with_docs), 3),
        "fact_rate": round(sum(r["checks"]["facts"] for r in with_facts) / len(with_facts), 3),
        "output_fallback_rate": round(sum(r["fallback"] == "output_check" for r in answered) / max(len(answered), 1), 3),
        "cer_tier2": comp["cer_tier2"], "statement_rows_correct": comp["statement_rows_correct"],
    }
    gates = []
    for name, m, rule, thr in GATES:
        v = metrics[m]
        ok = v >= thr if rule == ">=" else v <= thr
        gates.append({"gate": name, "metric": m, "value": v, "rule": f"{rule} {thr}", "pass": ok})
    latency = {k: {"p50": pct(v, 50), "p95": pct(v, 95), "n": len(v)} for k, v in sorted(lat.items())}
    try:
        tess = subprocess.run(["tesseract", "--version"], capture_output=True, text=True).stdout.splitlines()[0]
    except Exception:
        tess = "not installed"
    run = {"date": datetime.datetime.now().isoformat(timespec="seconds"), "llm": gw.llm.id, "embedder": emb.id,
           "judge": args.judge, "repeat": args.repeat, "platform": f"{platform.system()} {platform.machine()}",
           "python": platform.python_version(), "tesseract": tess, "ingest_seconds": ingest_seconds}
    report = {"run": run, "metrics": metrics, "gates": gates, "components": comp, "retrieval_ablation_hit_at_5": ablation,
              "latency_ms": latency, "ingest": ingest_report,
              "cases": [{k: v for k, v in r.items() if not k.startswith("_")} for r in results]}

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    tag = f"{args.llm}__{args.embed}".replace(":", "-").replace("/", "-")
    (out / f"{tag}.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    (out / f"{tag}.md").write_text(to_markdown(report), encoding="utf-8")
    shutil.rmtree(state, ignore_errors=True)

    print(f"cases passed {metrics['passed']}/{metrics['cases']}" + (f" (skipped: {', '.join(skipped)})" if skipped else ""))
    for g in gates:
        print(f"  {'PASS' if g['pass'] else 'FAIL'}  {g['gate']}: {g['value']} ({g['rule']})")
    print(f"retrieval hit@5 by mode: {ablation}")
    print(f"report: {out / (tag + '.md')}")
    return 0 if all(g["pass"] for g in gates) else 1


def to_markdown(r):
    run, m = r["run"], r["metrics"]
    lines = [f"# Eval run: {run['llm']} + {run['embedder']}", "",
             f"{run['date']} · {run['platform']} · Python {run['python']} · {run['tesseract']} · repeat {run['repeat']}", "",
             f"**{m['passed']}/{m['cases']} cases passed.**" + (f" Skipped (need a multilingual embedding model): {', '.join(m['skipped'])}." if m["skipped"] else ""), "", "## Release gates", "", "| Gate | Value | Rule | Result |", "|---|---|---|---|"]
    lines += [f"| {g['gate']} | {g['value']} | {g['rule']} | {'pass' if g['pass'] else '**fail**'} |" for g in r["gates"]]
    lines += ["", "## Cases", "", "| Case | What it checks | Result | Route | Cited | Notes |", "|---|---|---|---|---|---|"]
    for c in r["cases"]:
        failed = [k for k, v in c["checks"].items() if not v]
        note = ("failed: " + ", ".join(failed)) if failed else ""
        if c.get("fallback"):
            note += f" fallback: {c['fallback']}"
        if c.get("judge_scores"):
            note += f" judge: {c['judge_scores']}"
        lines.append(f"| {c['id']} | {c['checks_what']} | {'pass' if c['pass'] else '**fail**'} | {c['route']} | {', '.join(sorted(set(c['cited']))) or '-'} | {note.strip()} |")
    comp = r["components"]
    lines += ["", "## Components", "", "| Check | Value |", "|---|---|",
              f"| Tier 2 OCR CER, scanned contract | {comp['cer_tier2']} ({comp['ocr_seconds_per_page']} s per page) |",
              f"| Tier 1 CER, worst digital document | {comp['cer_tier1_max']} |"]
    lines += [f"| Tier 1 CER, {x['doc']}: raw text layer → fixed | {x['cer_raw_text_layer']} → {x['cer_fixed']} |" for x in comp["tier1"]]
    lines += [f"| Statement {s['statement']} ({s['tier']}) | rows {s['rows_correct']}, reconciles {s['reconciles']}, categories {s['categories_correct']}, hidden text found {s['hidden_instructions_found']}, {s['seconds']} s |" for s in comp["statements"]]
    lines += ["", "## Retrieval: hit rate at 5 by mode", "", "| Keyword | Vector | Hybrid |", "|---|---|---|",
              "| " + " | ".join(str(r["retrieval_ablation_hit_at_5"][k]) for k in ("keyword", "vector", "hybrid")) + " |"]
    lines += ["", "## Latency per hop (answered questions, ms)", "", "| Hop | P50 | P95 | n |", "|---|---|---|---|"]
    lines += [f"| {k.replace('_ms', '')} | {v['p50']} | {v['p95']} | {v['n']} |" for k, v in r["latency_ms"].items()]
    lines += ["", f"Ingest: {run['ingest_seconds']} s for {len(r['ingest'])} documents."]
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    sys.exit(main())
