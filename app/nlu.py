"""Understanding what the worker or employer said.

Rules run first (fast, free, deterministic). Gemini is called only when rules are unsure,
and its output is always cross-checked: amounts must pass the number guard.
"""
import json
import logging
import re
from datetime import date, timedelta

import httpx

from . import config
from .numbers import find_amounts, normalize, agrees

log = logging.getLogger("countersign.nlu")

YES = {"हाँ", "हां", "हा", "हाँजी", "haan", "haa", "han", "ha", "हो", "होय", "ho", "hoy", "yes", "yeah", "सही", "sahi", "ठीक",
       "theek", "thik", "बरोबर", "barobar", "correct", "ok", "okay", "जी", "ji", "बिल्कुल", "पक्का", "pakka"}
NO = {"नहीं", "नही", "nahi", "nahin", "nai", "ना", "na", "नको", "nako", "नाही", "no", "गलत", "galat", "चूक", "chuk", "wrong"}
SEND = ("भेजो", "भेज दो", "भेजिए", "भेज", "bhejo", "bhej", "पाठव", "पाठवा", "पाठवून", "pathva", "pathav", "send")
QUERY = ("हिसाब", "hisaab", "hisab", "हिशोब", "हिशेब", "hishob", "hisheb", "balance", "कितना मिलेगा", "कितने मिलेंगे",
         "किती मिळतील", "kitna milega", "total")
LINK = ("जोड़ो", "जोडो", "जोड़", "jodo", "जोडा", "joda", "link", "connect")
TYPE_KW = {
    "advance": ("एडवांस", "एडवान्स", "advance", "adv", "ऍडव्हान्स", "अॅडव्हान्स", "उचल", "uchal", "उधार", "udhaar", "udhar"),
    "leave": ("छुट्टी", "छुट्टियां", "chutti", "chhutti", "सुट्टी", "सुट्ट्या", "sutti", "रजा", "leave", "नहीं आई", "नाही आले"),
    "extra_work": ("एक्स्ट्रा", "एक्स्ट्रा", "extra", "ज़्यादा काम", "ज्यादा काम", "जास्त काम", "मेहमान", "पाहुणे", "पार्टी"),
    "deduction": ("काट लिए", "काट लिया", "काटे", "कटौती", "कापले", "कापून", "deduct", "cut kiya", "kaat"),
    "salary_paid": ("तनख्वाह मिली", "तनखा मिली", "सैलरी मिली", "salary mili", "पगार मिळाला", "पगार दिला", "तनख्वाह दी",
                    "salary di", "पेमेंट"),
}
REPAY_KW = ("हर महीने", "हर महीना", "हर माह", "प्रति माह", "हर महिने", "हर महिना", "har mahine", "har mahina", "दर महिन्याला", "दर महिना", "dar mahinyala", "per month",
            "monthly", "प्रति महीना", "महीने में", "महिन्याला")
MONTH_KW = ("महीना", "महिना", "महीने", "mahina", "mahine", "month", "महिन्याला")
EXTRA_LEAVE_KW = ("ज़्यादा छुट्टी", "ज्यादा छुट्टी", "ज़्यादा", "ज्यादा", "जास्त सुट्टी", "जास्त", "zyada", "jyada", "extra chhutti", "extra leave")
WORK_KW = {"खाना": "cooking", "स्वयंपाक": "cooking", "jevan": "cooking", "जेवण": "cooking", "khana": "cooking", "cooking": "cooking",
           "बर्तन": "dishes", "भांडी": "dishes", "सफाई": "cleaning", "झाडू": "cleaning", "पोछा": "cleaning", "safai": "cleaning",
           "cleaning": "cleaning", "कपड़े": "laundry", "कपडे": "laundry"}
HONORIFICS = {"madam", "मैडम", "मॅडम", "मेडम", "मॅडमनी", "मैडमने", "didi", "दीदी", "ताई", "tai", "aunty", "आंटी", "ji", "जी", "bhabhi",
              "भाभी", "sir", "साहब", "saheb", "साहेब", "ने", "से", "कडून", "नी", "ka", "का", "की", "के", "चा", "ची", "चे", "ko", "को", "ला"}
MR_MARKERS = ("आहे", "नाही", "दिली", "दिले", "उचल", "सुट्टी", "पगार", "कडून", "मॅडमनी", "हिशोब", "सांगा", "पाठव", "जोडा", "होय",
              "नको", "महिन्याला", "काल", "किती", "स्वयंपाक", "मिळाला", "कापले", "बरोबर", "तारखेला")
