"""Offline path: documents -> tiered parsing -> normalize -> chunk by article -> embed -> index."""
import json
import re
import time

import numpy as np

from . import config, store
from .arabic import search_tokens
from .embed import get_embedder
from .guards import scan_for_instructions
from .parse import parse_pdf

HEADING = re.compile(r"^\s*(المادة|البند)\s*\d+|^\s*\d+\s*[.)]\s*\S")


def chunk_pages(doc, pages):
    """One chunk per article or clause; the document title goes in front of each chunk,
    so a chunk read on its own still says which document it is from."""
    chunks = []
    for p in pages:
        lines = [l.strip() for l in p.text.splitlines() if l.strip()]
        if p.tier == "3-reviewed":
            body = " ".join(l for l in lines if not l.startswith("<!--"))
            if body.startswith(doc["title"]):
                body = body[len(doc["title"]):].lstrip(" .:")
            chunks.append({"page": p.number, "section": doc["title"], "body": body, "tier": p.tier, "quality": p.quality})
            continue
        current = None
        for line in lines:
            if HEADING.match(line):
                if current:
                    chunks.append(current)
                current = {"page": p.number, "section": line, "body": "", "tier": p.tier, "quality": p.quality}
            elif current:
                current["body"] += (" " if current["body"] else "") + line
        if current:
            chunks.append(current)
    for c in chunks:
        c["text"] = f"{doc['title']} – {c['section']}: {c['body']}" if c["section"] != doc["title"] else f"{doc['title']}: {c['body']}"
    return [c for c in chunks if c["body"]]


def ingest(db=None, embed_spec=None, log=print):
    db = db or store.connect()
    emb = get_embedder(embed_spec)
    manifest = json.loads((config.DATA / "manifest.json").read_text(encoding="utf-8"))
    store.reset_documents(db)
    report = []
    for doc in manifest["documents"]:
        t0 = time.time()
        reviewed = None
        if doc.get("reviewed_text"):
            reviewed = (config.DATA / doc["reviewed_text"]).read_text(encoding="utf-8")
        pages = parse_pdf(config.DATA / doc["path"], kind=doc["kind"], reviewed_text=reviewed)
        chunks = chunk_pages(doc, pages)
        vecs = emb.embed([c["text"] for c in chunks])
        for c, v in zip(chunks, vecs):
            suspicious = scan_for_instructions(c["text"])   # quarantined, never retrieved
            db.execute("""INSERT INTO chunks (doc_id,title,version,kind,company_id,service,page,section,tier,quality,
                          text,tokens,embedding,embed_model,suspicious) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                       (doc["doc_id"], doc["title"], doc["version"], doc["kind"], doc.get("company_id"), doc.get("service"),
                        c["page"], c["section"], c["tier"], c["quality"], c["text"], " ".join(search_tokens(c["text"])),
                        np.asarray(v, dtype=np.float32).tobytes(), emb.id, int(suspicious)))
        tiers = sorted({p.tier for p in pages})
        report.append({"doc_id": doc["doc_id"], "pages": len(pages), "tiers": tiers, "chunks": len(chunks),
                       "quality": round(min(p.quality for p in pages), 3), "seconds": round(time.time() - t0, 2)})
        log(f"  {doc['doc_id']:<28} tier {','.join(tiers):<11} {len(chunks):>2} chunks  quality {report[-1]['quality']}")
    store.set_meta(db, "embed_model", emb.id)
    db.commit()
    log(f"indexed with {emb.id}")
    return report
