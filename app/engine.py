"""The countersign loop. Channel-agnostic: returns Out messages; delivery.py sends them."""
import json
from dataclasses import dataclass
from datetime import date, datetime
from urllib.parse import quote
from zoneinfo import ZoneInfo

from . import answer as answer_mod
from . import calc, config, db, nlu
from .i18n import employer_summary, entry_summary, money, t, MONTHS, ORDINALS, TYPE_WORD
from .numbers import find_amounts


@dataclass
class Out:
    person_id: int
    text: str
    text_en: str = None
    speak: bool = False


def today():
    return datetime.now(ZoneInfo(config.TIMEZONE)).date()


def _lang(p):
    return p["language"] if p["language"] in ("hi", "mr") else "hi"


def _hh_label(h):
    return h["label"]


def _say(pid, key, lang, **kw):
    native, en = t(key, lang, **kw)
    return Out(pid, native, en, True)


def _say_s(pid, key, lang, e, hh, td, **kw):
    """Like _say, but the entry summary is written in each language (native for speech, English for the gloss)."""
    native, _ = t(key, lang, hh=hh, summary=entry_summary(e, hh, lang, td), **kw)
    _, en = t(key, lang, hh=hh, summary=entry_summary(e, hh, "en", td), **kw)
    return Out(pid, native, en, True)


def _join(outs_texts, lang):
    """Combine several (native, en) pieces into one spoken message."""
    return " ".join(n for n, _ in outs_texts), " ".join(e for _, e in outs_texts)