HI_MARKERS = ("है", "नहीं", "दिया", "दिए", "छुट्टी", "तनख्वाह", "से", "हिसाब", "बताओ", "भेजो", "जोड़ो", "हाँ", "हां", "कल",
              "कितना", "महीने", "कटेगा", "मिली", "तारीख", "सही")


def detect_language(text, hint=None):
    if hint:
        h = hint.lower()
        if h.startswith("mr"):
            return "mr"
        if h.startswith("hi"):
            return "hi"
    mr = sum(1 for m in MR_MARKERS if m in text)
    hi = sum(1 for m in HI_MARKERS if m in text)
    return "mr" if mr > hi else "hi"


def _has(t, words):
    return any(w in t for w in words)


def _tokens(t):
    return set(t.split(" "))


def match_household(t, households):
    for h in households:
        for a in json.loads(h["aliases"] or "[]"):
            if a and a.lower() in t:
                return h["id"]
    return None


def make_aliases(label):
    words = [w for w in normalize(label).split(" ") if w and w not in HONORIFICS]
    return list(dict.fromkeys(words[:2])) or [normalize(label)]


def _event_date(t, today):
    m = re.search(r"(\d{1,2})\s*(तारीख|tarikh|तारखेला|तारखेस|tareekh|date|को)", t)
    if m:
        d = int(m.group(1))
        if 1 <= d <= 31:
            try:
                cand = today.replace(day=d)
            except ValueError:
                cand = None
            if cand:
                if cand > today:
                    prev = (today.replace(day=1) - timedelta(days=1))
                    try:
                        cand = prev.replace(day=d)
                    except ValueError:
                        cand = prev
                return cand, m.group(0)
    if _has(t, ("परसों", "parso", "परवा", "parva")):
        return today - timedelta(days=2), None
    if _has(t, ("कल", "kal ", "काल", "kaal", "yesterday")) or t.endswith(" kal"):
        return today - timedelta(days=1), None
    return today, None


def _repay(t, amounts_text):
    for kw in REPAY_KW:
        if kw in t:
            before, after = t.split(kw, 1)
            a_after = find_amounts(" ".join(after.split(" ")[:4]))
            if a_after:
                return int(a_after[0]), kw
            a_before = find_amounts(before)
            if len(a_before) >= 2:
                return int(a_before[-1]), kw
    # "1500 एडवांस ... 500 कटेगा" without a month word: the second amount before a deduction verb
    if any(v in t for v in ("कटेगा", "कटेंगे", "काटेंगे", "कापले जातील", "कापतील", "katega")):
        a = find_amounts(t)
        if len(a) >= 2 and a[1] < a[0]:
            return int(a[1]), None
    return None, None


def parse_worker(text, households, lang_hint=None, today=None):
    today = today or date.today()
    t = normalize(text)
    toks = _tokens(t)
    lang = detect_language(text, lang_hint)
    r = {"intent": "other", "household_id": None, "entry_type": None, "amount": None, "event_date": today.isoformat(),
         "leave_days": None, "repay_per_month": None, "monthly_pay": None, "paid_leave_days": None,
         "extra_leave_deduction": None, "work": None, "label": None, "yes": bool(toks & YES), "no": bool(toks & NO),
         "send": _has(t, SEND), "lang": lang, "confident": False}
    r["household_id"] = match_household(t, households)
    if r["household_id"] is None and len(households) == 1:
        r["household_id"] = households[0]["id"]
        r["_hh_default"] = True

    d, date_span = _event_date(t, today)
    r["event_date"] = d.isoformat()
    t_amt = t.replace(normalize(date_span), " ") if date_span else t
    amounts = [a for a in find_amounts(t_amt)]

    etype = None
    for k, kws in TYPE_KW.items():
        if _has(t, kws):
            etype = k
            break
    is_month_setup = _has(t, MONTH_KW) and not etype and amounts and not _has(t, REPAY_KW)
    if not is_month_setup and _has(t, MONTH_KW) and _has(t, ("छुट्टी", "सुट्टी", "सुट्ट्या", "chutti")) and len(amounts) >= 2 and etype == "leave":
        is_month_setup = True; etype = None

    if _has(t, QUERY):
        r["intent"] = "query_balance"; r["confident"] = True
    elif _has(t, LINK) and not amounts:
        r["intent"] = "link_employer"; r["confident"] = r["household_id"] is not None
    elif is_month_setup:
        r["intent"] = "setup_household"
        r["monthly_pay"] = int(max(amounts))
        rest = [a for a in amounts if a != max(amounts)]
        m = re.search(r"(\S+)\s+(छुट्टी|छुट्टियां|सुट्ट्या|सुट्टी|chutti|chhutti|din|दिन)", t)
        if m:
            lv = find_amounts(m.group(1))
            if lv:
                r["paid_leave_days"] = int(lv[0])
        for kw in EXTRA_LEAVE_KW:
            if kw in t:
                after = t.split(kw, 1)[1]
                a = find_amounts(after)
                if a:
                    r["extra_leave_deduction"] = int(a[0])
                break
        if r["extra_leave_deduction"] is None:
            leftovers = [a for a in rest if a != r["paid_leave_days"]]
            if leftovers:
                r["extra_leave_deduction"] = int(leftovers[-1])
        for w, v in WORK_KW.items():
            if w in t:
                r["work"] = v; break
        lab = re.split(r"[,।]", text)[0].strip()
        if r["household_id"] is None or r.get("_hh_default"):
            r["household_id"] = None if r.get("_hh_default") else r["household_id"]
            r["label"] = lab[:40]
        r["confident"] = bool(r["monthly_pay"]) and r["paid_leave_days"] is not None
    elif etype or (amounts and r["household_id"] and not (r["yes"] or r["no"])):
        r["intent"] = "record_entry"
        r["entry_type"] = etype or "advance"
        repay, _ = _repay(t_amt, t_amt)
        r["repay_per_month"] = repay
        main = [a for a in amounts if a != repay] or amounts
        if etype == "leave":
            m = re.search(r"(\S+)\s+(दिन|din|दिवस|divas|days?)", t_amt)
            r["leave_days"] = (find_amounts(m.group(1)) or [1])[0] if m else 1
            r["amount"] = None
        else:
            r["amount"] = int(main[0]) if main else None
        r["confident"] = r["household_id"] is not None and (etype == "leave" or r["amount"] is not None) and bool(etype)
    elif r["yes"] or r["no"] or r["send"]:
        r["intent"] = "answer"; r["confident"] = True
        if amounts:
            r["amount"] = int(amounts[-1])
    elif amounts:
        r["intent"] = "amount_only"; r["amount"] = int(amounts[-1]); r["confident"] = True
    return r


