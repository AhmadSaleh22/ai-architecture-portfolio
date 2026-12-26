"""Writes the three capstone diagrams as draw.io files, with the same component names in each.

    python make_diagrams.py        # then export PNG/SVG with draw.io (see ../README.md)
The .drawio files are the editable sources; edit them in draw.io directly after the first run.
"""
from pathlib import Path
from xml.sax.saxutils import escape

OUT = Path(__file__).parent

PERSON = "rounded=1;whiteSpace=wrap;html=1;fillColor=#08427b;fontColor=#ffffff;strokeColor=#073b6f;arcSize=20;"
SYSTEM = "rounded=1;whiteSpace=wrap;html=1;fillColor=#1168bd;fontColor=#ffffff;strokeColor=#0b4884;"
CONT = "rounded=1;whiteSpace=wrap;html=1;fillColor=#438dd5;fontColor=#ffffff;strokeColor=#3c7fc0;"
STEP = "rounded=1;whiteSpace=wrap;html=1;fillColor=#dae8fc;strokeColor=#6c8ebf;fontColor=#1a1a1a;"
EXT = "rounded=1;whiteSpace=wrap;html=1;fillColor=#999999;fontColor=#ffffff;strokeColor=#8a8a8a;"
DB = "shape=cylinder3;whiteSpace=wrap;html=1;boundedLbl=1;backgroundOutline=1;size=12;fillColor=#438dd5;fontColor=#ffffff;strokeColor=#3c7fc0;"
GPU = "rounded=1;whiteSpace=wrap;html=1;fillColor=#2d6a4f;fontColor=#ffffff;strokeColor=#1b4332;"
HUMAN = "rounded=1;whiteSpace=wrap;html=1;fillColor=#fff2cc;strokeColor=#d6b656;fontColor=#1a1a1a;"
LATER = "rounded=1;whiteSpace=wrap;html=1;fillColor=#ffffff;strokeColor=#999999;dashed=1;fontColor=#666666;"
BOUND = "rounded=1;whiteSpace=wrap;html=1;fillColor=none;dashed=1;strokeColor=#666666;verticalAlign=top;align=left;spacingLeft=10;spacingTop=4;fontColor=#333333;fontStyle=1;"
LANE = "rounded=0;whiteSpace=wrap;html=1;fillColor=#f5f5f5;strokeColor=#cccccc;verticalAlign=top;align=left;spacingLeft=10;spacingTop=6;fontColor=#333333;fontStyle=1;fontSize=13;"
NOTE = "text;html=1;whiteSpace=wrap;align=left;verticalAlign=top;fontColor=#333333;fontSize=11;"
EDGE = "edgeStyle=orthogonalEdgeStyle;rounded=1;html=1;fontSize=10;strokeColor=#555555;fontColor=#333333;endArrow=block;endFill=1;"
DASHED = EDGE + "dashed=1;strokeColor=#b85450;fontColor=#b85450;"


class Diagram:
    def __init__(self, name, w, h):
        self.name, self.w, self.h, self.cells, self.n = name, w, h, [], 0

    def box(self, title, kind, desc, x, y, w, h, style, font=12):
        self.n += 1
        label = f"<b>{escape(title)}</b>"
        if kind:
            label += f"<br><font style='font-size:{font - 2}px'>[{escape(kind)}]</font>"
        if desc:
            label += f"<br><font style='font-size:{font - 1}px'>{escape(desc)}</font>"
        cid = f"v{self.n}"
        self.cells.append(f'<mxCell id="{cid}" value="{escape(label, {chr(34): "&quot;"})}" style="{style}fontSize={font};" vertex="1" parent="1">'
                          f'<mxGeometry x="{x}" y="{y}" width="{w}" height="{h}" as="geometry"/></mxCell>')
        return cid

    def text(self, value, x, y, w, h, style=NOTE):
        self.n += 1
        cid = f"t{self.n}"
        self.cells.append(f'<mxCell id="{cid}" value="{escape(value, {chr(34): "&quot;"})}" style="{style}" vertex="1" parent="1">'
                          f'<mxGeometry x="{x}" y="{y}" width="{w}" height="{h}" as="geometry"/></mxCell>')
        return cid

    def edge(self, a, b, label="", style=EDGE, exit=None, entry=None, via=None):
        self.n += 1
        st = style
        if exit:
            st += f"exitX={exit[0]};exitY={exit[1]};exitDx=0;exitDy=0;"
        if entry:
            st += f"entryX={entry[0]};entryY={entry[1]};entryDx=0;entryDy=0;"
        pts = ""
        if via:
            pts = '<Array as="points">' + "".join(f'<mxPoint x="{x}" y="{y}"/>' for x, y in via) + "</Array>"
        lab = st + "labelBackgroundColor=#ffffff;" if label else st
        self.cells.append(f'<mxCell id="e{self.n}" value="{escape(label)}" style="{lab}" edge="1" parent="1" source="{a}" target="{b}">'
                          f'<mxGeometry relative="1" as="geometry">{pts}</mxGeometry></mxCell>')

    def write(self, filename):
        xml = (f'<mxfile host="drawio"><diagram id="{filename}" name="{escape(self.name)}">'
               f'<mxGraphModel grid="1" gridSize="10" guides="1" connect="1" arrows="1" page="1" pageScale="1" '
               f'pageWidth="{self.w}" pageHeight="{self.h}" background="#ffffff" math="0" shadow="0"><root><mxCell id="0"/><mxCell id="1" parent="0"/>'
               + "".join(self.cells) + "</root></mxGraphModel></diagram></mxfile>\n")
        (OUT / f"{filename}.drawio").write_text(xml, encoding="utf-8")


