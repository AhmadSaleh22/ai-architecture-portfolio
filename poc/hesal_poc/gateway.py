"""LLM gateway (Section E). One interface for every model; the assistant never calls a model
directly. The gateway pins the model, times each call, writes the audit log and turns provider
errors into GatewayUnavailable, so the caller can fall back to search results."""
import hashlib
import json
import os
import re
import time
import urllib.request

from . import config
from .arabic import normalize, search_tokens


class GatewayUnavailable(RuntimeError):
    pass


class MockLLM:
    """Deterministic stand-in for tests and CI. Builds the answer from the tool results and the
    best-matching sentence of the provided sources, and cites it. It never invents numbers,
    so tests of the output check inject a bad answer on purpose."""
    id = "mock-extractive-v1"

    def chat(self, messages, purpose):
        user = messages[-1]["content"]
        if purpose == "compact":
            qs = re.findall(r"^user: (.*)$", user, flags=re.M)
            return {"text": "Earlier questions: " + " | ".join(qs), "prompt_tokens": None, "output_tokens": None, "ttft_ms": 0.0}
        q = user.split("QUESTION:", 1)[-1].strip()
        arabic = bool(re.search(r"[؀-ۿ]", q))
        parts = []
        tools = re.search(r"TOOL RESULTS:\n(.*?)\n\n", user, flags=re.S)
        if tools and tools.group(1).strip() != "(none)":
            for line in tools.group(1).strip().splitlines():
                name, _, payload = line.partition(": ")
                parts.append(_describe_tool(name, json.loads(payload), arabic))
        sources = re.findall(r"\[S(\d+)\] [^\n]*\n([^\n]*)", user)
        if sources:
            qt = set(search_tokens(q))
            wants_number = bool(re.search(r"\bكم\b|how much|how many", q.lower()))
            best = None
            for sid, text in sources:
                for sent in re.split(r"(?<=[.!؟?])\s+", text):
                    score = len(qt & set(search_tokens(sent))) + (1.5 if wants_number and re.search(r"\d", sent) else 0)
                    if best is None or score > best[0]:
                        best = (score, sid, sent.strip())
            if best and best[0] > 0:
                lead = "" if arabic else "From Hesal's documents: "
                parts.append(f"{lead}{best[2]} [S{best[1]}]")
        if not parts:
            parts.append("لا أجد هذا في وثائق حاصل. يمكنك سؤال الموارد البشرية." if arabic
                         else "I can't find this in Hesal's documents. Please ask HR.")
        return {"text": "\n".join(parts), "prompt_tokens": None, "output_tokens": None, "ttft_ms": 0.0}


CATEGORY_AR = {"income": "الدخل", "housing": "السكن", "instalments": "الأقساط", "education": "التعليم", "health": "الصحة",
               "transport": "المواصلات", "food": "الطعام", "bills": "الفواتير", "other": "أخرى"}


def _fmt(x):
    return f"{x:,.2f}".rstrip("0").rstrip(".") if isinstance(x, float) else (f"{x:,}" if isinstance(x, int) else str(x))


def _describe_tool(name, r, arabic):
    if name == "project_savings":
        return (f"إذا ادخرت {_fmt(r['monthly_saving'])} ريال شهريًا لمدة {r['months']} شهرًا، يصبح رصيدك {_fmt(r['balance_after'])} ريال "
                f"(رصيدك الآن {_fmt(r['balance_now'])} ريال)." if arabic else
                f"Saving {_fmt(r['monthly_saving'])} SAR a month for {r['months']} months brings your savings to {_fmt(r['balance_after'])} SAR.")
    if name == "check_qard_hasan":
        if r["eligible"]:
            return (f"أنت مؤهل للقرض الحسن. الحد الأعلى لك {_fmt(r['max_amount'])} ريال على {r['max_instalments']} قسطًا كحد أقصى." if arabic else
                    f"You can apply for qard hasan, up to {_fmt(r['max_amount'])} SAR over at most {r['max_instalments']} instalments.")
        ar = {"months": "مدة الادخار {have} أشهر والمطلوب {need}", "balance": "رصيد الادخار {have} ريال والمطلوب {need}",
              "active_qard": "لديك قرض حسن قائم"}
        en = {"months": "saved for {have} months; {need} needed", "balance": "savings balance {have} SAR; {need} needed",
              "active_qard": "you already have a qard hasan"}
        reasons = [(ar if arabic else en)[x["code"]].format(have=_fmt(x.get("have")), need=_fmt(x.get("need"))) for x in r["reasons"]]
        return ("لست مؤهلًا بعد: " + "؛ ".join(reasons)) if arabic else ("Not eligible yet: " + "; ".join(reasons))
    if name == "get_my_savings":
        return (f"رصيد ادخارك {_fmt(r['savings_balance'])} ريال." if arabic else f"Your savings balance is {_fmt(r['savings_balance'])} SAR.")
    if name == "get_my_statement_summary":
        if not r.get("month"):
            return "لا يوجد كشف حساب مرفوع." if arabic else "No statement uploaded."
        names = CATEGORY_AR if arabic else {}
        tot = "، ".join(f"{names.get(k, k)}: {_fmt(v)}" for k, v in r["totals_by_category"].items())
        return (f"مصاريفك في {r['month']} حسب الفئة: {tot}." if arabic else f"Your spending in {r['month']} by category: {tot}.")
    return json.dumps(r, ensure_ascii=False)


