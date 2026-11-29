"""Minimal Twilio WhatsApp client over REST (no SDK needed)."""
import base64
import hashlib
import hmac
import logging

import httpx

from . import config

log = logging.getLogger("countersign.twilio")


def send(to: str, body: str = None, media_url: str = None):
    if not (config.TWILIO_ACCOUNT_SID and config.TWILIO_AUTH_TOKEN):
        log.info("[twilio disabled] to=%s body=%s media=%s", to, body, media_url)
        return None
    url = f"https://api.twilio.com/2010-04-01/Accounts/{config.TWILIO_ACCOUNT_SID}/Messages.json"
    data = {"From": config.TWILIO_WHATSAPP_FROM, "To": to}
    if body:
        data["Body"] = body
    if media_url:
        data["MediaUrl"] = media_url
    try:
        with httpx.Client(timeout=20) as c:
            r = c.post(url, data=data, auth=(config.TWILIO_ACCOUNT_SID, config.TWILIO_AUTH_TOKEN))
            if r.status_code >= 400:
                log.warning("Twilio send %s: %s", r.status_code, r.text[:300])
                return None
            return r.json().get("sid")
    except Exception as e:
        log.warning("Twilio send failed: %s", e)
        return None


def download(url: str):
    """Twilio media URLs need HTTP basic auth and redirect to storage."""
    try:
        with httpx.Client(timeout=30, follow_redirects=True) as c:
            r = c.get(url, auth=(config.TWILIO_ACCOUNT_SID, config.TWILIO_AUTH_TOKEN))
            r.raise_for_status()
            return r.content
    except Exception as e:
        log.warning("Twilio media download failed: %s", e)
        return None


def valid_signature(url: str, params: dict, signature: str) -> bool:
    if not config.TWILIO_AUTH_TOKEN or not signature:
        return False
    s = url + "".join(k + params[k] for k in sorted(params))
    mac = hmac.new(config.TWILIO_AUTH_TOKEN.encode(), s.encode(), hashlib.sha1).digest()
    return hmac.compare_digest(base64.b64encode(mac).decode(), signature)
