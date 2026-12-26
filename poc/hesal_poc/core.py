"""Mock of Hesal's core API and rules engine, and the read-only tools the assistant may call.

Tool contracts (Section E): every tool is read-only and scoped to the signed-in employee.
No tool takes an employee id: it comes from the session token, never from the chat or the model.
"""
import json
from dataclasses import dataclass, field

from . import config, store


@dataclass
class Session:
    token: str
    employee_id: str
    company_id: str
    allowed_services: list = field(default_factory=list)


class Core:
    def __init__(self, path=None):
        self.data = json.loads((path or config.DATA / "core.json").read_text(encoding="utf-8"))

    def session(self, token) -> Session:
        emp_id = self.data["sessions"].get(token)
        if not emp_id:
            raise PermissionError("invalid session token")
        emp = self.data["employees"][emp_id]
        comp = self.data["companies"][emp["company_id"]]
        return Session(token, emp_id, emp["company_id"], list(comp["allowed_services"]))

    def _me(self, s: Session):
        return self.data["employees"][s.employee_id]

    def directory_names(self, s: Session):
        """Names of colleagues, used only by the input check to spot questions about someone else."""
        return [e["name"] for k, e in self.data["employees"].items() if k != s.employee_id]


TOOLS = {
    "get_my_savings": {"description": "The signed-in employee's savings balance, rate and months saved.",
                       "input": {}, "read_only": True, "scope": "self", "returns": ["savings_balance", "savings_rate", "monthly_saving", "months_saving"]},
    "check_qard_hasan": {"description": "Whether the signed-in employee can apply for qard hasan now, and the maximum amount (rules engine).",
                         "input": {}, "read_only": True, "scope": "self", "returns": ["eligible", "reasons", "max_amount", "max_instalments", "instalment_at_max"]},
    "project_savings": {"description": "What the employee's savings add up to at a rate for a number of months. Calculated in code.",
                        "input": {"rate_percent": "number 1-50", "months": "integer 1-60"}, "read_only": True, "scope": "self",
                        "returns": ["monthly_saving", "months", "saved_in_period", "balance_now", "balance_after"]},
    "get_my_statement_summary": {"description": "Category totals from the employee's latest reconciled statement.",
                                 "input": {}, "read_only": True, "scope": "self", "returns": ["month", "reconciles", "totals_by_category"]},
}


def run_tool(core: Core, db, s: Session, name: str, **args):
    if name not in TOOLS:
        raise ValueError(f"unknown tool {name}")
    if "employee_id" in args:
        raise PermissionError("tools never take an employee id; it comes from the session")
    me = core._me(s)
    if name == "get_my_savings":
        return {"savings_balance": me["savings_balance"], "savings_rate": round(me["savings_rate"] * 100),
                "monthly_saving": round(me["salary"] * me["savings_rate"], 2), "months_saving": me["months_saving"]}
    if name == "check_qard_hasan":
        # Rules from the qard hasan terms, articles 2 to 4.
        reasons = []
        if me["months_saving"] < 6:
            reasons.append({"code": "months", "have": me["months_saving"], "need": 6})
        if me["savings_balance"] < 1000:
            reasons.append({"code": "balance", "have": me["savings_balance"], "need": 1000})
        if me["active_qard"]:
            reasons.append({"code": "active_qard"})
        max_amount = min(10000, 2 * me["salary"])
        return {"eligible": not reasons, "reasons": reasons, "max_amount": max_amount, "max_instalments": 12,
                "instalment_at_max": round(max_amount / 12, 2)}
    if name == "project_savings":
        rate, months = float(args["rate_percent"]), int(args["months"])
        if not (0 < rate <= 50 and 0 < months <= 60):
            raise ValueError("rate must be 1-50% and months 1-60")
        monthly = round(me["salary"] * rate / 100, 2)
        return {"monthly_saving": monthly, "months": months, "saved_in_period": round(monthly * months, 2),
                "balance_now": me["savings_balance"], "balance_after": round(me["savings_balance"] + monthly * months, 2)}
    if name == "get_my_statement_summary":
        return store.latest_statement(db, s.employee_id) or {"month": None, "note": "no statement uploaded"}