def c1():
    d = Diagram("C1 Context", 1240, 760)
    d.text("<b>C1 – System context: Hesal</b><br>Who uses Hesal and which systems it talks to. All personal data stays in KSA.", 20, 10, 900, 40, NOTE + "fontSize=13;")
    emp = d.box("Employee", "Person", "Saves, asks about terms and their own numbers, uploads a bank statement", 40, 90, 230, 110, PERSON)
    adm = d.box("Company admins", "Person", "HR, finance and CEO: manage salaries, approve requests, see totals only", 340, 90, 250, 110, PERSON)
    team = d.box("Hesal team", "Person", "Adds documents and services, reviews brochure text, submits applications", 660, 90, 250, 110, PERSON)
    sh = d.box("Shariah board", "Person", "Approves qard hasan and lease-to-own terms", 980, 90, 220, 110, PERSON)
    hes = d.box("Hesal", "Software system, KSA", "Salaries, savings, qard hasan, lease-to-own, services, and an assistant that answers from Hesal's Arabic documents and the employee's own numbers. The LLM runs inside Hesal (ADR 0002).", 340, 320, 560, 150, SYSTEM, 13)
    cb = d.box("Company's bank", "External system", "Pays salaries", 60, 600, 220, 90, EXT)
    pb = d.box("Partner bank", "External system", "Savings accounts in the employee's name", 360, 600, 240, 90, EXT)
    pc = d.box("Partner companies", "External system", "Insurance, cars, devices; receive applications the employee confirmed", 680, 600, 260, 90, EXT)
    d.edge(emp, hes, "asks, uploads statements (HTTPS)", exit=(0.5, 1), entry=(0.1, 0))
    d.edge(adm, hes, "manage, approve", exit=(0.5, 1), entry=(0.4, 0))
    d.edge(team, hes, "documents, services, reviews", exit=(0.5, 1), entry=(0.75, 0))
    d.edge(sh, hes, "approved terms", exit=(0.5, 1), entry=(0.95, 0))
    d.edge(hes, cb, "salary run", exit=(0.1, 1), entry=(0.5, 0))
    d.edge(hes, pb, "monthly savings transfer", exit=(0.4, 1), entry=(0.5, 0))
    d.edge(hes, pc, "applications (people approve them)", exit=(0.8, 1), entry=(0.5, 0))
    d.text("Changed since Session 1: no external LLM provider (self-hosted in KSA, ADR 0002); the application agent waits for Round 2 (ADR 0005).", 960, 600, 260, 100)
    d.write("c1-context")