# =====================================================================
# Worker
# =====================================================================
def handle_worker(person, text, lang_hint=None, audio_sha=None):
    td = today()
    addr = person["address"]
    st = db.get_state(addr)
    st.setdefault("queue", [])
    if st.get("draft") and not st.get("drafts"):          # sessions from older versions
        st["drafts"] = [st.pop("draft")]
    households = db.households_for_worker(person["id"])
    r = nlu.understand_worker(text, households, lang_hint, td, st)
    lang = r["lang"] or (person["language"] if person["language"] in ("hi", "mr") else "hi")
    r["lang"] = lang
    if lang != person["language"]:
        db.set_language(person["id"], lang)
    pid = person["id"]
    outs = []
    state = st.get("state", "idle")

    def finish(new_state="idle", **extra):
        st["state"] = new_state
        if new_state == "idle":
            for k in ("drafts", "entry_id", "entry_ids", "terms_draft", "slot", "send_now", "home", "after_home"):
                if k not in extra:
                    st.pop(k, None)
        st.update(extra)
        if st["state"] == "idle" and st["queue"]:
            eid = st["queue"].pop(0)
            e = db.entry(eid)
            if e and e["status"] == "SENT":
                h = db.household(e["household_id"])
                outs.append(_say_s(pid, "employer_says", lang, dict(e), _hh_label(h), td))
                st["state"] = "countersign"; st["entry_id"] = eid
        db.save_state(addr, st)
        return outs

    drafts = st.get("drafts") or []

    # ---------- works in any state ----------
    if r["intent"] == "cancel":
        outs.append(_say(pid, "cancelled", lang))
        return finish()
    if r["intent"] == "add_home" and state != "add_home":
        home = {"label": r.get("label")}
        return _home_step(pid, home, lang, outs, finish, None)
    if state == "add_home" and st.get("home") is not None:
        return _home_answer(pid, text, st, lang, outs, finish)

    # ---------- waiting for an answer ----------
    if state == "confirm_draft" and drafts:
        idx = _which_item(text, len(drafts))
        if idx is not None and len(drafts) > 1:
            if _is_remove(text):
                drafts.pop(idx)
                if not drafts:
                    outs.append(_say(pid, "removed", lang)); return finish()
                outs.append(_say(pid, "removed", lang))
                return _continue_drafts(pid, drafts, lang, td, outs, finish, households)
            amt = _correction_amount(text, drafts[idx], skip_index=True)
            new_type = nlu.detect_type(nlu.normalize(text))
            if new_type and new_type != drafts[idx]["type"]:
                drafts[idx]["type"] = new_type
                if new_type == "leave":
                    drafts[idx]["amount"] = None; drafts[idx]["leave_days"] = drafts[idx].get("leave_days") or 1
            if amt and drafts[idx]["type"] != "leave":
                drafts[idx]["amount"] = amt
            if amt or new_type:
                return _continue_drafts(pid, drafts, lang, td, outs, finish, households)
            outs.append(_say(pid, "ask_amount_for", lang, what=TYPE_WORD[drafts[idx]["type"]][lang]))
            return finish("collect", drafts=drafts, slot={"i": idx, "need": "amount"})
        if r["yes"] and not r["no"]:
            return _commit_drafts(person, drafts, r["send"], lang, outs, finish)
        if r["no"] or r["intent"] == "amount_only":
            amt = _correction_amount(text, drafts[0])
            if amt and len(drafts) == 1 and drafts[0]["type"] != "leave":
                drafts[0]["amount"] = amt
                return _continue_drafts(pid, drafts, lang, td, outs, finish, households)
            if r["intent"] != "record_entry":
                outs.append(_say(pid, "repeat", lang))
                return finish()
        elif r["intent"] != "record_entry":
            outs.append(_readback(pid, drafts, lang, td))
            return finish("confirm_draft", drafts=drafts)
        # a fresh report replaces the drafts: fall through

    elif state == "collect" and drafts:
        slot = st.get("slot") or {}
        i, need = slot.get("i", 0), slot.get("need")
        if need == "amount":
            amts = find_amounts(text)
            if amts:
                drafts[i]["amount"] = int(amts[-1])
                return _continue_drafts(pid, drafts, lang, td, outs, finish, households)
        elif need == "house":
            hid = nlu.match_household(nlu.normalize(text), households)
            if hid:
                for d in drafts:
                    if not d.get("household_id"):
                        d["household_id"] = hid
                return _continue_drafts(pid, drafts, lang, td, outs, finish, households)
            label = r.get("new_label") or _clean_label(text)
            if label and not r["no"] and r["intent"] not in ("question", "query_balance"):
                for d in drafts:
                    if not d.get("household_id"):
                        d["new_label"] = label
                outs.append(_say(pid, "ah_unknown", lang, name=label))
                return _home_step(pid, {"label": label}, lang, outs, finish, drafts)
        if r["no"]:
            outs.append(_say(pid, "repeat", lang)); return finish()
        if r["intent"] != "record_entry":
            return _continue_drafts(pid, drafts, lang, td, outs, finish, households)

    elif state == "confirm_send" and (st.get("entry_ids") or st.get("entry_id")):
        ids = st.get("entry_ids") or [st["entry_id"]]
        if (r["yes"] or r["send"]) and not r["no"]:
            outs += _send_entries(person, [db.entry(i) for i in ids], lang)
            return finish()
        if r["no"]:
            outs.append(_say(pid, "saved_note", lang)); return finish()
        # she moved on: entries stay as her notes

    elif state == "confirm_terms" and st.get("terms_draft"):
        d = st["terms_draft"]
        if r["yes"] and not r["no"]:
            return _commit_terms(person, d, lang, outs, finish, st.get("after_home"))
        if r["no"]:
            outs.append(_say(pid, "repeat", lang)); return finish()
        if r["intent"] not in ("setup_household", "record_entry", "query_balance"):
            native, en = _terms_q(d, lang)
            outs.append(Out(pid, native, en, True)); return finish("confirm_terms", terms_draft=d)

    elif state == "countersign" and st.get("entry_id"):
        e = db.entry(st["entry_id"])
        h = db.household(e["household_id"])
        if r["yes"] and not r["no"]:
            db.set_entry_status(e["id"], "CONFIRMED", "worker")
            outs.append(_say(pid, "cs_done", lang))
            if h["employer_id"]:
                outs.append(Out(h["employer_id"], f"✅ {person['name']} confirmed: {employer_summary(dict(e), person['name'], td)}."))
            return finish()
        if r["no"]:
            amts = find_amounts(text)
            ca = int(amts[-1]) if amts else None
            db.set_entry_status(e["id"], "DIFFERENT", "worker", counter_amount=ca)
            outs.append(_say(pid, "cs_diff", lang, hh=_hh_label(h)))
            if h["employer_id"]:
                msg = f"⚠️ {person['name']} says this is different: {employer_summary(dict(e), person['name'], td)}."
                if ca:
                    msg += f" She says ₹{money(ca)}."
                outs.append(Out(h["employer_id"], msg + " Marked Different. Both versions are kept."))
            return finish()
        outs.append(_say_s(pid, "employer_says", lang, dict(e), _hh_label(h), td))
        return finish("countersign", entry_id=e["id"])

    # ---------- correcting something already saved ----------
    batch = [db.entry(i) for i in (st.get("last_batch") or [])]
    batch = [e for e in batch if e and e["status"] not in ("SUPERSEDED",)]
    if batch and (r["fix"] or (_which_item(text, len(batch)) is not None and len(batch) > 1)) and \
            r["intent"] not in ("question", "query_balance", "help", "setup_household", "link_employer"):
        idx = _which_item(text, len(batch))
        if idx is None and len(batch) == 1:
            idx = 0
        if idx is None:
            outs.append(_say(pid, "which_fix", lang))
            st["last_batch"] = [e["id"] for e in batch]
            return finish("confirm_draft", drafts=[_draft_from_entry(e, text, lang) for e in batch])
        old = batch[idx]
        h = db.household(old["household_id"])
        if _is_remove(text):
            db.set_entry_status(old["id"], "SUPERSEDED", "worker")
            outs.append(_say_s(pid, "withdrawn", lang, dict(old), _hh_label(h), td))
            if h["employer_id"] and old["status"] in ("SENT", "CONFIRMED"):
                outs.append(Out(h["employer_id"], f"ℹ️ {person['name']} withdrew: {employer_summary(dict(old), person['name'], td)}. You don't need to do anything."))
            return finish()
        d = _draft_from_entry(old, text, lang)
        amt = _correction_amount(text, d, skip_index=True)
        new_type = nlu.detect_type(nlu.normalize(text))
        if new_type and new_type != d["type"]:
            d["type"] = new_type
            if new_type == "leave":
                d["amount"] = None
        if amt and d["type"] != "leave":
            d["amount"] = amt
        if not amt and not new_type:
            outs.append(_say(pid, "ask_amount_for", lang, what=TYPE_WORD[d["type"]][lang]))
            return finish("collect", drafts=[d], slot={"i": 0, "need": "amount"})
        return _continue_drafts(pid, [d], lang, td, outs, finish, households)

    # ---------- fresh request ----------
    intent = r["intent"]
    if intent == "help":
        outs.append(_say(pid, "help", lang))
        return finish()

    if intent == "nothing":
        outs.append(_say(pid, "nothing_noted", lang))
        return finish()

    if intent == "record_link":
        outs.append(_say(pid, "link_sent", lang))
        outs.append(Out(pid, record_link_text(person)))
        return finish()

    if intent == "question":
        native, gloss, sources = answer_mod.answer(person, text, lang, td)
        if native:
            outs.append(Out(pid, native, gloss, True))
            if sources:
                outs.append(Out(pid, "स्रोत / Sources: " + " · ".join(s["title"] for s in sources)))
            return finish()
        hs = households
        if not hs:
            outs.append(_say(pid, "no_house", lang)); return finish()
        for h in hs[:3]:
            outs.append(_balance(pid, h, lang, td))
        return finish()

    if intent == "query_balance":
        hs = [db.household(r["household_id"])] if r["household_id"] else households
        if not hs:
            outs.append(_say(pid, "no_house", lang)); return finish()
        for h in hs[:3]:
            outs.append(_balance(pid, h, lang, td))
        return finish()

    if intent == "link_employer":
        if not households:
            outs.append(_say(pid, "no_house", lang)); return finish()
        h = db.household(r["household_id"]) if r["household_id"] else None
        if not h:
            outs.append(_say(pid, "which_house", lang, list=", ".join(x["label"] for x in households))); return finish()
        outs.append(_say(pid, "invite", lang, hh=_hh_label(h)))
        outs.append(Out(pid, invite_text(person, h), None, False))
        return finish()

    if intent == "setup_household":
        cur = db.current_terms(r["household_id"]) if r["household_id"] else None
        d = {"household_id": r["household_id"], "label": r.get("label"), "pay": r["monthly_pay"],
             "leave": r["paid_leave_days"] if r["paid_leave_days"] is not None else (cur["paid_leave_days"] if cur else 0),
             "ded": r["extra_leave_deduction"] if r["extra_leave_deduction"] is not None else (cur["extra_leave_deduction"] if cur else None),
             "work": r.get("work") or (cur["work"] if cur else None)}
        if not d["pay"] or (not d["household_id"] and not d["label"]):
            outs.append(_say(pid, "welcome", lang)); return finish()
        native, en = _terms_q(d, lang)
        outs.append(Out(pid, native, en, True))
        return finish("confirm_terms", terms_draft=d)

    if intent == "record_entry":
        if not households:
            outs.append(_say(pid, "no_house", lang)); return finish()
        entries = r.get("entries") or []
        drafts = []
        for e in entries[:6]:
            drafts.append({"household_id": e.get("household_id"), "new_label": e.get("new_label"), "type": e.get("type") or "advance",
                           "amount": e.get("amount"), "leave_days": e.get("leave_days"),
                           "event_date": e.get("event_date") or td.isoformat(), "repay_per_month": e.get("repay_per_month"),
                           "transcript": text, "language": lang, "audio_sha256": audio_sha})
        if not drafts:
            outs.append(_say(pid, "not_understood", lang)); return finish()
        st["send_now"] = bool(r["send"])
        return _continue_drafts(pid, drafts, lang, td, outs, finish, households)

    if not households:
        outs.append(_say(pid, "welcome", lang))
        if not st.get("link_sent"):
            outs.append(Out(pid, record_link_text(person)))
            st["link_sent"] = True
    else:
        outs.append(_say(pid, "not_understood", lang))
    return finish()


