"""End-to-end tests of the countersign loop through the web-twin API (no API keys needed: rules only)."""
import os
import tempfile

os.environ["DATA_DIR"] = tempfile.mkdtemp()
for k in ("SARVAM_API_KEY", "GEMINI_API_KEY", "TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN"):
    os.environ[k] = ""

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402
from app.numbers import find_amounts  # noqa: E402

c = TestClient(app)


def new_session(lang="hi"):
    return c.post("/api/sim/session", json={"lang": lang}).json()["sid"]


def say(sid, role, text):
    assert c.post("/api/sim/text", json={"sid": sid, "role": role, "text": text}).status_code == 200
    return c.get("/api/sim/feed", params={"sid": sid}).json()


def last(feed, role):
    outs = [m for m in feed[role] if m["direction"] == "out"]
    return outs[-1]["text"] if outs else ""


def hh(feed, i=0):
    return feed["record"]["households"][i]


def test_numbers():
    assert find_amounts("पंद्रह सौ") == [1500]
    assert find_amounts("डेढ़ हज़ार") == [1500]
    assert find_amounts("पंधराशे") == [1500]
    assert find_amounts("साढ़े तीन सौ") == [350]


def test_full_loop_confirm_and_payday():
    sid = new_session()
    f = say(sid, "worker", "शर्मा मैडम ने आज पंद्रह सौ एडवांस दिया, हर महीने पांच सौ कटेगा")
    assert "1,500" in last(f, "worker") and "500" in last(f, "worker") and "सही है" in last(f, "worker")
    f = say(sid, "worker", "हाँ भेजो")
    assert "भेज दिया" in last(f, "worker")
    assert "1,500 advance" in last(f, "employer") and "Reply *1*" in last(f, "employer")
    f = say(sid, "employer", "1")
    assert "पक्का कर दिया" in last(f, "worker")
    adv = [e for e in hh(f)["entries"] if e["type"] == "advance"][0]
    assert adv["status"] == "CONFIRMED" and adv["repay_per_month"] == 500
    # two seeded leave days == paid allowance, so no leave cut yet
    f = say(sid, "worker", "शर्मा मैडम का हिसाब बताओ")
    assert "2,500" in last(f, "worker"), last(f, "worker")
    # third leave day -> one extra day -> 100 cut
    f = say(sid, "worker", "शर्मा मैडम के यहाँ आज छुट्टी ली")
    assert "छुट्टी" in last(f, "worker") and "सही है" in last(f, "worker")
    f = say(sid, "worker", "हाँ")
    assert "को भेजूँ" in last(f, "worker")
    f = say(sid, "worker", "हाँ")
    f = say(sid, "employer", "1")
    f = say(sid, "worker", "शर्मा मैडम का हिसाब बताओ")
    assert "2,400" in last(f, "worker"), last(f, "worker")
    assert hh(f)["payday"]["due"] == 2400
    assert f["record"]["chain"]["ok"]


def test_different_same_day():
    sid = new_session()
    say(sid, "worker", "शर्मा मैडम के यहाँ एक्स्ट्रा काम किया, दो सौ रुपये")
    say(sid, "worker", "हाँ भेजो")
    f = say(sid, "employer", "2")
    assert "What amount" in last(f, "employer")
    f = say(sid, "employer", "2 100")
    assert "₹100" in last(f, "worker") and "₹200" in last(f, "worker")
    e = [x for x in hh(f)["entries"] if x["type"] == "extra_work"][0]
    assert e["status"] == "DIFFERENT" and e["counter_amount"] == 100
    # not counted in payday, listed as open
    assert hh(f)["payday"]["extra_work"] == 0 and hh(f)["payday"]["open_items"]


def test_correction_before_sending():
    sid = new_session()
    f = say(sid, "worker", "शर्मा मैडम ने पांच सौ एडवांस दिया")
    assert "500" in last(f, "worker")
    f = say(sid, "worker", "नहीं, हज़ार")
    assert "1,000" in last(f, "worker") and "सही है" in last(f, "worker")