def c2():
    d = Diagram("C2 Service deployment", 1700, 1080)
    d.text("<b>C2 – Service deployment: Hesal v1</b><br>Containers and where they run. Everything inside the region box stays in KSA.", 20, 10, 1100, 40, NOTE + "fontSize=13;")
    emp = d.box("Employee", "Person", "Web or mobile", 40, 110, 170, 70, PERSON)
    adm = d.box("Company admins", "Person", "HR, finance, CEO", 40, 220, 170, 70, PERSON)
    team = d.box("Hesal team", "Person", "", 40, 330, 170, 60, PERSON)
    d.box("Google Cloud me-central2 (Dammam, KSA) · two zones (a, c)", "", "", 250, 62, 1210, 1000, BOUND, 13)
    lb = d.box("Load balancer + WAF", "Managed, HTTPS", "TLS, rate limits", 280, 150, 170, 100, CONT)
    d.box("Kubernetes · CPU node pool, both zones", "", "", 480, 100, 640, 450, BOUND)
    X1, X2, X3, W = 510, 720, 930, 170
    app = d.box("Employee app", "Web / mobile backend", "", X1, 140, W, 90, CONT)
    asst = d.box("Assistant API", "Service", "Input check, history, tools, search, output check", X2, 140, W, 90, CONT)
    gw = d.box("LLM gateway", "Service", "Pinned models, timeouts, fallback; writes the audit log", X3, 140, W, 90, CONT)
    portal = d.box("Admin portal", "Web", "Totals only", X1, 280, W, 90, CONT)
    core = d.box("Core API", "Service", "Accounts, savings, requests, approvals", X2, 280, W, 90, CONT)
    rules = d.box("Rules engine", "Code", "Eligibility, affordability, allowed services", X3, 280, W, 90, CONT)
    ingest = d.box("Document ingestion worker", "Batch", "Tiered parsing, chunking; jobs from a Postgres table (no Kafka)", X1, 420, W, 100, CONT)
    reader = d.box("Statement reader", "Worker", "Tiers 1–2, reconcile, category totals", X2, 420, W, 100, CONT)
    mon = d.box("Monitoring", "Prometheus, Grafana, Langfuse", "Self-hosted in KSA", X3, 420, W, 100, CONT)
    d.box("Kubernetes · GPU node pool: 1× NVIDIA L4 (24 GB) per zone", "", "", 1140, 100, 290, 450, BOUND)
    llm = d.box("LLM server", "vLLM", "Open Arabic-capable 7B model, pinned version (ADR 0002)", 1170, 140, 230, 100, GPU)
    emb = d.box("Embedding service", "Pinned multilingual model", "Same model for documents and questions", 1170, 280, 230, 90, GPU)
    vis = d.box("Vision batch job", "Scheduled, brochures only", "Output reviewed by the Hesal team (ADR 0003)", 1170, 420, 230, 100, GPU)
    idx = d.box("Documents index", "PostgreSQL + pgvector + arabic FTS, read replica", "Written by the ingestion worker; searched by the Assistant API (ADR 0004)", 490, 640, 220, 120, DB)
    pfs = d.box("Personal finance store", "PostgreSQL, encrypted", "Statement totals and chat history, read by the Assistant API; no employer access", 740, 640, 200, 120, DB)
    coredb = d.box("Core DB", "Managed PostgreSQL, HA across zones", "Employees, salaries, savings, requests, job table", 970, 640, 210, 120, DB)
    files = d.box("File storage", "Object storage, customer-managed keys", "Uploads; statements deleted after 1 year", 1210, 640, 220, 120, DB)
    audit = d.box("Audit log", "Append-only", "AI answers and tool calls: ids, timings, tokens; no prompt text", 740, 800, 200, 100, DB)
    keys = d.box("Key management", "Managed KMS", "Keys stay in KSA", 1210, 800, 220, 80, CONT)
    cb = d.box("Company's bank", "External", "Salary run", 1490, 640, 190, 66, EXT)
    pb = d.box("Partner bank", "External", "Monthly savings transfer", 1490, 720, 190, 66, EXT)
    pc = d.box("Partner companies", "External", "Approved applications", 1490, 800, 190, 66, EXT)
    d.edge(emp, lb, "HTTPS", entry=(0, 0.25)); d.edge(adm, lb, "HTTPS", entry=(0, 0.55)); d.edge(team, lb, "HTTPS", entry=(0, 0.85))
    d.edge(lb, app, exit=(1, 0.3), entry=(0, 0.5))
    d.edge(lb, portal, exit=(1, 0.75), entry=(0, 0.5), via=[(470, 225), (470, 325)])
    d.edge(app, asst, "questions", exit=(1, 0.5), entry=(0, 0.5))
    d.edge(app, core, exit=(0.8, 1), entry=(0, 0.3), via=[(646, 255), (700, 255), (700, 307)])
    d.edge(portal, core, exit=(1, 0.75), entry=(0, 0.75))
    d.edge(asst, core, "read-only tools", exit=(0.5, 1), entry=(0.5, 0))
    d.edge(core, rules, exit=(1, 0.5), entry=(0, 0.5))
    d.edge(asst, gw, exit=(1, 0.5), entry=(0, 0.5))
    d.edge(gw, llm, "generate", exit=(1, 0.5), entry=(0, 0.45))
    d.edge(asst, emb, "embed question", exit=(0.85, 1), entry=(0, 0.5), via=[(864, 262), (1125, 262), (1125, 325)])
    d.edge(ingest, emb, "embed chunks", exit=(1, 0.25), entry=(0, 0.8), via=[(700, 445), (700, 395), (1130, 395), (1130, 352)])
    d.edge(ingest, vis, "brochure pages", exit=(1, 0.8), entry=(0, 0.8), via=[(704, 500), (704, 537), (1135, 537), (1135, 500)])
    d.edge(ingest, idx, "write chunks", exit=(0.4, 1), entry=(0.4, 0))
    d.edge(asst, idx, "", exit=(0.1, 1), entry=(0.75, 0), via=[(737, 268), (708, 268), (708, 600), (655, 600)])
    d.edge(asst, pfs, "", exit=(1, 0.85), entry=(0.6, 0), via=[(910, 216), (910, 605), (860, 605)])
    d.edge(reader, pfs, "totals", exit=(0.3, 1), entry=(0.15, 0))
    d.edge(core, coredb, exit=(1, 0.9), entry=(0.4, 0), via=[(918, 361), (918, 615), (1054, 615)])
    bus = [(890, 342), (924, 342), (924, 585), (1460, 585)]
    d.edge(core, cb, "", exit=(1, 0.7), entry=(0, 0.5), via=bus + [(1460, 670)])
    d.edge(core, pb, "", exit=(1, 0.7), entry=(0, 0.5), via=bus + [(1460, 750)])
    d.edge(core, pc, "", exit=(1, 0.7), entry=(0, 0.5), via=bus + [(1460, 830)])
    d.text("<b>Sizing (Section C)</b>: two L4s, one per zone. Served in fp8, either one alone carries the v1 peak (about 1 question a second).<br>"
           "<b>Day-1 cuts</b>: no Kafka (a Postgres job table), no separate vector database (pgvector), no ML recommender "
           "(a rules filter), no agent (Round 2, ADR 0005), no service mesh.", 280, 930, 640, 90)
    d.write("c2-deployment")


