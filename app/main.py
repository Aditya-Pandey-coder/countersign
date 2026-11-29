import logging
import secrets
import uuid

from fastapi import BackgroundTasks, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from . import calc, config, db, delivery, engine, speech, twilio_client
from .i18n import entry_summary

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("countersign")

app = FastAPI(title="Countersign", version="1.0")
STATIC = config.BASE_DIR / "static"
db.conn()
app.mount("/static", StaticFiles(directory=STATIC), name="static")
app.mount("/media", StaticFiles(directory=config.MEDIA_DIR), name="media")

COULD_NOT_HEAR = {"hi": ("माफ़ कीजिए, आवाज़ साफ़ नहीं आई। फिर से बोलिए।", "Sorry, I couldn't hear that clearly. Please say it again."),
                  "mr": ("माफ करा, आवाज स्पष्ट आला नाही. पुन्हा बोला.", "Sorry, I couldn't hear that clearly. Please say it again.")}


# ---------------- pages ----------------
@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


@app.get("/twin")
def twin():
    return FileResponse(STATIC / "twin.html")


@app.get("/record/{key}")
def record_page(key: str):
    return FileResponse(STATIC / "record.html")


@app.get("/healthz")
def healthz():
    return {"ok": True}


@app.get("/api/config")
def api_config():
    return {"features": config.features(), "whatsapp_number": config.TWILIO_WHATSAPP_FROM.replace("whatsapp:", ""),
            "sandbox_join": config.TWILIO_SANDBOX_JOIN}


# ---------------- shared processing ----------------
def process_text(person_id, text, lang_hint=None, audio_sha=None):
    p = db.person_by_id(person_id)
    delivery.set_busy(person_id, True)
    try:
        if p["role"] == "employer":
            outs = engine.handle_employer(p, text)
        else:
            outs = engine.handle_worker(p, text, lang_hint, audio_sha)
        delivery.deliver(outs)
    except Exception:
        log.exception("processing failed")
        delivery.reply_text(person_id, "माफ़ कीजिए, कुछ गड़बड़ हुई। फिर से बोलिए।", "Sorry, something went wrong. Please try again.",
                            speak=p["role"] != "employer")
    finally:
        delivery.set_busy(person_id, False)


def process_audio(person_id, audio, filename, ctype, lang_hint=None):
    p = db.person_by_id(person_id)
    delivery.set_busy(person_id, True)
    try:
        sha = speech.sha256(audio)
        ext = (filename.rsplit(".", 1)[-1] if "." in filename else "ogg")[:5]
        own_url = speech.save_media(audio, ext)
        code = {"hi": "hi-IN", "mr": "mr-IN"}.get(lang_hint or "", "unknown")
        transcript, lang_code = speech.transcribe(audio, filename, ctype, code)
        if not transcript:
            db.add_message(person_id, "in", "🎤 (unclear)", None, own_url)
            lang = p["language"] if p["language"] in COULD_NOT_HEAR else "hi"
            delivery.reply_text(person_id, *COULD_NOT_HEAR[lang], speak=p["role"] != "employer")
            return
        db.add_message(person_id, "in", transcript, None, own_url)
    finally:
        delivery.set_busy(person_id, False)
    process_text(person_id, transcript, lang_code, sha)


# ---------------- web twin ----------------
def _sim_people(sid):
    w = db.get_person(f"web:{sid}:w")
    e = db.get_person(f"web:{sid}:e")
    return w, e


@app.post("/api/sim/session")
async def sim_session(req: Request):
    body = await req.json() if req.headers.get("content-type", "").startswith("application/json") else {}
    sid = (body.get("sid") or "").strip()
    lang = body.get("lang") if body.get("lang") in ("hi", "mr") else "hi"
    w, e = _sim_people(sid) if sid else (None, None)
    if not w:
        sid = secrets.token_urlsafe(6)
        eid = db.create_person(f"web:{sid}:e", "employer", "Mrs. Sharma", "en")
        wid = db.create_person(f"web:{sid}:w", "worker", "Sunita", lang)
        engine.seed_worker(wid, eid, lang)
        w, e = _sim_people(sid)
    return {"sid": sid, "worker": dict(w), "employer": dict(e), "record_key": w["record_key"]}


@app.post("/api/sim/text")
async def sim_text(req: Request, bg: BackgroundTasks):
    b = await req.json()
    w, e = _sim_people(b.get("sid", ""))
    if not w:
        raise HTTPException(404, "session not found")
    p = w if b.get("role") == "worker" else e
    text = (b.get("text") or "").strip()
    if not text:
        raise HTTPException(400, "empty")
    db.add_message(p["id"], "in", text)
    bg.add_task(process_text, p["id"], text, b.get("lang"))
    return {"ok": True}


@app.post("/api/sim/voice")
async def sim_voice(bg: BackgroundTasks, sid: str = Form(...), role: str = Form("worker"), lang: str = Form(""),
                    file: UploadFile = File(...)):
    w, e = _sim_people(sid)
    if not w:
        raise HTTPException(404, "session not found")
    if not config.SARVAM_API_KEY:
        raise HTTPException(400, "server speech-to-text not configured; use browser speech")
    p = w if role == "worker" else e
    audio = await file.read()
    if len(audio) < 800:
        raise HTTPException(400, "recording too short")
    bg.add_task(process_audio, p["id"], audio, file.filename or "audio.webm", file.content_type or "audio/webm", lang or None)
    return {"ok": True}