def test_employer_entry_worker_disputes():
    sid = new_session()
    f = say(sid, "employer", "paid 2500 salary")
    assert "Sent to Sunita" in last(f, "employer")
    assert "2,500" in last(f, "worker") and "सही है" in last(f, "worker")
    f = say(sid, "worker", "नहीं, दो हज़ार मिले")
    e = [x for x in hh(f)["entries"] if x["type"] == "salary_paid"][0]
    assert e["status"] == "DIFFERENT" and e["counter_amount"] == 2000
    assert "different" in last(f, "employer").lower()


def test_marathi():
    sid = new_session("mr")
    f = say(sid, "worker", "शर्मा मॅडमनी आज पंधराशे उचल दिली")
    assert "उचल" in last(f, "worker") and "1,500" in last(f, "worker") and "बरोबर" in last(f, "worker")


def test_setup_new_household_by_voice():
    sid = new_session()
    f = say(sid, "worker", "पाटील ताई, खाना, दो हज़ार महीना, दो छुट्टी, ज़्यादा छुट्टी पर अस्सी रुपये")
    msg = last(f, "worker")
    assert "2,000" in msg and "₹80" in msg, msg
    f = say(sid, "worker", "हाँ")
    labels = [h["label"] for h in f["record"]["households"]]
    assert any("पाटील" in l for l in labels)


def test_ask_household_when_missing():
    sid = new_session()
    f = say(sid, "worker", "आज पांच सौ एडवांस मिला")
    assert "कौन सा घर" in last(f, "worker")
    f = say(sid, "worker", "शर्मा")
    assert "500" in last(f, "worker") and "सही है" in last(f, "worker")


def test_unconfirmed_terms_no_total():
    sid = new_session()
    f = say(sid, "worker", "कुलकर्णी दीदी का हिसाब बताओ")
    assert "पक्की नहीं" in last(f, "worker")


def test_twilio_webhook_acks_immediately():
    r = c.post("/webhook/twilio", data={"From": "whatsapp:+910000000001", "Body": "hello", "MessageSid": "SM1"})
    assert r.status_code == 200 and "<Response>" in r.text


def test_whatsapp_onboarding_invite_link_confirm():
    from app import db
    W, E = "whatsapp:+919000000001", "whatsapp:+919000000002"
    n = [0]

    def wa(frm, body, name="Sunita"):
        n[0] += 1
        r = c.post("/webhook/twilio", data={"From": frm, "Body": body, "MessageSid": f"SMX{n[0]}", "ProfileName": name})
        assert r.status_code == 200

    def last_out(addr):
        p = db.get_person(addr)
        rows = [m for m in db.messages_for([p["id"]]) if m["direction"] == "out"]
        return rows[-1]["text"] if rows else ""

    wa(W, "नमस्ते")
    p0 = db.get_person(W)
    outs0 = [m["text"] for m in db.messages_for([p0["id"]]) if m["direction"] == "out"]
    assert any("काउंटरसाइन" in m for m in outs0) and "/record/" in outs0[-1]   # welcome + record link
    wa(W, "शर्मा मैडम, खाना, तीन हज़ार महीना, दो छुट्टी, ज़्यादा छुट्टी पर सौ रुपये")
    assert "3,000" in last_out(W)
    wa(W, "हाँ")
    wa(W, "शर्मा मैडम को जोड़ो")
    invite = last_out(W)
    assert "LINK " in invite
    code = invite.split("LINK ")[1].split("*")[0].split(")")[0].strip()[:5]
    wa(E, f"LINK {code}", name="Mrs Sharma")
    assert "terms" in last_out(E).lower() and "Reply *1*" in last_out(E)
    wa(E, "1")
    assert "पक्की" in last_out(W)
    wa(W, "शर्मा मैडम ने आज डेढ़ हज़ार एडवांस दिया")
    assert "1,500" in last_out(W)
    wa(W, "हाँ भेजो")
    assert "1,500 advance" in last_out(E)
    wa(E, "1")
    assert "पक्का" in last_out(W)
    wa(W, "शर्मा मैडम का हिसाब बताओ")
    assert "रिपेमेंट" not in last_out(W)
    assert "तय नहीं" in last_out(W)   # no repayment plan agreed -> not deducted, said honestly
    assert db.verify_chain()["ok"]


