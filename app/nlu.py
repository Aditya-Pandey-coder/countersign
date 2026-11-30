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
LINK = ("जोड़ो", "जोडो", "जोड़", "jodo", "जोडा", "joda", "connect")
Q_WORDS = {"क्या", "कितना", "कितनी", "कितने", "कब", "कैसे", "क्यों", "कौन", "कहाँ", "कहां", "kya", "kitna", "kitni", "kitne", "kab",
           "kaise", "kyun", "kyon", "kaun", "kahan", "काय", "किती", "केव्हा", "कसं", "कसे", "कशी", "कोण", "कुठे", "कधी", "what", "how",
           "when", "why", "which", "who", "where"}
MODAL = ("सकती", "सकते", "सकता", "चाहिए", "मिलेगी क्या", "शकते", "शकतो", "शकेन", "पाहिजे", "can i", "should")
HELP = ("क्या कर सकती", "क्या कर सकते", "kya kar sakti", "मदद", "help", "कैसे इस्तेमाल", "कैसे चलाऊं", "काय करू शकते",
        "काय करू शकता", "मदत", "क्या क्या कर")
CANCEL = ("रहने दो", "रहने दीजिए", "छोड़ो", "छोड़ दो", "छोड़ दीजिए", "कैंसल", "cancel", "रद्द करो", "राहू दे", "राहू द्या", "सोडा",
          "सोडून द्या", "शुरू से", "start over", "rehne do", "chhodo")
ADD_HOME = ("नया घर", "नए घर", "नई मैडम", "नया मालिक", "नई दीदी", "एक और घर", "दूसरा घर जोड़", "घर जोड़ना", "घर जोड़ो", "new house",
            "new home", "add home", "naya ghar", "नवीन घर", "नवं घर", "नवीन मालक", "आणखी एक घर", "घर जोडा", "घर जोडायचं")
FIX = ("गलत", "ग़लत", "galat", "चूक", "चुकीचं", "चुकीची", "चुकीचा", "सुधार", "wrong", "mistake", "बदलो", "बदल दो", "बदला")
RAISE = ("बढ़ा", "बढ़ाई", "बढ़ाकर", "बढ़ाए", "बढ़ गई", "बढ़ी", "वाढवला", "वाढवले", "वाढवली", "वाढ", "increase", "raise", "अब से",
         "अबसे", "यापुढे", "आता पासून", "अगले महीने से", "पुढच्या महिन्यापासून")
NAME_STOP = {"मैंने", "मुझे", "मेरे", "मेरी", "मेरा", "हमें", "हमने", "उन्हें", "उन्होंने", "उनको", "आज", "कल", "परसों", "इस", "हफ्ते",
             "हफ़्ते", "महीने", "उस", "वो", "वह", "उन", "मी", "मला", "आम्ही", "त्यांनी", "त्यांना", "i", "me", "maine", "mujhe", "humne",
             "unhone", "aaj", "kal", "फिर", "और", "भी", "तो", "अभी", "काल", "आज", "परवा", "मग", "आणि", "पैसे", "रुपये", "तनख्वाह",
             "पगार", "एडवांस", "छुट्टी", "सुट्टी", "दूसरी", "पहली", "तीसरी", "गलत", "है", "था", "थे"}
NAME_MARKERS = re.compile(r"(?:^|\s)(.{2,40}?)\s+(?:ने|से|के यहाँ|के यहां|के यहा|के घर|के घरवाले|की तरफ़ से|कडून|कडे|ne|se|ke yahan|ke ghar)(?:\s|$)")