def record_link_text(person):
    return (f"📒 आपका रिकॉर्ड / Your shared record:\n{config.PUBLIC_BASE_URL}/record/{person['record_key']}\n"
            f"(Open it on a laptop to see the record live. In this demo the employer can confirm from that page.)")


INDEX_WORDS = [("पहली", "पहला", "पहले", "पहिली", "पहिला", "first", "pehli", "pehla", "एक नंबर"),
               ("दूसरी", "दूसरा", "दूसरे", "दुसरी", "दुसरा", "second", "doosri", "dusri", "dusra", "दो नंबर"),
               ("तीसरी", "तीसरा", "तिसरी", "तिसरा", "third", "teesri", "tisri", "तीन नंबर"),
               ("चौथी", "चौथा", "fourth", "चार नंबर"),
               ("पाँचवीं", "पांचवीं", "पाचवी", "fifth")]
REMOVE_WORDS = ("हटाओ", "हटा दो", "हटा दीजिए", "निकालो", "निकाल दो", "मत लिखो", "remove", "delete", "काढा", "काढून टाका", "रद्द")


def _which_item(text, n):
    t = nlu.normalize(text)
    for i, words in enumerate(INDEX_WORDS[:n]):
        if any(w in t for w in words):
            return i
    return None


def _is_remove(text):
    t = nlu.normalize(text)
    return any(w in t for w in REMOVE_WORDS)


