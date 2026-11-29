"""Ask-anything: answers questions about her own record (grounded, numbers checked) and general
questions about domestic workers' pay and rights (Gemini + Google Search, with sources).

Rule: an answer about HER money may only contain numbers that exist in her record. If the AI says
any other number, we throw the AI answer away and use the plain-code answer instead.
"""
import logging
import math
import re
from datetime import date

import httpx

from . import calc, config, db
from .i18n import MONTHS, money
from .numbers import normalize

log = logging.getLogger("countersign.answer")

MY_WORDS = ("मेरा", "मेरी", "मेरे", "मैंने", "मुझे", "मैं", "mera", "meri", "mere", "maine", "mujhe", "main", "माझा", "माझी", "माझे",
            "मी", "मला", "majha", "majhi", "mala", "my", "i ")
PAY_WORDS = ("एडवांस", "advance", "उचल", "उधार", "छुट्टी", "chutti", "chhutti", "सुट्टी", "तनख्वाह", "तनखा", "पगार", "salary",
             "हिसाब", "हिशोब", "बाकी", "बाक़ी", "baaki", "baki", "शिल्लक", "कटेगा", "कटौती", "काट", "कापले", "मिलेगा", "मिळेल",
             "एक्स्ट्रा", "extra", "पैसे", "paise", "रुपये")
ADV_LEFT = ("बाकी", "बाक़ी", "baaki", "baki", "शिल्लक", "उरले", "बचा", "बचे", "remaining", "left", "kitna bacha")
COUNT_WORDS = ("कितनी", "कितने", "कितना", "किती", "kitni", "kitne", "kitna", "how many", "how much")


def _has(t, ws):
    return any(w in t for w in ws)


# ---------------- facts from her record ----------------
def advance_status(e, today):
    """For a confirmed advance with a repayment plan: repaid before this month, due this month, left after."""
    d = date.fromisoformat(e["event_date"])
    amt, rep = e["amount"] or 0, e["repay_per_month"]
    if not rep:
        return {"amount": amt, "agreed": False}
    n = math.ceil(amt / rep)
    since = (today.year - d.year) * 12 + (today.month - d.month)
    before = min(amt, rep * max(0, since))
    due = min(rep, amt - before) if 0 <= since < n else 0
    return {"amount": amt, "agreed": True, "repay": rep, "repaid_before": before, "due_now": due,
            "left_after": max(0, amt - before - due), "date": e["event_date"]}


def record_facts(worker, today):
    """Plain-English facts for the AI, plus every number in them (for the number guard)."""
    lines = [f"Worker: {worker['name']}. Today: {today.isoformat()}. Month: {MONTHS['en'][today.month - 1]}."]
    for h in db.households_for_worker(worker["id"]):
        terms = db.current_terms(h["id"])
        p = calc.payday(h["id"], today)
        linked = "employer linked" if h["employer_id"] else "employer not linked"
        lines.append(f"Home '{h['label']}' ({linked}).")
        if terms:
            st = "confirmed by both" if terms["status"] == "CONFIRMED" else f"NOT confirmed (status {terms['status']})"
            lines.append(f"  Terms {st}: Rs {terms['monthly_pay']}/month, {terms['paid_leave_days']} paid leave days per month, "
                         f"Rs {terms['extra_leave_deduction'] or 0} cut per extra leave day.")
        if p["has_terms"]:
            lines.append(f"  This month, counting confirmed items only: leave days {fmt(p['leave_days'])} (extra {fmt(p['extra_leave_days'])}, "
                         f"cut Rs {p['leave_cut']}), advance repayment Rs {p['advance_cut']}, extra work Rs {p['extra_work']}, "
                         f"other deductions Rs {p['deductions']}, salary already received Rs {p['already_paid']}. Payday due: Rs {p['due']}.")
        else:
            lines.append("  No payday total: terms are not confirmed by both sides.")
        for e in db.entries_for_household(h["id"]):
            if e["type"] == "advance" and e["status"] == "CONFIRMED":
                a = advance_status(dict(e), today)
                if a["agreed"]:
                    lines.append(f"  Advance Rs {a['amount']} on {a['date']}: repay Rs {a['repay']}/month, repaid before this month Rs {a['repaid_before']}, "
                                 f"due this month Rs {a['due_now']}, left after this payday Rs {a['left_after']}.")
                else:
                    lines.append(f"  Advance Rs {a['amount']} on {e['event_date']}: repayment plan not agreed.")
        opens = [e for e in p["open_items"]]
        for e in opens:
            lines.append(f"  Not confirmed yet ({calc.effective_status(e)}): {e['type']} Rs {e['amount'] or 0} on {e['event_date']}.")
    facts = "\n".join(lines)
    nums = {int(float(x)) for x in re.findall(r"\d+(?:\.\d+)?", facts)}
    return facts, nums