def guess_label(text):
    """A home name she mentioned that may not be in her list yet: 'वर्मा आंटी ने…' -> 'वर्मा आंटी'."""
    t = normalize(text)
    cands = []
    m = NAME_MARKERS.search(t)
    if m:
        cands.append(m.group(1))
    for tok in t.split(" "):                     # Marathi glued suffixes: वर्मा काकूंनी / जोशी ताईंकडून
        for suf in ("ंनी", "नी", "ंकडून", "कडून", "ंकडे", "कडे"):
            if tok.endswith(suf) and len(tok) > len(suf) + 1:
                i = t.split(" ").index(tok)
                prev = t.split(" ")[max(0, i - 1):i]
                cands.append(" ".join(prev + [tok[: -len(suf)]]))
                break
    for c in cands:
        words = [w for w in c.split(" ") if w]
        words = words[-3:]
        core = [w for w in words if w not in NAME_STOP and w not in HONORIFICS and not find_amounts(w) and not detect_type(w)]
        if not core or any(w in NAME_STOP for w in words[-2:]) and len(core) == 0:
            continue
        label_words = [w for w in words if w not in NAME_STOP and not find_amounts(w)]
        if label_words and core:
            return " ".join(label_words)
    return None


RECORD_LINK = ("रिकॉर्ड", "रेकॉर्ड", "record", "लिंक", "link")
TYPE_KW = {
    "advance": ("एडवांस", "एडवान्स", "advance", "adv", "ऍडव्हान्स", "अॅडव्हान्स", "उचल", "uchal", "उधार", "udhaar", "udhar"),
    "leave": ("छुट्टी", "छुट्टियां", "chutti", "chhutti", "सुट्टी", "सुट्ट्या", "sutti", "रजा", "leave", "नहीं आई", "नाही आले",
              "नहीं गई", "नही गई", "नहीं गयी", "nahi gayi", "nahi gai", "nahin gayi", "नाही गेले", "नाही गेली", "गैरहजर", "absent"),
    "extra_work": ("एक्स्ट्रा", "एक्स्ट्रा", "extra", "ज़्यादा काम", "ज्यादा काम", "जास्त काम", "मेहमान", "पाहुणे", "पार्टी"),
    "deduction": ("काट लिए", "काट लिया", "काटे", "कटौती", "कापले", "कापून", "deduct", "cut kiya", "kaat"),
    "repaid": ("लौटाए", "लौटा दिए", "लौटा दी", "लौटाने", "लौटाया", "लौटाई", "लौटा", "वापस दिए", "वापस किए", "वापस किया", "वापस कर",
               "वापस दी", "परत दिले", "परत केले", "परत दिली", "परत केली", "wapas diye", "wapas kiye", "wapas kar", "lautaye", "lautane",
               "lauta diye", "return kiye", "returned"),
    "bonus": ("बोनस", "bonus", "इनाम", "ईनाम", "त्योहार के पैसे", "दिवाली के पैसे", "दिवाळी", "दिवाली", "गिफ्ट", "gift", "बख्शीश", "टिप", "tip"),
    "salary_paid": ("तनख्वाह मिली", "तनखा मिली", "सैलरी मिली", "salary mili", "पगार मिळाला", "पगार दिला", "तनख्वाह दी",
                    "salary di", "पेमेंट"),
}
REPAY_KW = ("अगले महीने से", "agle mahine se", "पुढच्या महिन्यापासून", "हर महीने", "हर महीना", "हर माह", "प्रति माह", "हर महिने", "हर महिना", "har mahine", "har mahina", "दर महिन्याला", "दर महिना", "dar mahinyala", "per month",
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


DEDUCT_PAST = re.compile(r"काट(\s+\S+)?\s+(लिए|लिया|लिये|ली)\b|काटे\b|कटौती|कापले(?!\s+जातील)|कापून\s+घेतले|"
                         r"kaat\s+(liye|liya|lie|li)\b|kate\b|cut\s+kiya|deduct")
REPAY_FUTURE = ("कटेगा", "कटेंगे", "कटेगी", "काटेंगे", "काटेंगी", "काट लेना", "काट लेंगी", "काट लेंगे", "कापले जातील", "कापतील",
                "कापून घ्या", "katega", "kategi", "kaat lena", "kaat lengi", "kaat lenge")
SALARY_WORDS = ("तनख्वाह", "तनखा", "तनख़्वाह", "सैलरी", "salary", "tankhwah", "पगार", "pagar", "वेतन")
GOT_GAVE = ("मिली", "मिला", "मिले", "दी", "दिया", "दिए", "दिये", "mili", "mila", "mile", "di", "diya", "diye", "मिळाला", "मिळाले", "दिला", "दिले", "दिली")


CORR_MARKERS = {"नहीं", "नही", "नाही", "no", "nahi", "nahin", "sorry", "सॉरी", "मतलब", "matlab", "बल्कि", "balki"}


def strip_self_corrections(text):
    from .numbers import _token_value
    toks = text.split()
    norm = [normalize(x) for x in toks]
    changed = True
    while changed:
        changed = False
        for k, w in enumerate(norm):
            if w not in CORR_MARKERS:
                continue
            j = k
            while j + 1 < len(norm) and norm[j + 1] in CORR_MARKERS:
                j += 1
            after = " ".join(norm[j + 1:j + 4])
            i = k
            while i - 1 >= 0 and norm[i - 1] and all(_token_value(x) for x in norm[i - 1].split(" ")):
                i -= 1
            if i < k and find_amounts(after):
                del toks[i:j + 1]; del norm[i:j + 1]
                changed = True
                break
    return " ".join(toks)


FUTURE = ("लूंगी", "लूँगी", "लूंगा", "लूँगा", "लेनी है", "लेना है", "लेनी हैं", "जाऊंगी", "जाऊँगी", "आऊंगी", "आऊँगी", "करूंगी",
          "करूँगी", "घेणार", "जाणार", "येणार नाही", "lungi", "jaungi", "aaungi", "will take")
WEEKDAYS = {0: ("सोमवार", "somvar", "monday"), 1: ("मंगलवार", "mangalvar", "tuesday"), 2: ("बुधवार", "budhvar", "wednesday"),
            3: ("गुरुवार", "बृहस्पतिवार", "guruvar", "thursday"), 4: ("शुक्रवार", "shukravar", "friday"),
            5: ("शनिवार", "shanivar", "saturday"), 6: ("रविवार", "इतवार", "ravivar", "itvar", "sunday")}
NOTHING = ("कुछ नहीं दिया", "कुछ नहीं मिला", "कुछ नही दिया", "कुछ नही मिला", "काही दिलं नाही", "काही दिले नाही", "काही मिळालं नाही",
           "kuch nahi diya", "kuch nahi mila", "nothing")


def detect_type(t):
    """Order matters: a past deduction from salary is a deduction, not salary paid."""
    if DEDUCT_PAST.search(t):
        return "deduction"
    if _has(t, TYPE_KW["repaid"]):
        return "repaid"
    toks = set(t.split(" "))
    if any(w in t for w in SALARY_WORDS) and toks & set(GOT_GAVE):
        return "salary_paid"
    for k in ("leave", "extra_work", "bonus", "advance", "salary_paid"):
        if _has(t, TYPE_KW[k]):
            return k
    return None


def repay_signal(t):
    return _has(t, REPAY_KW) or _has(t, REPAY_FUTURE)


def detect_language(text, hint=None):
    if hint:
        h = hint.lower()
        if h.startswith("mr"):
            return "mr"
        if h.startswith("hi"):
            return "hi"
    mr = sum(1 for m in MR_MARKERS if m in text)
    hi = sum(1 for m in HI_MARKERS if m in text)
    mr += sum(1 for w in ("पन्नास", "शंभर", "दोन", "पाच", "नऊ", "दहा", "नको", "ठरलं", "काकू", "ताई") if w in text.split())
    if mr == hi == 0:
        return None          # no clue (e.g. just a number): the caller keeps her usual language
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
    future = _has(t, FUTURE)
    for wd, names in WEEKDAYS.items():
        if _has(t, names):
            delta = (today.weekday() - wd) % 7
            if delta == 0 and not future and _has(t, ("थी", "था", "थे", "होती", "होता", "होती", "होते", "पिछले", "मागच्या", "last")):
                delta = 7
            if future:
                return today + timedelta(days=(wd - today.weekday()) % 7 or 7), None
            return today - timedelta(days=delta), None
    if future and _has(t, ("कल", "kal", "उद्या", "udya", "tomorrow")):
        return today + timedelta(days=1), None
    if _has(t, ("उद्या", "udya", "tomorrow")):
        return today + timedelta(days=1), None
    if _has(t, ("पिछले महीने", "पिछले मंथ", "मागच्या महिन्यात", "मागच्या महिन्याला", "last month", "pichle mahine")):
        prev = today.replace(day=1) - timedelta(days=1)
        return prev.replace(day=min(today.day, prev.day)), None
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
    if _has(t, REPAY_FUTURE):
        a = find_amounts(t)
        if len(a) >= 2 and a[1] < a[0]:
            return int(a[1]), None
    return None, None


def parse_worker(text, households, lang_hint=None, today=None):
    today = today or date.today()
    text = strip_self_corrections(text)
    t = normalize(text)
    toks = _tokens(t)
    lang = detect_language(text, lang_hint)
    r = {"intent": "other", "household_id": None, "entry_type": None, "amount": None, "event_date": today.isoformat(),
         "leave_days": None, "repay_per_month": None, "monthly_pay": None, "paid_leave_days": None,
         "extra_leave_deduction": None, "work": None, "label": None, "yes": bool(toks & YES), "no": bool(toks & NO),
         "send": _has(t, SEND), "lang": lang, "confident": False}
    r["household_id"] = match_household(t, households)
    r["fix"] = _has(t, FIX)
    r["new_label"] = None
    if r["household_id"] is None:
        r["new_label"] = guess_label(text)
    if r["household_id"] is None and len(households) == 1 and not r["new_label"]:
        r["household_id"] = households[0]["id"]
        r["_hh_default"] = True

    d, date_span = _event_date(t, today)
    r["event_date"] = d.isoformat()
    t_amt = t.replace(normalize(date_span), " ") if date_span else t
    amounts = [a for a in find_amounts(t_amt)]

    etype = detect_type(t)
    is_month_setup = _has(t, MONTH_KW) and not etype and amounts and not repay_signal(t)
    if not etype and amounts and r["household_id"] and not r.get("_hh_default") and _has(t, RAISE) and max(amounts) >= 500 and not _has(t, REPAY_FUTURE):
        is_month_setup = True                                   # "शर्मा मैडम अगले महीने से 3500 देंगी" = new terms
    if not is_month_setup and _has(t, MONTH_KW) and _has(t, ("छुट्टी", "सुट्टी", "सुट्ट्या", "chutti")) and len(amounts) >= 2 and etype == "leave":
        is_month_setup = True; etype = None

    question = ("?" in text or bool(toks & Q_WORDS) or _has(t, MODAL))
    short_answer = (r["yes"] or r["no"]) and len(toks) <= 4
    if _has(t, NOTHING) and not amounts:
        r["intent"] = "nothing"; r["confident"] = True
    elif _has(t, CANCEL) and not etype and len(toks) <= 6:
        r["intent"] = "cancel"; r["confident"] = True
    elif _has(t, ADD_HOME) and not etype:
        r["intent"] = "add_home"; r["confident"] = True
        r["label"] = guess_label(text)
    elif _has(t, HELP):
        r["intent"] = "help"; r["confident"] = True
    elif _has(t, QUERY) and not _has(t, ("बाकी", "बाक़ी", "baaki", "शिल्लक")):
        r["intent"] = "query_balance"; r["confident"] = True
    elif _has(t, RECORD_LINK) and not amounts and not _has(t, LINK):
        r["intent"] = "record_link"; r["confident"] = True
    elif question and not (r["yes"] or r["no"]) and not is_month_setup:
        r["intent"] = "question"; r["confident"] = True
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
    elif etype or (amounts and (r["household_id"] or r["new_label"]) and not short_answer):
        r["intent"] = "record_entry"
        r["entry_type"] = etype or "advance"
        repay, _ = _repay(t_amt, t_amt)
        r["repay_per_month"] = repay
        main = [a for a in amounts if a != repay] or amounts
        if etype == "leave":
            m = re.search(r"(\S+)\s+(दिन|din|दिवस|divas|days?)", t_amt)
            r["leave_days"] = (find_amounts(m.group(1)) or [1])[0] if m else 1
            if _has(t, ("आधा दिन", "आधे दिन", "half day", "हाफ डे", "हाफ़ डे", "अर्धा दिवस", "अर्धी", "aadha din")):
                r["leave_days"] = 0.5
            r["amount"] = None
        else:
            r["amount"] = int(main[0]) if main else None
        r["confident"] = r["household_id"] is not None and (etype == "leave" or r["amount"] is not None) and bool(etype)
    elif amounts and not short_answer and (toks & (set(GOT_GAVE) | {"लिए", "लिया", "ली", "liye", "liya", "घेतले", "घेतली"})):
        r["intent"] = "record_entry"; r["entry_type"] = "advance"; r["amount"] = int(amounts[0])
    elif r["new_label"] and amounts and not short_answer:
        r["intent"] = "record_entry"; r["entry_type"] = "advance"; r["amount"] = int(amounts[0])
    elif r["yes"] or r["no"] or r["send"]:
        r["intent"] = "answer"; r["confident"] = True
        if amounts:
            r["amount"] = int(amounts[-1])
    elif amounts:
        r["intent"] = "amount_only"; r["amount"] = int(amounts[-1]); r["confident"] = True
    return r


# ---------------- several events in one voice note ----------------
SPLIT_RE = re.compile(r"\s+(?:और|aur|or|tatha|आणि|ani|aani|फिर|phir|then|and|साथ ही|plus)\s+|(?<!\d),(?!\d)\s*|[।;]\s*|\.\s+")


def _entry_from(r, text):
    return {"household_id": r["household_id"], "new_label": r.get("new_label"), "type": r["entry_type"] or "advance", "amount": r["amount"],
            "leave_days": r["leave_days"], "event_date": r["event_date"], "repay_per_month": r["repay_per_month"],
            "clause": text}


def parse_entries(text, households, lang_hint=None, today=None):
    """Split a rambling voice note into separate pay events. 'Repayment' fragments attach to the event before them."""
    today = today or date.today()
    text = strip_self_corrections(text)
    raw = [c.strip() for c in SPLIT_RE.split(text) if c and c.strip()]
    clauses, meta = [], []
    for c in raw:
        t = normalize(c)
        typ = detect_type(t)
        has_amt = bool(find_amounts(t))
        p = meta[-1] if meta else None
        merge = False
        if clauses:
            if (repay_signal(t) and not typ) or (not typ and not has_amt):
                merge = True                                   # repayment fragment or filler
            elif p["typ"] and p["typ"] != "leave" and not p["amt"] and ((has_amt and not typ) or typ == p["typ"]):
                merge = True                                   # "extra kaam kiya, do sau dengi"
        if merge:
            clauses[-1] += ", " + c
            meta[-1] = {"typ": p["typ"] or typ, "amt": p["amt"] or has_amt}
        else:
            clauses.append(c)
            meta.append({"typ": typ, "amt": has_amt})
    out, prev_hh, prev_label = [], None, None
    for c in clauses:
        r = parse_worker(c, households, lang_hint, today)
        if r["intent"] != "record_entry":
            continue
        if (r["household_id"] is None or r.get("_hh_default")) and not r.get("new_label") and prev_hh and not match_household(normalize(c), households):
            r["household_id"] = prev_hh
        if r.get("new_label") and not r["household_id"] and prev_label and r["new_label"] == prev_label:
            pass
        if not r["household_id"] and not r.get("new_label") and prev_label:
            r["new_label"] = prev_label
        prev_hh = r["household_id"] or prev_hh
        prev_label = r.get("new_label") if not r["household_id"] else None
        out.append(_entry_from(r, c))
    return out


# ---------------- Gemini ----------------
ENTRY_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "household": {"type": "STRING", "nullable": True},
        "entry_type": {"type": "STRING", "enum": ["advance", "leave", "extra_work", "deduction", "salary_paid", "repaid", "bonus"]},
        "amount": {"type": "NUMBER", "nullable": True},
        "days_ago": {"type": "INTEGER", "nullable": True},
        "day_of_month": {"type": "INTEGER", "nullable": True},
        "leave_days": {"type": "NUMBER", "nullable": True},
        "repay_per_month": {"type": "NUMBER", "nullable": True},
    },
    "required": ["entry_type"],
}
SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "intent": {"type": "STRING", "enum": ["record_entry", "setup_household", "link_employer", "query_balance", "question", "help", "answer", "other"]},
        "entries": {"type": "ARRAY", "items": ENTRY_SCHEMA},
        "household": {"type": "STRING", "nullable": True},
        "monthly_pay": {"type": "NUMBER", "nullable": True},
        "paid_leave_days": {"type": "NUMBER", "nullable": True},
        "extra_leave_deduction": {"type": "NUMBER", "nullable": True},
        "household_label": {"type": "STRING", "nullable": True},
    },
    "required": ["intent"],
}

