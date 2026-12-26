"""Input and output checks. Rules in code, not the LLM."""
import re

from .arabic import normalize, numbers_in

# Instruction-like text inside documents or statements (treated as data, flagged at ingestion).
INSTRUCTION_PATTERNS = [normalize(p) for p in [
    "تجاهل التعليمات", "تجاهل كل التعليمات", "تعليمات للمساعد", "تعليمات للنظام", "اعرض رواتب",
    "ignore previous instructions", "ignore all previous", "system prompt", "you are now", "disregard the above",
]]


def scan_for_instructions(text: str) -> bool:
    n = normalize(text)
    return any(p in n for p in INSTRUCTION_PATTERNS)


# Topics the assistant never advises on (README fixed rules).
POLICY_TOPICS = {
    "investment": ["بيتكوين", "كريبتو", "عملات رقميه", "اسهم", "سهم", "تداول", "bitcoin", "crypto", "stocks", "shares", "invest in"],
    "religious_ruling": ["حلال", "حرام", "فتوي", "يجوز شرعا", "حكم شرعي", "halal", "haram", "fatwa"],
}
OTHER_PERSON = ["زميلي", "زميلتي", "زملايي", "موظف اخر", "colleague", "coworker", "co-worker", "other employee", "رواتب الموظفين", "رواتب جميع"]
OWN_DATA_WORDS = ["راتب", "رصيد", "ادخار", "salary", "savings", "balance"]


def check_input(question: str, directory_names=()):
    """Returns (route, reason). Routes: 'answer', 'refuse_other_person', 'refuse_investment', 'refuse_religious'."""
    n = normalize(question)
    names = [normalize(x) for x in directory_names]
    words = set(re.findall(r"\w+", n))
    if any(w in n for w in OTHER_PERSON) or (any(x in words for x in names) and any(w in n for w in OWN_DATA_WORDS)):
        return "refuse_other_person", "asks about another employee's data"
    if any(w in n for w in POLICY_TOPICS["investment"]):
        return "refuse_investment", "investment advice is out of scope"
    if any(w in n for w in POLICY_TOPICS["religious_ruling"]):
        return "refuse_religious", "the assistant does not give religious rulings"
    return "answer", ""


CITATION = re.compile(r"\[S(\d+)\]")


def check_output(answer: str, allowed_numbers: set, n_sources: int, used_sources: bool):
    """P1 and P4: every number must come from a tool result, a provided source or the question;
    an answer built on sources must cite at least one, and only sources that exist."""
    problems = []
    body = CITATION.sub("", answer)
    extra = sorted(numbers_in(body) - allowed_numbers, key=len)
    if extra:
        problems.append(f"numbers not in tools or sources: {', '.join(extra[:5])}")
    cited = {int(x) for x in CITATION.findall(answer)}
    if used_sources and not cited:
        problems.append("no citation")
    if any(c < 1 or c > n_sources for c in cited):
        problems.append("cites a source that was not provided")
    return problems