def _correction_amount(text, d, skip_index=False):
    t = text
    if skip_index:
        t = nlu.normalize(text)
        for words in INDEX_WORDS:
            for w in words:
                t = t.replace(w, " ")
        t = t.replace("नंबर", " ")
    amts = [a for a in find_amounts(t) if a != d.get("repay_per_month")]
    return int(amts[-1]) if amts else None


def _continue_drafts(pid, drafts, lang, td, outs, finish, households):
    """Ask for whatever is missing (home, amount), one question at a time; then read everything back."""
    for i, d in enumerate(drafts):
        what = TYPE_WORD[d["type"]][lang]
        if not d.get("household_id") and d.get("new_label"):
            hid = nlu.match_household(nlu.normalize(d["new_label"]), households)
            if hid:
                d["household_id"] = hid
            else:
                outs.append(_say(pid, "ah_unknown", lang, name=d["new_label"]))
                return _home_step(pid, {"label": d["new_label"]}, lang, outs, finish, drafts)
        if not d.get("household_id"):
            key = "which_house_for" if len(drafts) > 1 else "which_house"
            outs.append(_say(pid, key, lang, what=what, list=", ".join(h["label"] for h in households)))
            return finish("collect", drafts=drafts, slot={"i": i, "need": "house"})
        if d["type"] != "leave" and not d.get("amount"):
            if len(drafts) > 1:
                outs.append(_say(pid, "ask_amount_for", lang, what=what))
            else:
                outs.append(_say(pid, "ask_amount", lang))
            return finish("collect", drafts=drafts, slot={"i": i, "need": "amount"})
    outs.append(_readback(pid, drafts, lang, td))
    return finish("confirm_draft", drafts=drafts)


def _readback(pid, drafts, lang, td):
    if isinstance(drafts, dict):
        drafts = [drafts]
    parts = []
    if any(d.get("supersedes_id") for d in drafts):
        parts.append(t("fix_head", lang))
    if len(drafts) > 1:
        parts.append(t("multi_head", lang, n=len(drafts)))
    big = False
    for i, d in enumerate(drafts):
        h = db.household(d["household_id"])
        n_s, e_s = entry_summary(d, _hh_label(h), lang, td), entry_summary(d, _hh_label(h), "en", td)
        if len(drafts) > 1:
            n_s, e_s = f"{ORDINALS[lang][i]}: {n_s}", f"{ORDINALS['en'][i]}: {e_s}"
        parts.append((n_s, e_s))
        terms = db.current_terms(h["id"])
        if d.get("amount") and terms and terms["monthly_pay"] and d["amount"] > terms["monthly_pay"] and d["type"] != "salary_paid":
            big = True
    if big:
        parts.append(t("big_amount", lang))
    parts.append(t("multi_q" if len(drafts) > 1 else "confirm_q", lang))
    native, en = _join(parts, lang)
    return Out(pid, native, en, True)