def test_tamper_detected():
    from app import db
    sid = new_session()
    say(sid, "worker", "शर्मा मैडम ने आज पांच सौ एडवांस दिया")
    say(sid, "worker", "हाँ")
    assert db.verify_chain()["ok"]
    db.x("UPDATE entries SET amount=amount+1 WHERE id=(SELECT MAX(id) FROM entries)")
    assert not db.verify_chain()["ok"]
    db.x("UPDATE entries SET amount=amount-1 WHERE id=(SELECT MAX(id) FROM entries)")


def test_one_phone_mode_browser_employer():
    from app import db, config
    config.ADMIN_TOKEN = "t0ken"
    r = c.post("/api/admin/seed-whatsapp", json={"token": "t0ken", "worker_phone": "+919111111111"}).json()
    key = r["record_url"].rsplit("/", 1)[1]
    W = "whatsapp:+919111111111"
    c.post("/webhook/twilio", data={"From": W, "Body": "शर्मा मैडम ने आज पंद्रह सौ एडवांस दिया, हर महीने पांच सौ कटेगा", "MessageSid": "SMone1"})
    c.post("/webhook/twilio", data={"From": W, "Body": "हाँ भेजो", "MessageSid": "SMone2"})
    ef = c.get(f"/api/record/{key}/employer").json()
    assert ef["employer"] and "1,500 advance" in ef["messages"][-1]["text"]
    assert c.post(f"/api/record/{key}/employer", json={"text": "1"}).status_code == 200
    rec = c.get(f"/api/record/{key}").json()
    adv = [e for e in rec["households"][0]["entries"] if e["type"] == "advance"][0]
    assert adv["status"] == "CONFIRMED"


def test_whole_week_in_one_voice_note():
    sid = new_session()
    f = say(sid, "worker", "इस हफ्ते शर्मा मैडम के यहाँ दो दिन छुट्टी ली, शर्मा मैडम ने पंद्रह सौ एडवांस दिया और कुलकर्णी दीदी ने दो सौ एक्स्ट्रा काम के दिए")
    m = last(f, "worker")
    assert "3 बातें" in m and "पहली" in m and "दूसरी" in m and "तीसरी" in m and "1,500" in m and "200" in m, m
    f = say(sid, "worker", "दूसरी गलत है, बारह सौ")
    m = last(f, "worker")
    assert "1,200" in m and "1,500" not in m, m
    f = say(sid, "worker", "हाँ भेजो")
    w_msgs = [x["text"] for x in f["worker"] if x["direction"] == "out"][-3:]
    assert any("कुलकर्णी" in x and "नोट" in x for x in w_msgs), w_msgs      # unlinked home -> her note
    assert "(1 more after this)" in last(f, "employer")
    f = say(sid, "employer", "1")
    assert "Reply *1*" in last(f, "employer")                                # next item is offered
    f = say(sid, "employer", "1")
    sh = hh(f, 0)
    new = [e for e in sh["entries"] if e["transcript"] != "(demo seed)"]
    assert len(new) == 2 and all(e["status"] == "CONFIRMED" for e in new)
    adv = [e for e in new if e["type"] == "advance"][0]
    assert adv["amount"] == 1200
    assert sh["payday"]["leave_days"] == 4 and sh["payday"]["leave_cut"] == 200


def test_whole_week_remove_and_missing_amount():
    sid = new_session()
    f = say(sid, "worker", "शर्मा मैडम ने एडवांस दिया और कल छुट्टी ली")
    assert "कितने पैसे" in last(f, "worker"), last(f, "worker")
    f = say(sid, "worker", "पांच सौ")
    m = last(f, "worker")
    assert "2 बातें" in m and "500" in m, m
    f = say(sid, "worker", "दूसरी हटाओ")
    m = last(f, "worker")
    assert "छुट्टी" not in m.split("हटा दी")[-1] and "500" in m, m
    f = say(sid, "worker", "हाँ")
    assert "भेजूँ" in last(f, "worker")


