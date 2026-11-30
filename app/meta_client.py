"""Meta WhatsApp Cloud API client (free test number, up to 5 recipients). No SDK needed."""
import logging

import httpx

from . import config

log = logging.getLogger("countersign.meta")


def _base():
    return f"https://graph.facebook.com/{config.META_GRAPH_VERSION}"


def _auth():
    return {"Authorization": f"Bearer {config.META_WA_TOKEN}"}


def enabled():
    return bool(config.META_WA_TOKEN and config.META_WA_PHONE_ID)


def _post_message(payload):
    if not enabled():
        log.info("[meta disabled] %s", payload)
        return None
    try:
        with httpx.Client(timeout=20) as c:
            r = c.post(f"{_base()}/{config.META_WA_PHONE_ID}/messages", headers=_auth(),
                       json={"messaging_product": "whatsapp", "recipient_type": "individual", **payload})
            if r.status_code >= 400:
                log.warning("Meta send %s: %s", r.status_code, r.text[:400])
                return None
            return (r.json().get("messages") or [{}])[0].get("id")
    except Exception as e:
        log.warning("Meta send failed: %s", e)
        return None


def send_text(to_digits, body):
    return _post_message({"to": to_digits, "type": "text", "text": {"preview_url": True, "body": body[:4000]}})


def upload_audio(ogg_bytes):
    if not enabled():
        return None
    try:
        with httpx.Client(timeout=30) as c:
            r = c.post(f"{_base()}/{config.META_WA_PHONE_ID}/media", headers=_auth(),
                       data={"messaging_product": "whatsapp", "type": "audio/ogg"},
                       files={"file": ("reply.ogg", ogg_bytes, "audio/ogg")})
            if r.status_code >= 400:
                log.warning("Meta media upload %s: %s", r.status_code, r.text[:400])
                return None
            return r.json().get("id")
    except Exception as e:
        log.warning("Meta media upload failed: %s", e)
        return None


def send_audio(to_digits, ogg_bytes):
    media_id = upload_audio(ogg_bytes)
    if not media_id:
        return None
    return _post_message({"to": to_digits, "type": "audio", "audio": {"id": media_id}})


def download_media(media_id):
    """Two steps: ask Graph for the media URL, then fetch it with the same token."""
    try:
        with httpx.Client(timeout=30, follow_redirects=True) as c:
            r = c.get(f"{_base()}/{media_id}", headers=_auth())
            r.raise_for_status()
            j = r.json()
            r2 = c.get(j["url"], headers=_auth())
            r2.raise_for_status()
            return r2.content, j.get("mime_type") or "audio/ogg"
    except Exception as e:
        log.warning("Meta media download failed: %s", e)
        return None, None