def fmt(v):
    v = float(v or 0)
    return str(int(v)) if v.is_integer() else str(v)


def is_record_question(text, households):
    t = normalize(text)
    if _has(t, MY_WORDS) and _has(t, PAY_WORDS):
        return True
    import json
    for h in households:
        if any(a and a in t for a in json.loads(h["aliases"] or "[]")):
            return True
    return _has(t, ("हिसाब", "हिशोब", "बाकी", "baaki", "शिल्लक"))


# ---------------- plain-code answers (always available) ----------------
def rule_answer(worker, text, lang, today):
    t = normalize(text)
    hs = db.households_for_worker(worker["id"])
    import json
    target = [h for h in hs if any(a and a in t for a in json.loads(h["aliases"] or "[]"))] or hs
    hi = lang != "mr"
    if _has(t, ("एडवांस", "advance", "उचल", "उधार")):
        parts = []
        for h in target:
            for e in db.entries_for_household(h["id"]):
                if e["type"] != "advance":
                    continue
                if e["status"] != "CONFIRMED":
                    parts.append(f"{h['label']}: ₹{money(e['amount'])} एडवांस अभी पक्का नहीं है।" if hi else
                                 f"{h['label']}: ₹{money(e['amount'])} उचल अजून पक्की नाही.")
                    continue
                a = advance_status(dict(e), today)
                if not a["agreed"]:
                    parts.append(f"{h['label']}: ₹{money(a['amount'])} एडवांस, कटौती तय नहीं।" if hi else
                                 f"{h['label']}: ₹{money(a['amount'])} उचल, कपात ठरलेली नाही.")
                else:
                    parts.append(f"{h['label']}: ₹{money(a['amount'])} एडवांस में से इस महीने ₹{money(a['due_now'])} कटेगा, उसके बाद ₹{money(a['left_after'])} बाकी रहेगा।" if hi else
                                 f"{h['label']}: ₹{money(a['amount'])} उचलीपैकी या महिन्यात ₹{money(a['due_now'])} कापले जातील, नंतर ₹{money(a['left_after'])} शिल्लक राहतील.")
        if parts:
            return " ".join(parts)
        return "अभी कोई एडवांस दर्ज नहीं है।" if hi else "अजून कोणतीही उचल नोंदलेली नाही."
    if _has(t, ("छुट्टी", "chutti", "chhutti", "सुट्टी", "सुट्ट्या", "leave")):
        parts = []
        for h in target:
            p = calc.payday(h["id"], today)
            terms = db.current_terms(h["id"])
            allowed = terms["paid_leave_days"] if terms else 0
            noted = sum(1 for e in p["open_items"] if e["type"] == "leave")
            if hi:
                s = f"{h['label']}: इस महीने {fmt(p['leave_days'])} छुट्टी पक्की, {allowed} मिलती हैं"
                s += f", {fmt(p['extra_leave_days'])} ज़्यादा।" if p["extra_leave_days"] else "।"
                if noted:
                    s += f" {noted} और अभी पक्की नहीं।"
            else:
                s = f"{h['label']}: या महिन्यात {fmt(p['leave_days'])} सुट्ट्या पक्क्या, {allowed} मिळतात"
                s += f", {fmt(p['extra_leave_days'])} जास्त." if p["extra_leave_days"] else "."
            parts.append(s)
        return " ".join(parts)
    return None


GENERAL_FALLBACK = {
    "hi": "अभी मैं इस सवाल का पक्का जवाब नहीं दे सकती। मैं आपके हिसाब, एडवांस और छुट्टी के सवालों का जवाब दे सकती हूँ। हक़ और मज़दूरी के बारे में अपने इलाके की घरेलू कामगार यूनियन से पूछिए।",
    "mr": "आत्ता मी या प्रश्नाचं पक्कं उत्तर देऊ शकत नाही. मी तुमच्या हिशोब, उचल आणि सुट्टीच्या प्रश्नांची उत्तरं देऊ शकते. हक्क आणि मजुरीबद्दल तुमच्या भागातील घरकामगार संघटनेला विचारा.",
}


