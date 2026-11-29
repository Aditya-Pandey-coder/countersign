"""The countersign loop. Channel-agnostic: returns Out messages; delivery.py sends them."""
import json
from dataclasses import dataclass
from datetime import date, datetime
from urllib.parse import quote
from zoneinfo import ZoneInfo

from . import calc, config, db, nlu
from .i18n import employer_summary, entry_summary, money, t, MONTHS, TYPE_WORD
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
    households = db.households_for_worker(person["id"])
    r = nlu.understand_worker(text, households, lang_hint, td, st)
    lang = r["lang"]
    if lang != person["language"]:
        db.set_language(person["id"], lang)
    pid = person["id"]
    outs = []
    state = st.get("state", "idle")

    def finish(new_state="idle", **extra):
        st["state"] = new_state
        for k in ("draft", "entry_id", "terms_draft"):
            if k not in extra and new_state == "idle":
                st.pop(k, None)
        st.update(extra)
        if st["state"] == "idle" and st["queue"]:
            eid = st["queue"].pop(0)
            e = db.entry(eid)
            if e and e["status"] == "SENT":
                h = db.household(e["household_id"])
                outs.append(_say(pid, "employer_says", lang, hh=_hh_label(h), summary=entry_summary(dict(e), _hh_label(h), lang, td)))
                st["state"] = "countersign"; st["entry_id"] = eid
        db.save_state(addr, st)
        return outs

    # ---------- waiting for an answer ----------
    if state == "confirm_draft" and st.get("draft"):
        d = st["draft"]
        if r["yes"] and not r["no"]:
            return _commit_draft(person, st, d, r["send"], lang, outs, finish)
        if r["no"] or r["intent"] == "amount_only":
            amt = _correction_amount(text, d)
            if amt and d["type"] != "leave":
                d["amount"] = amt
                outs.append(_readback(pid, d, lang, td))
                return finish("confirm_draft", draft=d)
            if r["intent"] != "record_entry":
                outs.append(_say(pid, "repeat", lang))
                return finish()
        elif r["intent"] != "record_entry":
            outs.append(_readback(pid, d, lang, td))
            return finish("confirm_draft", draft=d)
        # a fresh record_entry replaces the draft: fall through

    elif state == "ask_amount" and st.get("draft"):
        d = st["draft"]
        amts = find_amounts(text)
        if amts:
            d["amount"] = int(amts[-1])
            outs.append(_readback(pid, d, lang, td))
            return finish("confirm_draft", draft=d)
        if r["no"]:
            outs.append(_say(pid, "repeat", lang)); return finish()
        outs.append(_say(pid, "ask_amount", lang)); return finish("ask_amount", draft=d)

    elif state == "ask_house" and st.get("draft"):
        d = st["draft"]
        hid = nlu.match_household(nlu.normalize(text), households)
        if hid:
            d["household_id"] = hid
            return _continue_draft(pid, d, lang, td, outs, finish)
        if r["intent"] != "record_entry":
            outs.append(_say(pid, "which_house", lang, list=", ".join(h["label"] for h in households)))
            return finish("ask_house", draft=d)

    elif state == "confirm_send" and st.get("entry_id"):
        e = db.entry(st["entry_id"])
        if (r["yes"] or r["send"]) and not r["no"]:
            outs += _send_entry(person, e, lang)
            return finish()
        if r["no"]:
            outs.append(_say(pid, "saved_note", lang)); return finish()
        # she moved on to something else: entry stays as her note

    elif state == "confirm_terms" and st.get("terms_draft"):
        d = st["terms_draft"]
        if r["yes"] and not r["no"]:
            return _commit_terms(person, d, lang, outs, finish)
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
        outs.append(_say(pid, "employer_says", lang, hh=_hh_label(h), summary=entry_summary(dict(e), _hh_label(h), lang, td)))
        return finish("countersign", entry_id=e["id"])

    # ---------- fresh request ----------
    intent = r["intent"]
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
        d = {"household_id": r["household_id"], "label": r.get("label"), "pay": r["monthly_pay"],
             "leave": r["paid_leave_days"] if r["paid_leave_days"] is not None else 0,
             "ded": r["extra_leave_deduction"], "work": r.get("work")}
        if not d["pay"] or (not d["household_id"] and not d["label"]):
            outs.append(_say(pid, "welcome", lang)); return finish()
        native, en = _terms_q(d, lang)
        outs.append(Out(pid, native, en, True))
        return finish("confirm_terms", terms_draft=d)

    if intent == "record_entry":
        d = {"household_id": r["household_id"], "type": r["entry_type"] or "advance", "amount": r["amount"],
             "leave_days": r["leave_days"], "event_date": r["event_date"], "repay_per_month": r["repay_per_month"],
             "transcript": text, "language": lang, "audio_sha256": audio_sha, "send": r["send"]}
        if r.get("_guard_rejected") and d["type"] != "leave":
            d["amount"] = None
        if not households:
            outs.append(_say(pid, "no_house", lang)); return finish()
        if not d["household_id"]:
            outs.append(_say(pid, "which_house", lang, list=", ".join(h["label"] for h in households)))
            return finish("ask_house", draft=d)
        return _continue_draft(pid, d, lang, td, outs, finish)

    if not households:
        outs.append(_say(pid, "welcome", lang))
    else:
        outs.append(_say(pid, "not_understood", lang))
    return finish()