# ---------------- Gemini ----------------
SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "intent": {"type": "STRING", "enum": ["record_entry", "setup_household", "link_employer", "query_balance", "answer", "other"]},
        "household": {"type": "STRING", "nullable": True},
        "entry_type": {"type": "STRING", "enum": ["advance", "leave", "extra_work", "deduction", "salary_paid", "none"]},
        "amount": {"type": "NUMBER", "nullable": True},
        "days_ago": {"type": "INTEGER", "nullable": True},
        "day_of_month": {"type": "INTEGER", "nullable": True},
        "leave_days": {"type": "NUMBER", "nullable": True},
        "repay_per_month": {"type": "NUMBER", "nullable": True},
        "monthly_pay": {"type": "NUMBER", "nullable": True},
        "paid_leave_days": {"type": "NUMBER", "nullable": True},
        "extra_leave_deduction": {"type": "NUMBER", "nullable": True},
        "household_label": {"type": "STRING", "nullable": True},
    },
    "required": ["intent", "entry_type"],
}

PROMPT = """You extract structured data from what an Indian domestic worker said (Hindi, Marathi, English or a mix).
She keeps a pay record for the households she works in. Known households: {households}.
Today is {today}.
Intents:
- record_entry: she reports an event: advance taken (advance/एडवांस/उचल), leave/day off (छुट्टी/सुट्टी), extra work, a deduction by the employer, or salary received.
- setup_household: she describes a NEW household's terms: name, monthly pay, paid leave days per month, deduction per extra leave day.
- link_employer: she wants to connect a household's employer (जोड़ो/जोडा).
- query_balance: she asks for her account/total (हिसाब/हिशोब).
- answer: just yes/no/send.
- other: anything else.
Rules: amounts are rupees as plain numbers (पंद्रह सौ = 1500, डेढ़ हज़ार = 1500, पंधराशे = 1500). repay_per_month is the monthly
deduction for an advance if she said it (हर महीने पांच सौ कटेगा = 500). household must be one of the known names if it matches,
else null; for setup_household put the new name in household_label. days_ago: 0 today, 1 yesterday (कल/काल). Use null when not said.
Never invent numbers that were not spoken.
Utterance: "{text}"
"""


