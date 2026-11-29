"""Sends engine output to the right channel: WhatsApp (Twilio) or the web twin (stored for polling)."""
import logging
import threading

from . import config, db, speech, twilio_client

log = logging.getLogger("countersign.delivery")
_busy = {}
_busy_lock = threading.Lock()


def set_busy(pid, on):
    with _busy_lock:
        if on:
            _busy[pid] = _busy.get(pid, 0) + 1
        else:
            _busy[pid] = max(0, _busy.get(pid, 0) - 1)


def is_busy(pid):
    return _busy.get(pid, 0) > 0


def deliver(outs):
    for o in outs:
        p = db.person_by_id(o.person_id)
        if not p:
            continue
        urls = speech.speak(o.text, p["language"]) if o.speak else {}
        db.add_message(p["id"], "out", o.text, o.text_en if o.speak else None, urls.get("wav"))
        if p["address"].startswith("whatsapp:"):
            voice_sent = False
            if urls.get("ogg"):
                voice_sent = bool(twilio_client.send(p["address"], media_url=config.PUBLIC_BASE_URL + urls["ogg"]))
            if voice_sent and not config.WA_TEXT_WITH_VOICE:
                continue  # voice-only: the worker hears it; the record page shows the text
            body = o.text
            if o.speak and o.text_en:
                body += f"\n\n_{o.text_en}_"
            twilio_client.send(p["address"], body=body)


def reply_text(pid, native, en=None, speak=True):
    from .engine import Out
    deliver([Out(pid, native, en, speak)])