def test_questions_answered_from_record_without_ai():
    sid = new_session()
    say(sid, "worker", "शर्मा मैडम ने आज पंद्रह सौ एडवांस दिया, हर महीने पांच सौ कटेगा")
    say(sid, "worker", "हाँ भेजो")
    say(sid, "employer", "1")
    f = say(sid, "worker", "शर्मा मैडम का एडवांस कितना बाकी है?")
    m = last(f, "worker")
    assert "500" in m and "1,000" in m, m
    f = say(sid, "worker", "इस महीने मैंने कितनी छुट्टी ली?")
    m = last(f, "worker")
    assert "2" in m and "छुट्टी" in m, m
    f = say(sid, "worker", "तुम क्या कर सकती हो?")
    assert "हिसाब" in last(f, "worker")
    f = say(sid, "worker", "घरेलू कामगारों के लिए सरकार की कौन सी योजना है?")
    assert "यूनियन" in last(f, "worker")      # no AI key: honest fallback, no made-up facts


def test_ai_answer_with_wrong_number_is_rejected(monkeypatch):
    from app import answer
    sid = new_session()
    say(sid, "worker", "शर्मा मैडम ने आज पंद्रह सौ एडवांस दिया, हर महीने पांच सौ कटेगा")
    say(sid, "worker", "हाँ भेजो")
    say(sid, "employer", "1")
    monkeypatch.setattr(answer.config, "GEMINI_API_KEY", "fake")
    monkeypatch.setattr(answer, "_gemini", lambda *a, **k: ("आपका ₹9,999 बाकी है।", []))
    f = say(sid, "worker", "मेरा एडवांस कितना बाकी है?")
    m = last(f, "worker")
    assert "9,999" not in m and "1,000" in m, m
    monkeypatch.setattr(answer, "_gemini", lambda *a, **k: ("शर्मा मैडम के ₹1,500 एडवांस में से ₹1,000 बाकी रहेंगे।", []))
    f = say(sid, "worker", "मेरा एडवांस कितना बाकी है?")
    assert "₹1,000 बाकी" in last(f, "worker")


def test_general_question_uses_ai_with_sources(monkeypatch):
    from app import answer
    sid = new_session()
    monkeypatch.setattr(answer.config, "GEMINI_API_KEY", "fake")
    monkeypatch.setattr(answer, "_gemini", lambda *a, **k: ("यह नियम राज्य के हिसाब से अलग होता है।", [{"title": "labour.gov.in", "uri": "x"}]))
    f = say(sid, "worker", "घरेलू कामगार की न्यूनतम मज़दूरी क्या है?")
    outs = [x["text"] for x in f["worker"] if x["direction"] == "out"]
    assert "राज्य" in outs[-2] and "labour.gov.in" in outs[-1]


def test_meta_whatsapp_two_phones(monkeypatch):
    from app import config, db, meta_client
    sent = []
    monkeypatch.setattr(meta_client, "send_text", lambda to, body: sent.append((to, body)) or "id")
    monkeypatch.setattr(meta_client, "send_audio", lambda to, ogg: None)
    config.ADMIN_TOKEN = "t0ken"
    assert c.get("/webhook/meta", params={"hub.mode": "subscribe", "hub.verify_token": config.META_VERIFY_TOKEN,
                                          "hub.challenge": "42"}).text == "42"
    r = c.post("/api/admin/seed-whatsapp", json={"token": "t0ken", "channel": "meta",
                                                 "worker_phone": "+91 81600 00001", "employer_phone": "+91 81600 00002"}).json()
    assert r["ok"]

    def msg(frm, text, mid):
        body = {"entry": [{"changes": [{"value": {"contacts": [{"wa_id": frm, "profile": {"name": "X"}}],
                                                  "messages": [{"from": frm, "id": mid, "type": "text", "text": {"body": text}}]}}]}]}
        assert c.post("/webhook/meta", json=body).status_code == 200

    msg("918160000001", "शर्मा मैडम ने आज पंद्रह सौ एडवांस दिया, हर महीने पांच सौ कटेगा", "m1")
    assert any(to == "918160000001" and "1,500" in b for to, b in sent)
    msg("918160000001", "हाँ भेजो", "m2")
    assert any(to == "918160000002" and "1,500 advance" in b for to, b in sent)
    msg("918160000002", "1", "m3")
    assert any(to == "918160000001" and "पक्का" in b for to, b in sent)
    msg("918160000002", "1", "m3")            # duplicate delivery is ignored