def llm_parse(text, households, today):
    if not config.GEMINI_API_KEY:
        return None
    names = ", ".join(h["label"] for h in households) or "none yet"
    body = {
        "contents": [{"role": "user", "parts": [{"text": PROMPT.format(households=names, today=today.isoformat(), text=text)}]}],
        "generationConfig": {"responseMimeType": "application/json", "responseSchema": SCHEMA, "temperature": 0},
    }
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{config.GEMINI_MODEL}:generateContent"
    try:
        with httpx.Client(timeout=12) as c:
            resp = c.post(url, json=body, headers={"x-goog-api-key": config.GEMINI_API_KEY})
            if resp.status_code == 400:  # schema not accepted by this model: retry with plain JSON mode
                body["generationConfig"].pop("responseSchema")
                resp = c.post(url, json=body, headers={"x-goog-api-key": config.GEMINI_API_KEY})
            resp.raise_for_status()
            data = resp.json()
        txt = data["candidates"][0]["content"]["parts"][0]["text"]
        return json.loads(txt)
    except Exception as e:  # never let the AI break the flow
        log.warning("Gemini failed: %s", e)
        return None


def merge_llm(rule, llm, text, households, today):
    """Fill gaps in the rule result from the LLM. Amounts are accepted only if the number guard agrees."""
    if not llm:
        return rule
    r = dict(rule)
    if llm.get("intent") and (rule["intent"] in ("other",) or not rule["confident"]):
        r["intent"] = llm["intent"]
    if r["household_id"] is None and llm.get("household"):
        for h in households:
            if h["label"].lower() == str(llm["household"]).lower() or any(
                    a in normalize(str(llm["household"])) for a in json.loads(h["aliases"] or "[]")):
                r["household_id"] = h["id"]
    if r["intent"] == "record_entry":
        if llm.get("entry_type") and llm["entry_type"] != "none":
            r["entry_type"] = r["entry_type"] if rule["confident"] else llm["entry_type"]
        for k in ("amount", "repay_per_month"):
            v = llm.get(k)
            if v is not None and r.get(k) is None:
                if agrees(v, text):
                    r[k] = int(v)
                else:
                    r["_guard_rejected"] = True
        if r.get("entry_type") == "leave" and llm.get("leave_days"):
            r["leave_days"] = llm["leave_days"]
        if llm.get("day_of_month"):
            try:
                d = today.replace(day=int(llm["day_of_month"]))
                if d > today:
                    d = (today.replace(day=1) - timedelta(days=1)).replace(day=int(llm["day_of_month"]))
                r["event_date"] = d.isoformat()
            except ValueError:
                pass
        elif llm.get("days_ago") is not None and r["event_date"] == today.isoformat():
            r["event_date"] = (today - timedelta(days=int(llm["days_ago"]))).isoformat()
    if r["intent"] == "setup_household":
        for k in ("monthly_pay", "paid_leave_days", "extra_leave_deduction"):
            v = llm.get(k)
            if v is not None and r.get(k) is None and (k == "paid_leave_days" or agrees(v, text)):
                r[k] = int(v)
        if not r.get("label") and llm.get("household_label"):
            r["label"] = llm["household_label"]
    r["confident"] = True
    return r


def understand_worker(text, households, lang_hint=None, today=None, state=None):
    today = today or date.today()
    rule = parse_worker(text, households, lang_hint, today)
    waiting = state and state.get("state") not in (None, "idle")
    if rule["confident"] or (waiting and rule["intent"] in ("answer", "amount_only")):
        return rule
    return merge_llm(rule, llm_parse(text, households, today), text, households, today)


# ---------------- employer ----------------
EMP_TYPE = {"salary_paid": ("salary", "paid", "tankhwah", "तनख्वाह", "pagar", "पगार"),
            "advance": ("advance", "adv", "एडवांस", "uchal"),
            "leave": ("leave", "absent", "chutti", "छुट्टी", "off"),
            "extra_work": ("extra", "overtime"),
            "deduction": ("deduct", "cut", "fine")}


def parse_employer(text):
    raw = (text or "").strip()
    t = normalize(raw)
    m = re.match(r"^link\s+([a-z0-9]{4,6})\b", t)
    if m:
        return {"action": "link", "code": m.group(1).upper()}
    if re.fullmatch(r"(1|yes|y|confirm|confirmed|ok|okay|haan|हाँ|हां|✅|👍)", t) or t.startswith("1 "):
        return {"action": "confirm"}
    m = re.match(r"^(2|no|n|different|wrong|nahi|नहीं)\b\s*(.*)$", t)
    if m:
        amts = find_amounts(m.group(2))
        return {"action": "different", "amount": int(amts[0]) if amts else None, "note": m.group(2).strip() or None}
    amts = find_amounts(t)
    for typ, kws in EMP_TYPE.items():
        if any(k in t for k in kws):
            return {"action": "entry", "entry_type": typ, "amount": int(amts[0]) if amts and typ != "leave" else None,
                    "leave_days": 1 if typ == "leave" else None}
    return {"action": "other"}