def _commit_drafts(person, drafts, send_now, lang, outs, finish):
    pid = person["id"]
    st_send = db.get_state(person["address"]).get("send_now")
    ids, unlinked = [], []
    for d in drafts:
        if d.get("supersedes_id"):
            db.set_entry_status(d["supersedes_id"], "SUPERSEDED", "worker")
        eid = db.add_entry(household_id=d["household_id"], created_by="worker", type=d["type"], amount=d.get("amount"),
                           leave_days=d.get("leave_days"), event_date=d["event_date"], repay_per_month=d.get("repay_per_month"),
                           transcript=d.get("transcript"), audio_sha256=d.get("audio_sha256"), language=lang, status="NOTED",
                           supersedes_id=d.get("supersedes_id"))
        h = db.household(d["household_id"])
        (ids if h["employer_id"] else unlinked).append(eid)
    for eid in unlinked:
        h = db.household(db.entry(eid)["household_id"])
        key = "saved_some_notes" if ids else "not_linked"
        outs.append(_say(pid, key, lang, hh=_hh_label(h)))
    batch = ids + unlinked
    if not ids:
        return finish("idle", last_batch=batch)
    if send_now or st_send:
        outs += _send_entries(person, [db.entry(i) for i in ids], lang)
        return finish("idle", last_batch=batch)
    if len(ids) == 1:
        h = db.household(db.entry(ids[0])["household_id"])
        outs.append(_say(pid, "ask_send", lang, hh=_hh_label(h)))
    else:
        outs.append(_say(pid, "ask_send_multi", lang))
    return finish("confirm_send", entry_ids=ids, last_batch=batch)


def _send_entries(person, entries, lang):
    outs, employers, labels = [], [], []
    for e in entries:
        if not e or e["status"] != "NOTED":
            continue
        h = db.household(e["household_id"])
        db.set_entry_status(e["id"], "SENT", "worker")
        if h["employer_id"] not in employers:
            employers.append(h["employer_id"]); labels.append(_hh_label(h))
    if not employers:
        return [_say(person["id"], "saved_note", lang)]
    outs.append(_say(person["id"], "sent", lang, hh=", ".join(labels)))
    for emp in employers:
        outs += _maybe_prompt_employer(emp)
    return outs


def _terms_q(d, lang):
    label = d.get("label") or _hh_label(db.household(d["household_id"]))
    if d.get("ded"):
        return t("terms_q", lang, hh=label, pay=money(d["pay"]), leave=d["leave"], ded=money(d["ded"]))
    return t("terms_q_noded", lang, hh=label, pay=money(d["pay"]), leave=d["leave"])


def _commit_terms(person, d, lang, outs, finish, after=None):
    pid = person["id"]
    hid = d.get("household_id")
    if not hid:
        hid = db.create_household(pid, d["label"], nlu.make_aliases(d["label"]))
    h = db.household(hid)
    status = "SENT" if h["employer_id"] else "NOTED"
    db.add_terms(hid, d["pay"], d["leave"], d.get("ded"), d.get("work"), status, "worker")
    outs.append(_say(pid, "terms_saved", lang, hh=_hh_label(h)))
    if h["employer_id"]:
        outs += _maybe_prompt_employer(h["employer_id"])
    if after:
        for x in after:
            if not x.get("household_id") and (not x.get("new_label") or x.get("new_label") == d.get("label")):
                x["household_id"] = hid
        return _continue_drafts(pid, after, lang, today(), outs, finish, db.households_for_worker(pid))
    return finish()


# ---------------- adding a new home, one question at a time ----------------
LABEL_JUNK = {"नाम", "है", "हैं", "उनका", "उनकी", "उस", "घर", "का", "की", "के", "नाव", "आहे", "त्यांचं", "त्यांचे", "name", "is", "the",
              "उनके", "वो", "वह", "जी", "मालिक"}


def _clean_label(text):
    words = [w for w in nlu.normalize(text).split(" ") if w and w not in LABEL_JUNK and not find_amounts(w)]
    if not words or len(words) > 4 or any(w in nlu.YES | nlu.NO for w in words):
        return None
    return " ".join(words)


def _home_step(pid, home, lang, outs, finish, after):
    extra = {"home": home}
    if after is not None:
        extra["after_home"] = after
    if not home.get("label"):
        outs.append(_say(pid, "ah_name", lang))
    elif home.get("pay") is None:
        outs.append(_say(pid, "ah_pay", lang, name=home["label"]))
    elif home.get("leave") is None:
        outs.append(_say(pid, "ah_leave", lang))
    elif "ded" not in home:
        outs.append(_say(pid, "ah_ded", lang))
    else:
        d = {"household_id": None, "label": home["label"], "pay": home["pay"], "leave": home["leave"], "ded": home.get("ded"), "work": None}
        native, en = _terms_q(d, lang)
        outs.append(Out(pid, native, en, True))
        return finish("confirm_terms", terms_draft=d)
    return finish("add_home", **extra)