@app.get("/api/sim/feed")
def sim_feed(sid: str):
    w, e = _sim_people(sid)
    if not w:
        raise HTTPException(404, "session not found")
    msgs = [dict(m) for m in db.messages_for([w["id"], e["id"]])]
    return {"worker": [m for m in msgs if m["person_id"] == w["id"]],
            "employer": [m for m in msgs if m["person_id"] == e["id"]],
            "busy": {"worker": delivery.is_busy(w["id"]), "employer": delivery.is_busy(e["id"])},
            "record": record_data(w)}


@app.post("/api/sim/reset")
async def sim_reset(req: Request):
    b = await req.json()
    w, e = _sim_people(b.get("sid", ""))
    if w:
        for p in (w, e):
            db.x("UPDATE people SET address=? WHERE id=?", (f"retired:{uuid.uuid4().hex}", p["id"]))
    return {"ok": True}


# ---------------- record ----------------
def record_data(w):
    td = engine.today()
    out = {"worker": {"name": w["name"], "language": w["language"]}, "households": [], "chain": db.verify_chain()}
    for h in db.households_for_worker(w["id"]):
        emp = db.person_by_id(h["employer_id"]) if h["employer_id"] else None
        terms = db.current_terms(h["id"])
        entries = []
        for e in db.entries_for_household(h["id"]):
            d = dict(e)
            d["status_effective"] = calc.effective_status(d)
            d["summary_en"] = entry_summary(d, h["label"], "en", td)
            d["entry_hash"] = (d["entry_hash"] or "")[:10]
            d.pop("prev_hash", None)
            entries.append(d)
        pay = calc.payday(h["id"], td)
        pay["open_items"] = [{"id": i["id"], "type": i["type"], "amount": i["amount"]} for i in pay["open_items"]]
        pay["unagreed_advances"] = [{"id": i["id"], "amount": i["amount"]} for i in pay["unagreed_advances"]]
        out["households"].append({"id": h["id"], "label": h["label"], "employer": emp["name"] if emp else None,
                                  "invite_code": h["invite_code"], "terms": dict(terms) if terms else None,
                                  "entries": entries[::-1], "payday": pay})
    return out


@app.get("/api/record/{key}")
def api_record(key: str):
    w = db.q("SELECT * FROM people WHERE record_key=? AND role='worker'", (key,), one=True)
    if not w:
        raise HTTPException(404, "not found")
    return record_data(w)


@app.get("/api/verify")
def api_verify():
    return db.verify_chain()


# ---------------- WhatsApp (Twilio) ----------------
@app.post("/webhook/twilio")
async def twilio_webhook(req: Request, bg: BackgroundTasks):
    form = await req.form()
    params = {k: str(v) for k, v in form.items()}
    if config.VALIDATE_TWILIO_SIGNATURE:
        url = config.PUBLIC_BASE_URL + "/webhook/twilio"
        if not twilio_client.valid_signature(url, params, req.headers.get("X-Twilio-Signature", "")):
            raise HTTPException(403, "bad signature")
    sid = params.get("MessageSid") or params.get("SmsMessageSid") or uuid.uuid4().hex
    if db.mark_processed(sid):
        bg.add_task(handle_whatsapp, params)
    # Reply immediately; the spoken answer is sent separately so slow speech processing never times out.
    return Response("<?xml version='1.0' encoding='UTF-8'?><Response></Response>", media_type="application/xml")


def handle_whatsapp(params):
    addr = params.get("From", "")
    body = (params.get("Body") or "").strip()
    name = (params.get("ProfileName") or "").strip()
    p = db.get_person(addr)
    if not p:
        role = "employer" if body.lower().startswith("link ") else "worker"
        pid = db.create_person(addr, role, name or ("Employer" if role == "employer" else "Worker"), "en" if role == "employer" else "hi")
        p = db.person_by_id(pid)
    n_media = int(params.get("NumMedia") or 0)
    if n_media and (params.get("MediaContentType0") or "").startswith("audio"):
        audio = twilio_client.download(params["MediaUrl0"])
        if not audio:
            delivery.reply_text(p["id"], *COULD_NOT_HEAR["hi"], speak=p["role"] != "employer")
            return
        ct = params.get("MediaContentType0") or "audio/ogg"
        ext = "ogg" if "ogg" in ct else ct.split("/")[-1][:4]
        process_audio(p["id"], audio, f"voice.{ext}", ct)
        return
    if not body:
        return
    db.add_message(p["id"], "in", body)
    process_text(p["id"], body)


# ---------------- admin (demo setup) ----------------
def _admin(token):
    if not token or token != config.ADMIN_TOKEN or config.ADMIN_TOKEN == "change-me":
        raise HTTPException(403, "admin token required (set ADMIN_TOKEN)")


@app.post("/api/admin/seed-whatsapp")
async def seed_whatsapp(req: Request):
    """Set up a WhatsApp demo pair: worker and employer numbers, both already joined to the Twilio sandbox."""
    b = await req.json()
    _admin(b.get("token"))
    wa = "whatsapp:" + b["worker_phone"].replace("whatsapp:", "").replace(" ", "")
    ea = "whatsapp:" + b["employer_phone"].replace("whatsapp:", "").replace(" ", "")
    lang = b.get("lang", "hi")
    for a in (wa, ea):
        old = db.get_person(a)
        if old:
            db.x("UPDATE people SET address=? WHERE id=?", (f"retired:{uuid.uuid4().hex}", old["id"]))
        db.x("DELETE FROM sessions WHERE address=?", (a,))
    eid = db.create_person(ea, "employer", b.get("employer_name", "Mrs. Sharma"), "en")
    wid = db.create_person(wa, "worker", b.get("worker_name", "Sunita"), lang)
    engine.seed_worker(wid, eid, lang)
    w = db.person_by_id(wid)
    return {"ok": True, "record_url": f"{config.PUBLIC_BASE_URL}/record/{w['record_key']}"}
