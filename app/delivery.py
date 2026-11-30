"""Sends engine output to the right channel: WhatsApp (Twilio) or the web twin (stored for polling)."""
import logging
import threading
import time

from . import config, db, meta_client, speech, twilio_client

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


def deliver(outs, t0=None, origin_id=None):
    """t0/origin_id: when the triggering message arrived and who sent it, to time the first reply to that person."""
    timed = False
    for o in outs:
        p = db.person_by_id(o.person_id)
        if not p:
            continue
        urls = speech.speak(o.text, p["language"]) if o.speak else {}
        lat = None
        if t0 and not timed and o.person_id == origin_id:
            lat, timed = int((time.monotonic() - t0) * 1000), True
            log.info("reply latency %d ms", lat)
        db.add_message(p["id"], "out", o.text, o.text_en if o.speak else None, urls.get("wav"), lat)
        if p["address"].startswith("wa:"):            # Meta WhatsApp Cloud API
            to = p["address"][3:]
            voice_sent = False
            if urls.get("ogg"):
                ogg = (config.MEDIA_DIR / urls["ogg"].rsplit("/", 1)[-1]).read_bytes()
                voice_sent = bool(meta_client.send_audio(to, ogg))
            if voice_sent and not config.WA_TEXT_WITH_VOICE:
                continue
            body = o.text
            if o.speak and o.text_en:
                body += f"\n\n_{o.text_en}_"
            meta_client.send_text(to, body)
        elif p["address"].startswith("whatsapp:"):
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