def _home_answer(pid, text, st, lang, outs, finish):
    home = st["home"]
    t_ = nlu.normalize(text)
    amts = [a for a in find_amounts(text)]
    unsure = any(w in t_ for w in ("तय नहीं", "पता नहीं", "नहीं पता", "ठरलं नाही", "माहीत नाही", "कुछ नहीं", "nahi pata", "not decided"))
    if not home.get("label"):
        home["label"] = nlu.guess_label(text) or _clean_label(text)
    elif home.get("pay") is None:
        # she may say everything at once: "तीन हज़ार महीना, दो छुट्टी, ज़्यादा पर सौ"
        r2 = nlu.parse_worker(home["label"] + ", " + text, [], lang)
        if r2.get("monthly_pay"):
            home["pay"] = r2["monthly_pay"]
            if r2.get("paid_leave_days") is not None:
                home["leave"] = r2["paid_leave_days"]
            if r2.get("extra_leave_deduction") is not None:
                home["ded"] = r2["extra_leave_deduction"]
        elif amts:
            home["pay"] = int(max(amts))
    elif home.get("leave") is None:
        if amts and amts[0] <= 31:
            home["leave"] = int(amts[0])
        elif unsure or any(w in t_.split(" ") for w in nlu.NO) or "कोई" in t_:
            home["leave"] = 0
    elif "ded" not in home:
        if amts:
            home["ded"] = int(amts[0])
        elif unsure or any(w in t_.split(" ") for w in nlu.NO):
            home["ded"] = None
    return _home_step(pid, home, lang, outs, finish, st.get("after_home"))


def _draft_from_entry(e, text, lang):
    return {"household_id": e["household_id"], "type": e["type"], "amount": e["amount"], "leave_days": e["leave_days"],
            "event_date": e["event_date"], "repay_per_month": e["repay_per_month"], "transcript": text, "language": lang,
            "audio_sha256": None, "supersedes_id": e["id"]}


def _balance(pid, h, lang, td):
    res = calc.payday(h["id"], td)
    hh = _hh_label(h)
    if not res["has_terms"]:
        native, en = t("no_terms", lang, hh=hh)
        return Out(pid, native, en, True)
    parts = [t("bal_head", lang, hh=hh, month=MONTHS[lang][td.month - 1], pay=money(res["pay"]))]
    if res["advance_cut"]:
        parts.append(t("bal_adv", lang, v=money(res["advance_cut"])))
    if res["leave_cut"]:
        n = res["extra_leave_days"]
        parts.append(t("bal_leave", lang, n=int(n) if float(n).is_integer() else n, v=money(res["leave_cut"])))
    if res["extra_work"]:
        parts.append(t("bal_extra", lang, v=money(res["extra_work"])))
    if res["deductions"]:
        parts.append(t("bal_ded", lang, v=money(res["deductions"])))
    if res.get("bonus"):
        parts.append(t("bal_bonus", lang, v=money(res["bonus"])))
    if res["already_paid"]:
        parts.append(t("bal_paid", lang, v=money(res["already_paid"])))
    parts.append(t("bal_due", lang, due=money(res["due"])))
    for e in res["unagreed_advances"]:
        parts.append(t("bal_unagreed_adv", lang, v=money(e["amount"])))
    if res["open_items"]:
        items_n = ", ".join(_short(e, lang) for e in res["open_items"][:4])
        items_e = ", ".join(_short(e, "en") for e in res["open_items"][:4])
        n, _ = t("bal_open", lang, hh=hh, items=items_n)
        _, en = t("bal_open", "hi", hh=hh, items=items_e)
        parts.append((n, en))
    native, en = _join(parts, lang)
    return Out(pid, native, en, True)


def _short(e, lang):
    w = TYPE_WORD[e["type"]][lang]
    if e["type"] == "leave":
        return f"{w} {e['event_date'][8:10].lstrip('0')}"
    return f"{w} ₹{money(e['amount'])}"


def invite_text(worker, h):
    meta = worker["address"].startswith("wa:") and config.META_DISPLAY_NUMBER
    num = "".join(ch for ch in (config.META_DISPLAY_NUMBER if meta else config.TWILIO_WHATSAPP_FROM) if ch.isdigit())
    link = f"https://wa.me/{num}?text={quote('LINK ' + h['invite_code'])}"
    s = (f"Hi! I'm {worker['name']}. I use Countersign to keep our pay record clear: I record advances, leave and payments "
         f"by voice, and you confirm with one tap. Nothing is paid or deducted through it.\n\n"
         f"To connect, open this link and press send:\n{link}\n(or send *LINK {h['invite_code']}* to {('+' + num) if num else 'the Countersign number'})")
    if config.TWILIO_SANDBOX_JOIN and not meta:
        s += f"\n\nFirst time only (test service): also send *{config.TWILIO_SANDBOX_JOIN}* to the same number."
    return s