def _correction_amount(text, d):
    amts = [a for a in find_amounts(text) if a != d.get("repay_per_month")]
    return int(amts[-1]) if amts else None


def _continue_draft(pid, d, lang, td, outs, finish):
    if d["type"] != "leave" and not d.get("amount"):
        outs.append(_say(pid, "ask_amount", lang))
        return finish("ask_amount", draft=d)
    outs.append(_readback(pid, d, lang, td))
    return finish("confirm_draft", draft=d)


def _readback(pid, d, lang, td):
    h = db.household(d["household_id"])
    parts = [(entry_summary(d, _hh_label(h), lang, td), entry_summary(d, _hh_label(h), "en", td))]
    terms = db.current_terms(h["id"])
    if d.get("amount") and terms and terms["monthly_pay"] and d["amount"] > terms["monthly_pay"] and d["type"] != "salary_paid":
        parts.append(t("big_amount", lang))
    parts.append(t("confirm_q", lang))
    native, en = _join(parts, lang)
    return Out(pid, native, en, True)


def _commit_draft(person, st, d, send_now, lang, outs, finish):
    pid = person["id"]
    eid = db.add_entry(household_id=d["household_id"], created_by="worker", type=d["type"], amount=d.get("amount"),
                       leave_days=d.get("leave_days"), event_date=d["event_date"], repay_per_month=d.get("repay_per_month"),
                       transcript=d.get("transcript"), audio_sha256=d.get("audio_sha256"), language=lang, status="NOTED")
    h = db.household(d["household_id"])
    if not h["employer_id"]:
        outs.append(_say(pid, "not_linked", lang, hh=_hh_label(h)))
        return finish()
    if send_now or d.get("send"):
        outs += _send_entry(person, db.entry(eid), lang)
        return finish()
    outs.append(_say(pid, "ask_send", lang, hh=_hh_label(h)))
    return finish("confirm_send", entry_id=eid)


def _send_entry(person, e, lang):
    h = db.household(e["household_id"])
    db.set_entry_status(e["id"], "SENT", "worker")
    outs = [_say(person["id"], "sent", lang, hh=_hh_label(h))]
    outs += _maybe_prompt_employer(h["employer_id"])
    return outs


def _terms_q(d, lang):
    label = d.get("label") or _hh_label(db.household(d["household_id"]))
    if d.get("ded"):
        return t("terms_q", lang, hh=label, pay=money(d["pay"]), leave=d["leave"], ded=money(d["ded"]))
    return t("terms_q_noded", lang, hh=label, pay=money(d["pay"]), leave=d["leave"])


def _commit_terms(person, d, lang, outs, finish):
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
    return finish()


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
    num = "".join(ch for ch in config.TWILIO_WHATSAPP_FROM if ch.isdigit())
    link = f"https://wa.me/{num}?text={quote('LINK ' + h['invite_code'])}"
    s = (f"Hi! I'm {worker['name']}. I use Countersign to keep our pay record clear: I record advances, leave and payments "
         f"by voice, and you confirm with one tap. Nothing is paid or deducted through it.\n\n"
         f"To connect, open this link and press send:\n{link}\n(or send *LINK {h['invite_code']}* to {config.TWILIO_WHATSAPP_FROM.replace('whatsapp:', '')})")
    if config.TWILIO_SANDBOX_JOIN:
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
        body = (f"Countersign · {w['name']} recorded for your home:\n*{employer_summary(e, w['name'], today())}*\n\n"
                f"Reply *1* to confirm\n{diff_hint}")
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
                outs.append(_say(w["id"], "confirmed", wl, hh=h["label"], summary=entry_summary(e, h["label"], wl, td)))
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
                    outs.append(_say(w["id"], "different_noamt", wl, hh=h["label"], summary=entry_summary(e, h["label"], wl, td)))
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
        return [_say(worker["id"], "employer_says", lang, hh=h["label"], summary=entry_summary(dict(e), h["label"], lang, today()))]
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
