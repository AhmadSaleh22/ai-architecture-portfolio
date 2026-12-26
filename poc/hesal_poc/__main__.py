"""Command line for the PoC.

    python -m hesal_poc ingest
    python -m hesal_poc upload --token tok-e1 data/statements/e1_2026_11_digital.pdf
    python -m hesal_poc ask --token tok-e1 "ما هو الحد الأعلى للقرض الحسن؟"
    python -m hesal_poc chat --token tok-e1
    python -m hesal_poc ask --token tok-e1 --llm-down "..."     # shows the fallback

Tokens tok-e1 (Sara, Company Alpha), tok-e2 (Khalid, Alpha) and tok-e3 (Mona, Company Beta) are fictional.
"""
import argparse
import json
import sys
import uuid

from . import config, store
from .assistant import Assistant
from .gateway import Gateway, get_llm
from .ingest import ingest


class _Down:
    id = "simulated-outage"

    def chat(self, messages, purpose):
        raise ConnectionError("LLM server unreachable (simulated)")


def _print(r, verbose):
    print("\n" + r["answer"])
    if r["sources"]:
        print("\nSources:")
        for s in r["sources"]:
            print(f"  [S{s['S']}] {s['title']} – {s['section']} (page {s['page']}, tier {s['tier']})")
    t = r["timings"]
    meta = f"route={r['route']}"
    if r["tools"]:
        meta += f" tools={','.join(r['tools'])}"
    if r["fallback"]:
        meta += f" fallback={r['fallback']}"
    meta += f" total={t['total_ms']:.0f} ms"
    if "llm_ttft_ms" in t:
        meta += f" first-token={t['llm_ttft_ms']:.0f} ms"
    print(f"\n({meta})")
    if verbose:
        print(json.dumps({k: v for k, v in r.items() if k not in ("answer", "prompt")}, ensure_ascii=False, indent=2))


def main(argv=None):
    ap = argparse.ArgumentParser(prog="hesal_poc")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("ingest")
    up = sub.add_parser("upload"); up.add_argument("--token", required=True); up.add_argument("pdf")
    for name in ("ask", "chat"):
        p = sub.add_parser(name)
        p.add_argument("--token", required=True)
        p.add_argument("--session")
        p.add_argument("--llm-down", action="store_true")
        p.add_argument("-v", "--verbose", action="store_true")
        if name == "ask":
            p.add_argument("question")
    a = ap.parse_args(argv)

    if a.cmd == "ingest":
        ingest()
        return 0
    gw = Gateway(_Down()) if getattr(a, "llm_down", False) else Gateway(get_llm())
    asst = Assistant(gateway=gw)
    if a.cmd == "upload":
        print(json.dumps(asst.upload_statement(a.token, a.pdf), ensure_ascii=False, indent=2))
        return 0
    sid = a.session or str(uuid.uuid4())
    if a.cmd == "ask":
        _print(asst.ask(a.token, a.question, session_id=sid), a.verbose)
        return 0
    print(f"Hesal assistant ({gw.llm.id}). Session {sid}. Empty line to quit.")
    while True:
        try:
            q = input("\n> ").strip()
        except EOFError:
            break
        if not q:
            break
        _print(asst.ask(a.token, q, session_id=sid), a.verbose)
    return 0


if __name__ == "__main__":
    sys.exit(main())