PROMPT = """You extract structured data from what an Indian domestic worker said (Hindi, Marathi, English or a mix).
She keeps a pay record for the households she works in. Known households: {households}.
Today is {today}.
Intents:
- record_entry: she reports one OR SEVERAL events. Put each event in "entries": advance taken (advance/एडवांस/उचल/उधार, or money
  "given" that is not salary), leave/day off (छुट्टी/सुट्टी/नहीं गई), extra work (एक्स्ट्रा/मेहमान), a deduction already made by the
  employer (काट लिए/कापले), salary received (तनख्वाह मिली/पगार मिळाला), money she returned to the employer (लौटाए/वापस दिए/परत दिले
  = repaid), or a bonus/gift (बोनस/दिवाली के पैसे = bonus). Half a day of leave = leave_days 0.5. "हर महीने 500 कटेगा" or "अगले महीने से 500 काट लेना"
  is the repay_per_month of the advance before it, not a separate entry. If no household is named for an event, use the one
  named for the previous event.
- setup_household: she describes a NEW household's terms: name, monthly pay, paid leave days per month, deduction per extra leave day.
- link_employer: she wants to connect a household's employer (जोड़ो/जोडा).
- query_balance: she asks for her account/total (हिसाब/हिशोब).
- question: any other question (how much advance is left, how many leaves, her rights, wages, schemes, anything).
- help: she asks what you can do.
- answer: just yes/no/send.
- other: anything else.
Rules: amounts are rupees as plain numbers (पंद्रह सौ = 1500, डेढ़ हज़ार = 1500, पंधराशे = 1500, 1.5k = 1500).
household must be one of the known names if it matches (ignore aunty/madam/didi/ताई), else null; for setup_household put
the new name in household_label. days_ago: 0 today, 1 yesterday (कल/काल), 2 for परसों/परवा. Use null when not said.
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
        with httpx.Client(timeout=8) as c:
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


def _map_household(name, households):
    if not name:
        return None
    n = normalize(str(name))
    for h in households:
        if normalize(h["label"]) == n or any(a and a in n for a in json.loads(h["aliases"] or "[]")):
            return h["id"]
    return None


def _llm_date(e, today):
    try:
        if e.get("day_of_month"):
            d = today.replace(day=int(e["day_of_month"]))
            if d > today:
                d = (today.replace(day=1) - timedelta(days=1)).replace(day=int(e["day_of_month"]))
            return d.isoformat()
        if e.get("days_ago") is not None:
            return (today - timedelta(days=int(e["days_ago"]))).isoformat()
    except ValueError:
        pass
    return None


def merge_llm(rule, llm, text, households, today):
    """The AI proposes the structure; every amount must pass the deterministic number guard."""
    if not llm:
        return rule
    r = dict(rule)
    intent = llm.get("intent")
    if intent and (rule["intent"] in ("other", "record_entry", "setup_household") or not rule["confident"]):
        r["intent"] = intent
    if r["intent"] == "record_entry" and llm.get("entries"):
        rule_entries = rule.get("entries") or []
        entries, prev_hh = [], None
        for i, e in enumerate(llm["entries"]):
            hid = _map_household(e.get("household"), households)
            new_label = e.get("household") if (e.get("household") and not hid) else None
            if hid is None and not new_label:
                hid = prev_hh
            if hid is None and len(households) == 1:
                hid = households[0]["id"]
            prev_hh = hid or prev_hh
            typ = e.get("entry_type") or "advance"
            amt, rep = e.get("amount"), e.get("repay_per_month")
            amt = int(amt) if amt is not None and agrees(amt, text) else (None if amt is not None else None)
            rep = int(rep) if rep is not None and agrees(rep, text) else None
            if e.get("amount") is not None and amt is None:
                r["_guard_rejected"] = True
            entries.append({"household_id": hid, "new_label": new_label, "type": typ, "amount": None if typ == "leave" else amt,
                            "leave_days": (e.get("leave_days") or 1) if typ == "leave" else None,
                            "event_date": _llm_date(e, today) or (rule_entries[i]["event_date"] if i < len(rule_entries) else today.isoformat()),
                            "repay_per_month": rep if typ == "advance" else None, "clause": None})
        r["entries"] = entries
    if r["intent"] == "setup_household":
        for k in ("monthly_pay", "paid_leave_days", "extra_leave_deduction"):
            v = llm.get(k)
            if v is not None and r.get(k) is None and (k == "paid_leave_days" or agrees(v, text)):
                r[k] = int(v)
        if not r.get("label") and llm.get("household_label"):
            r["label"] = llm["household_label"]
        if r.get("household_id") is None and llm.get("household"):
            r["household_id"] = _map_household(llm["household"], households)
    r["confident"] = True
    r["_source"] = "ai+guard"
    return r


def understand_worker(text, households, lang_hint=None, today=None, state=None):
    today = today or date.today()
    rule = parse_worker(text, households, lang_hint, today)
    waiting = state and state.get("state") not in (None, "idle")
    # fast paths: short answers while waiting, and clear queries / link requests
    if waiting and rule["intent"] in ("answer", "amount_only"):
        return rule
    if rule["intent"] in ("query_balance", "link_employer", "question", "help", "record_link", "nothing", "cancel", "add_home") and rule["confident"]:
        return rule
    if rule["intent"] == "record_entry":
        rule["entries"] = parse_entries(text, households, lang_hint, today) or [_entry_from(rule, text)]
    if not config.GEMINI_API_KEY or (rule["intent"] == "answer"):
        rule["_source"] = "rules"
        return rule
    merged = merge_llm(rule, llm_parse(text, households, today), text, households, today)
    if merged["intent"] == "record_entry" and not merged.get("entries"):
        merged["entries"] = parse_entries(text, households, lang_hint, today) or [_entry_from(rule, text)]
    return merged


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
    words = t.split(" ")
    no_words = {"नहीं", "नही", "nahi", "nahin", "no", "galat", "गलत", "wrong", "different", "नाही", "चूक"}
    yes_words = {"हाँ", "हां", "हा", "haan", "ha", "ji", "जी", "ठीक", "theek", "thik", "sahi", "सही", "correct", "done", "ok", "okay",
                 "yes", "yep", "y", "confirmed", "confirm", "bilkul", "बिल्कुल", "हो", "होय", "बरोबर", "👍", "✅"}
    if words and words[0] in no_words and not t.startswith("2"):
        amts = find_amounts(" ".join(words[1:]))
        return {"action": "different", "amount": int(amts[0]) if amts else None, "note": " ".join(words[1:]) or None}
    if words and words[0] in yes_words and not (set(words) & no_words):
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