# =====================================================================
# Employer
# =====================================================================
def next_pending(eid):
    hs = db.q("SELECT id FROM households WHERE employer_id=?", (eid,))
    ids = [h["id"] for h in hs]
    if not ids:
        return None
    qs = ",".join("?" * len(ids))
    items = []
    for tr in db.q(f"SELECT * FROM terms WHERE status='SENT' AND household_id IN ({qs})", ids):
        items.append(("terms", tr["created_at"], tr))
    for e in db.q(f"SELECT * FROM entries WHERE status='SENT' AND created_by='worker' AND household_id IN ({qs})", ids):
        items.append(("entry", e["created_at"], e))
    items.sort(key=lambda x: (x[1], x[2]["id"]))
    return (items[0][0], items[0][2]) if items else None


def _pending_count(eid):
    hs = db.q("SELECT id FROM households WHERE employer_id=?", (eid,))
    ids = [h["id"] for h in hs]
    if not ids:
        return 0
    qs = ",".join("?" * len(ids))
    n = db.q(f"SELECT COUNT(*) c FROM entries WHERE status='SENT' AND created_by='worker' AND household_id IN ({qs})", ids, one=True)["c"]
    n += db.q(f"SELECT COUNT(*) c FROM terms WHERE status='SENT' AND household_id IN ({qs})", ids, one=True)["c"]
    return n


def _employer_prompt(eid):
    p = next_pending(eid)
    if not p:
        return None
    kind, row = p
    h = db.household(row["household_id"])
    w = db.person_by_id(h["worker_id"])
    if kind == "terms":
        ded = f" · ₹{money(row['extra_leave_deduction'])} per extra leave day" if row["extra_leave_deduction"] else ""
        work = f"{row['work'].capitalize()} · " if row["work"] else ""
        body = (f"Countersign · {w['name']} recorded the terms for your home:\n*{work}₹{money(row['monthly_pay'])}/month · "
                f"{row['paid_leave_days']} paid leave days{ded}*\n\nReply *1* to confirm, or *2* if something is different.")
    else:
        e = dict(row)
        diff_hint = "Reply *2* if different" if e["type"] == "leave" else "Reply *2 <amount>* if different (e.g. 2 1000)"
        more = _pending_count(eid) - 1
        tail = f"\n\n({more} more after this)" if more > 0 else ""
        body = (f"Countersign · {w['name']} recorded for your home:\n*{employer_summary(e, w['name'], today())}*\n\n"
                f"Reply *1* to confirm\n{diff_hint}{tail}")
    return Out(eid, body, None, False)


def _maybe_prompt_employer(eid):
    if not eid:
        return []
    o = _employer_prompt(eid)
    return [o] if o else []