class OllamaLLM:
    def __init__(self, model):
        self.model = model
        with urllib.request.urlopen(config.OLLAMA_URL + "/api/tags", timeout=10) as r:
            tags = json.loads(r.read())
        digest = next((m["digest"][:12] for m in tags.get("models", []) if m["name"] in (model, model + ":latest")), None)
        if not digest:
            raise RuntimeError(f"Ollama model {model} is not pulled. Run: ollama pull {model}")
        self.id = f"ollama:{model}@{digest}"

    def chat(self, messages, purpose):
        body = {"model": self.model, "messages": messages, "stream": True,
                "options": {"temperature": 0, "seed": 7, "num_ctx": config.CONTEXT_TOKENS, "num_predict": config.BUDGET["answer"]}}
        req = urllib.request.Request(config.OLLAMA_URL + "/api/chat", data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
        t0, ttft, text, last = time.perf_counter(), None, [], {}
        with urllib.request.urlopen(req, timeout=180) as r:
            for line in r:
                msg = json.loads(line)
                piece = msg.get("message", {}).get("content", "")
                if piece and ttft is None:
                    ttft = (time.perf_counter() - t0) * 1000
                text.append(piece)
                last = msg
        return {"text": "".join(text), "prompt_tokens": last.get("prompt_eval_count"), "output_tokens": last.get("eval_count"),
                "ttft_ms": ttft or (time.perf_counter() - t0) * 1000}


class OpenAICompatibleLLM:
    """For a vLLM server (production, ADR 0002) or a free-tier API in development."""
    def __init__(self, model):
        self.model, self.id = model, f"openai:{model}@{config.OPENAI_BASE_URL}"

    def chat(self, messages, purpose):
        body = {"model": self.model, "messages": messages, "temperature": 0, "max_tokens": config.BUDGET["answer"]}
        req = urllib.request.Request(config.OPENAI_BASE_URL.rstrip("/") + "/chat/completions", data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json", "Authorization": f"Bearer {os.environ.get(config.OPENAI_API_KEY_ENV, '')}"})
        t0 = time.perf_counter()
        with urllib.request.urlopen(req, timeout=120) as r:
            out = json.loads(r.read())
        ms = (time.perf_counter() - t0) * 1000
        u = out.get("usage", {})
        return {"text": out["choices"][0]["message"]["content"], "prompt_tokens": u.get("prompt_tokens"),
                "output_tokens": u.get("completion_tokens"), "ttft_ms": ms}


def get_llm(spec=None):
    spec = spec or config.LLM
    if spec == "mock":
        return MockLLM()
    kind, _, model = spec.partition(":")
    return {"ollama": OllamaLLM, "openai": OpenAICompatibleLLM}[kind](model)


class Gateway:
    def __init__(self, llm=None, audit_path=None):
        self.llm = llm or get_llm()
        self.audit_path = audit_path or (config.STATE / "audit.jsonl")
        config.STATE.mkdir(parents=True, exist_ok=True)

    def generate(self, messages, purpose, employee_id):
        t0 = time.perf_counter()
        try:
            out = self.llm.chat(messages, purpose)
            ok, err = True, None
        except Exception as e:  # provider down, timeout, bad response
            out, ok, err = {}, False, type(e).__name__
        out["total_ms"] = (time.perf_counter() - t0) * 1000
        self._audit({"ts": time.time(), "purpose": purpose, "model": self.llm.id, "ok": ok, "error": err,
                     "employee": hashlib.sha256(("hesal-poc:" + employee_id).encode()).hexdigest()[:12],
                     "prompt_tokens": out.get("prompt_tokens"), "output_tokens": out.get("output_tokens"),
                     "ttft_ms": round(out.get("ttft_ms") or 0, 1), "total_ms": round(out["total_ms"], 1)})
        if not ok:
            raise GatewayUnavailable(err)
        return out

    def _audit(self, rec):
        # No prompt or answer text in the audit log: it is personal data. Ids, timings, tokens only.
        with open(self.audit_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