# ---------------- AI answers ----------------
SYSTEM = """You are Countersign, a voice assistant on WhatsApp for an Indian domestic worker who may not read.
Reply in simple spoken {language} in {script} script. At most 3 short sentences. No lists, no markdown, no emojis.
Say amounts like "₹1,500". Be warm and direct."""

RECORD_RULES = """Answer ONLY from these facts about her pay record. Do not invent or calculate new numbers; use numbers exactly as
written. If the facts don't answer it, say you don't have that in her record and suggest she records it.
FACTS:
{facts}"""

GENERAL_RULES = """She asked a general question (pay, rights, leave, government schemes for domestic workers in India, or anything else).
Use Google Search for anything factual about laws, wages or schemes, and prefer government or well-known sources.
If rules differ by state, say so. If you are not sure, say so. When you talk about rights or law, end with one short line
that this is general information and a local domestic workers' union can help with her case. Never promise legal outcomes."""


def _gemini(system, question, search=False):
    if not config.GEMINI_API_KEY:
        return None, []
    body = {"systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": question}]}],
            "generationConfig": {"temperature": 0.2, "maxOutputTokens": 400}}
    if search:
        body["tools"] = [{"google_search": {}}]
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{config.GEMINI_MODEL}:generateContent"
    try:
        with httpx.Client(timeout=15 if search else 9) as c:
            r = c.post(url, json=body, headers={"x-goog-api-key": config.GEMINI_API_KEY})
            if r.status_code >= 400 and search:
                log.warning("Gemini search %s: %s, retrying without search", r.status_code, r.text[:200])
                body.pop("tools")
                r = c.post(url, json=body, headers={"x-goog-api-key": config.GEMINI_API_KEY})
            r.raise_for_status()
            cand = r.json()["candidates"][0]
        text = "".join(p.get("text", "") for p in cand.get("content", {}).get("parts", [])).strip()
        sources = []
        for ch in (cand.get("groundingMetadata") or {}).get("groundingChunks", [])[:3]:
            w = ch.get("web") or {}
            if w.get("title"):
                sources.append({"title": w["title"], "uri": w.get("uri")})
        return clean(text), sources
    except Exception as e:
        log.warning("Gemini answer failed: %s", e)
        return None, []


def clean(text):
    text = re.sub(r"[*#_`>]+", "", text or "")
    text = re.sub(r"\s+", " ", text).strip()
    return text[:600]


def numbers_ok(answer, allowed, question):
    """Every number in the answer must come from her record or her question (small day counts allowed)."""
    q = {int(float(x)) for x in re.findall(r"\d+(?:\.\d+)?", normalize(question))}
    for x in re.findall(r"\d[\d,]*(?:\.\d+)?", answer.translate(str.maketrans("०१२३४५६७८९", "0123456789"))):
        v = int(float(x.replace(",", "")))
        if v not in allowed and v not in q and v > 31:
            return False
    return True


def answer(worker, text, lang, today):
    """Returns (spoken_text, english_gloss, sources)."""
    language, script = ("Marathi", "Devanagari") if lang == "mr" else ("Hindi", "Devanagari")
    households = db.households_for_worker(worker["id"])
    if is_record_question(text, households):
        facts, nums = record_facts(worker, today)
        ai, _ = _gemini(SYSTEM.format(language=language, script=script) + "\n" + RECORD_RULES.format(facts=facts), text)
        if ai and numbers_ok(ai, nums, text):
            return ai, "(answer from her confirmed record; every number checked against it)", []
        if ai:
            log.warning("number guard rejected AI answer: %s", ai)
        ra = rule_answer(worker, text, lang, today)
        if ra:
            return ra, "(answer worked out by plain code from her record)", []
        return None, None, []   # caller falls back to the payday account
    ai, sources = _gemini(SYSTEM.format(language=language, script=script) + "\n" + GENERAL_RULES, text, search=True)
    if ai:
        return ai, "(general information" + (", checked with web search)" if sources else ")"), sources
    return GENERAL_FALLBACK["mr" if lang == "mr" else "hi"], "(can't answer that right now; suggests asking a local domestic workers' union)", []