def handle_employer(person, text):
    td = today()
    eid = person["id"]
    r = nlu.parse_employer(text)
    outs = []
    a = r["action"]
    if a == "link":
        h = db.q("SELECT * FROM households WHERE invite_code=?", (r["code"],), one=True)
        if not h:
            return [Out(eid, "That code didn't match. Please check the link your worker sent.")]
        db.link_employer(h["id"], eid)
        w = db.person_by_id(h["worker_id"])
        outs.append(Out(eid, f"Linked ✅ You'll get a one-tap confirmation when {w['name']} records an advance, leave or "
                             f"payment for your home. Reply 1 to confirm or 2 if different. Nothing is paid or deducted through Countersign."))
        outs.append(_say(w["id"], "linked", _lang(w), hh=h["label"]))
        tr = db.current_terms(h["id"])
        if tr and tr["status"] == "NOTED":
            db.set_terms_status(tr["id"], "SENT", "worker")
        outs += _maybe_prompt_employer(eid)
        return outs

    if a in ("confirm", "different"):
        p = next_pending(eid)
        if not p:
            return [Out(eid, "Nothing is waiting for your confirmation right now. To record a payment, type e.g. 'paid 2500 salary'.")]
        kind, row = p
        h = db.household(row["household_id"])
        w = db.person_by_id(h["worker_id"])
        wl = _lang(w)
        if kind == "terms":
            if a == "confirm":
                db.set_terms_status(row["id"], "CONFIRMED", "employer")
                outs.append(Out(eid, f"✅ Terms confirmed. {w['name']} has been told."))
                outs.append(_say(w["id"], "terms_confirmed", wl, hh=h["label"]))
            else:
                db.set_terms_status(row["id"], "DIFFERENT", "employer", note=r.get("note"))
                outs.append(Out(eid, f"Noted as Different. {w['name']} has been told. Please agree the terms with her and she'll record them again."))
                outs.append(_say(w["id"], "terms_different", wl, hh=h["label"]))
        else:
            e = dict(row)
            if a == "confirm":
                db.set_entry_status(e["id"], "CONFIRMED", "employer")
                outs.append(Out(eid, f"✅ Confirmed. {w['name']} has been told."))
                outs.append(_say_s(w["id"], "confirmed", wl, e, h["label"], td))
            else:
                if e["type"] != "leave" and r.get("amount") is None and not r.get("note"):
                    return [Out(eid, "What amount is correct? Reply like: 2 1000")]
                db.set_entry_status(e["id"], "DIFFERENT", "employer", counter_amount=r.get("amount"), note=r.get("note"))
                if e["type"] != "leave" and r.get("amount") is not None:
                    outs.append(Out(eid, f"Noted as Different (you: ₹{money(r['amount'])} · {w['name']}: ₹{money(e['amount'])}). "
                                         f"{w['name']} has been told in her language. Both versions are kept."))
                    outs.append(_say(w["id"], "different", wl, hh=h["label"], c=money(r["amount"]), a=money(e["amount"])))
                else:
                    outs.append(Out(eid, f"Noted as Different. {w['name']} has been told. Both versions are kept."))
                    outs.append(_say_s(w["id"], "different_noamt", wl, e, h["label"], td))
        nxt = _employer_prompt(eid)
        if nxt:
            outs.append(nxt)
        return outs

    if a == "entry":
        h = db.q("SELECT * FROM households WHERE employer_id=? ORDER BY id LIMIT 1", (eid,), one=True)
        if not h:
            return [Out(eid, "You're not linked to any worker yet. Ask her to forward you her Countersign link.")]
        if r["entry_type"] != "leave" and not r.get("amount"):
            return [Out(eid, "Please include the amount, e.g. 'paid 2500 salary'.")]
        new_id = db.add_entry(household_id=h["id"], created_by="employer", type=r["entry_type"], amount=r.get("amount"),
                              leave_days=r.get("leave_days"), event_date=td.isoformat(), transcript=text,
                              language="en", status="SENT")
        w = db.person_by_id(h["worker_id"])
        outs.append(Out(eid, f"Sent to {w['name']} to confirm by voice: {employer_summary(dict(db.entry(new_id)), w['name'], td)}."))
        outs += _queue_countersign(w, new_id)
        return outs

    return [Out(eid, "Reply *1* to confirm or *2 <amount>* if different. To record a payment you made, type e.g. 'paid 2500 salary'.")]


def _queue_countersign(worker, entry_id):
    st = db.get_state(worker["address"])
    st.setdefault("queue", [])
    lang = _lang(worker)
    if st.get("state", "idle") == "idle":
        e = db.entry(entry_id)
        h = db.household(e["household_id"])
        st["state"] = "countersign"; st["entry_id"] = entry_id
        db.save_state(worker["address"], st)
        return [_say_s(worker["id"], "employer_says", lang, dict(e), h["label"], today())]
    st["queue"].append(entry_id)
    db.save_state(worker["address"], st)
    return []


# =====================================================================
# Demo seeding (web twin sessions and WhatsApp demo)
# =====================================================================
def seed_worker(worker_id, employer_id=None, lang="hi"):
    """Two homes: Sharma madam (linked, confirmed terms, two confirmed leave days) and Kulkarni didi (not linked)."""
    td = today()
    sh_label = "शर्मा मैडम" if lang == "hi" else "शर्मा मॅडम"
    ku_label = "कुलकर्णी दीदी" if lang == "hi" else "कुलकर्णी ताई"
    h1 = db.create_household(worker_id, sh_label, ["शर्मा", "sharma", "शर्मां"])
    h2 = db.create_household(worker_id, ku_label, ["कुलकर्णी", "kulkarni"])
    if employer_id:
        db.link_employer(h1, employer_id)
    db.add_terms(h1, 3000, 2, 100, "cooking", "CONFIRMED" if employer_id else "NOTED", "worker")
    db.add_terms(h2, 1800, 2, 60, "cleaning", "NOTED", "worker")
    for day in sorted({max(1, td.day - 9), max(1, td.day - 4)}):
        eid = db.add_entry(household_id=h1, created_by="worker", type="leave", leave_days=1,
                           event_date=td.replace(day=day).isoformat(), transcript="(demo seed)", language=lang,
                           status="SENT" if employer_id else "NOTED")
        if employer_id:
            db.set_entry_status(eid, "CONFIRMED", "employer")
    return h1, h2