def c3():
    d = Diagram("C3 Dual path", 1780, 980)
    d.text("<b>C3 – Dual path: offline ingestion and online answering</b><br>Same Arabic normalization code and the same pinned embedding model on both paths (shared, outlined in green).", 20, 10, 1300, 40, NOTE + "fontSize=13;")
    d.box("Offline path · batch, triggered by uploads through the job queue", "", "", 20, 70, 1740, 420, LANE)
    team = d.box("Hesal team", "Person", "Uploads terms, policies, brochures", 40, 120, 150, 80, PERSON)
    emp1 = d.box("Employee", "Person", "Uploads a bank statement", 40, 340, 150, 80, PERSON)
    files = d.box("File storage", "Encrypted, KSA", "", 230, 220, 130, 90, DB)
    router = d.box("Page router", "Document ingestion worker", "Text layer usable? Image-heavy?", 400, 110, 170, 90, STEP)
    t1 = d.box("Tier 1: text layer", "", "Fix visual-order Arabic", 610, 95, 170, 60, STEP)
    t2 = d.box("Tier 2: OCR", "Tesseract, Arabic", "Clean the scan first", 610, 165, 170, 60, STEP)
    t3 = d.box("Tier 3: vision batch job", "", "Brochures only", 610, 235, 170, 60, GPU)
    rev = d.box("Hesal team review", "Human", "Approves brochure text", 820, 235, 160, 60, HUMAN)
    norm1 = d.box("Normalize Arabic", "Shared code", "Alef, taa marbuta, diacritics", 1010, 110, 170, 80, STEP + "strokeColor=#2d6a4f;strokeWidth=3;")
    chunk = d.box("Chunk by article", "", "+ doc, version, company, service, page, tier, quality", 1210, 105, 180, 90, STEP)
    emb1 = d.box("Embedding service", "Pinned model id", "Stored on every row", 1420, 110, 150, 80, GPU + "strokeColor=#52b788;strokeWidth=3;")
    idx = d.box("Documents index", "pgvector + arabic FTS", "", 1600, 230, 140, 110, DB + "strokeColor=#52b788;strokeWidth=3;")
    sr = d.box("Statement reader", "Tiers 1–2", "Table cells, categories", 400, 340, 170, 80, STEP)
    rec = d.box("Reconcile", "Code", "opening + credits − debits = closing", 610, 340, 170, 80, STEP)
    ask = d.box("Ask the employee", "Human", "Upload the bank's PDF or fix flagged rows", 820, 400, 170, 70, HUMAN)
    pfs = d.box("Personal finance store", "Encrypted", "Category totals only", 1010, 330, 170, 90, DB)
    d.edge(team, files, exit=(1, 0.5), entry=(0, 0.2)); d.edge(emp1, files, exit=(1, 0.5), entry=(0, 0.8))
    d.edge(files, router, exit=(1, 0.2), entry=(0, 0.5)); d.edge(files, sr, exit=(1, 0.8), entry=(0, 0.5))
    d.edge(router, t1, exit=(1, 0.3), entry=(0, 0.5)); d.edge(router, t2, exit=(1, 0.6), entry=(0, 0.5)); d.edge(router, t3, exit=(1, 0.9), entry=(0, 0.5))
    d.edge(t3, rev)
    d.edge(t1, norm1, exit=(1, 0.5), entry=(0, 0.2)); d.edge(t2, norm1, exit=(1, 0.5), entry=(0, 0.6)); d.edge(rev, norm1, exit=(1, 0.5), entry=(0.3, 1))
    d.edge(norm1, chunk); d.edge(chunk, emb1); d.edge(emb1, idx, exit=(1, 0.5), entry=(0.5, 0))
    d.edge(sr, rec); d.edge(rec, pfs, "reconciles", exit=(1, 0.3), entry=(0, 0.4)); d.edge(rec, ask, "doesn't reconcile", DASHED, exit=(0.5, 1), entry=(0, 0.5))

    d.box("Online path · per question, P95 budget in Section C", "", "", 20, 510, 1740, 450, LANE)
    emp2 = d.box("Employee", "Person", "Asks in Arabic or English", 40, 590, 150, 80, PERSON)
    s1 = d.box("1. Input check", "Code", "Other people's data, investment, religious rulings → refuse", 230, 580, 170, 100, STEP)
    s2 = d.box("2. History", "SQL, compaction", "Last 2 exchanges + summary of older ones", 430, 580, 170, 100, STEP)
    s3 = d.box("3. Read-only tools", "Session-scoped", "Savings, eligibility, projection, statement totals", 630, 580, 170, 100, STEP)
    norm2 = d.box("Normalize Arabic", "Shared code", "", 830, 560, 150, 60, STEP + "strokeColor=#2d6a4f;strokeWidth=3;")
    emb2 = d.box("Embedding service", "Same pinned model", "", 830, 640, 150, 60, GPU + "strokeColor=#52b788;strokeWidth=3;")
    s4 = d.box("4. Hybrid search", "Keyword + vector, RRF", "Company and service filter first", 1010, 580, 170, 100, STEP)
    s5 = d.box("5. Prompt", "≤ 4,096 tokens", "Sources, tool results, history", 1210, 580, 150, 100, STEP)
    gw = d.box("6. LLM gateway", "→ LLM server (vLLM)", "Pinned model, timeout", 1390, 580, 160, 100, CONT)
    s7 = d.box("7. Output check", "Code", "Numbers from tools or sources; citations", 1580, 580, 160, 100, STEP)
    ans = d.box("Answer + sources", "", "Shown in the app", 1580, 760, 130, 70, PERSON)
    core = d.box("Core API + Rules engine", "", "", 630, 760, 170, 70, CONT)
    pfs2 = d.box("Personal finance store", "", "Chat history, totals", 430, 760, 170, 70, DB)
    audit = d.box("Audit log", "", "Ids, timings, tokens", 1210, 760, 150, 70, DB)
    fb = d.box("Fallback: search results", "No generated text", "LLM down or output check fails", 1530, 870, 210, 70, LATER)
    d.edge(emp2, s1); d.edge(s1, s2); d.edge(s2, s3)
    d.edge(s3, norm2, exit=(1, 0.3), entry=(0, 0.5)); d.edge(norm2, emb2, exit=(0.5, 1), entry=(0.5, 0)); d.edge(emb2, s4, exit=(1, 0.5), entry=(0, 0.6))
    d.edge(idx, s4, "search", exit=(0.5, 1), entry=(0.5, 0))
    d.edge(s4, s5); d.edge(s5, gw); d.edge(gw, s7); d.edge(s7, ans, exit=(0.4, 1), entry=(0.5, 0))
    d.edge(s3, core, exit=(0.5, 1), entry=(0.5, 0)); d.edge(s2, pfs2, exit=(0.5, 1), entry=(0.5, 0))
    d.edge(gw, audit, exit=(0.15, 1), entry=(1, 0.5), via=[(1414, 795)])
    d.edge(gw, fb, "LLM down", DASHED, exit=(0.6, 1), entry=(0, 0.5), via=[(1486, 905)])
    d.edge(s7, fb, "check fails", DASHED, exit=(0.95, 1), entry=(0.95, 0))
    d.edge(fb, ans, "", DASHED, exit=(0.2, 0), entry=(0.55, 1))
    d.write("c3-dual-path")


if __name__ == "__main__":
    c1(); c2(); c3()
    print("written:", ", ".join(p.name for p in sorted(OUT.glob("*.drawio"))))
