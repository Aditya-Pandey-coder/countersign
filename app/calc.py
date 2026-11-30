"""Payday calculation. Deterministic, never done by the AI.

Only CONFIRMED terms and CONFIRMED entries count. Everything else is listed as 'ask about this'.
"""
import math
from datetime import date, datetime, timedelta, timezone

from . import config, db


def effective_status(e):
    if e["status"] == "SENT" and e["created_at"]:
        try:
            age = datetime.now(timezone.utc) - datetime.fromisoformat(e["created_at"])
            if age > timedelta(hours=config.UNANSWERED_HOURS):
                return "UNANSWERED"
        except ValueError:
            pass
    return e["status"]


def month_key(d):
    return (d.year, d.month)


def payday(hid, today: date):
    terms = db.confirmed_terms(hid)
    entries = [dict(e) for e in db.entries_for_household(hid)]
    superseded = {e["supersedes_id"] for e in entries if e["supersedes_id"]}
    live = [e for e in entries if e["id"] not in superseded]
    mk = month_key(today)
    res = {"has_terms": bool(terms), "month": mk, "pay": None, "advance_cut": 0, "extra_leave_days": 0,
           "leave_cut": 0, "extra_work": 0, "deductions": 0, "already_paid": 0, "due": None,
           "open_items": [], "unagreed_advances": [], "leave_days": 0, "bonus": 0, "repaid": 0}
    for e in live:
        e["eff"] = effective_status(e)
    # advances: installment due this month for each confirmed advance with a repayment plan
    for e in live:
        if e["type"] != "advance":
            continue
        d = date.fromisoformat(e["event_date"])
        if e["eff"] != "CONFIRMED":
            if month_key(d) == mk:
                res["open_items"].append(e)
            continue
        if not e["repay_per_month"]:
            if month_key(d) == mk:
                res["unagreed_advances"].append(e)
            continue
        n = math.ceil(e["amount"] / e["repay_per_month"])
        months_since = (mk[0] - d.year) * 12 + (mk[1] - d.month)
        if 0 <= months_since < n:
            paid_before = e["repay_per_month"] * months_since
            res["advance_cut"] += min(e["repay_per_month"], e["amount"] - paid_before)
    for e in live:
        if e["type"] == "advance":
            continue
        d = date.fromisoformat(e["event_date"])
        if month_key(d) != mk:
            continue
        if e["eff"] != "CONFIRMED":
            res["open_items"].append(e)
            continue
        if e["type"] == "leave":
            res["leave_days"] += float(e["leave_days"] or 1)
        elif e["type"] == "extra_work":
            res["extra_work"] += e["amount"] or 0
        elif e["type"] == "deduction":
            res["deductions"] += e["amount"] or 0
        elif e["type"] == "salary_paid":
            res["already_paid"] += e["amount"] or 0
        elif e["type"] == "bonus":
            res["bonus"] += e["amount"] or 0
        elif e["type"] == "repaid":
            res["repaid"] += e["amount"] or 0
    if terms:
        res["pay"] = terms["monthly_pay"]
        extra = max(0.0, res["leave_days"] - (terms["paid_leave_days"] or 0))
        res["extra_leave_days"] = extra
        if terms["extra_leave_deduction"]:
            res["leave_cut"] = int(round(extra * terms["extra_leave_deduction"]))
        # cash she already returned this month replaces that much of the salary cut for advances
        res["advance_cut"] = max(0, res["advance_cut"] - res["repaid"])
        res["due"] = int(terms["monthly_pay"] - res["advance_cut"] - res["leave_cut"] + res["extra_work"] + res["bonus"]
                         - res["deductions"] - res["already_paid"])
    return res
