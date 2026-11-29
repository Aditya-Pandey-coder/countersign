"""Sarvam speech-to-text and text-to-speech, plus audio conversion with ffmpeg."""
import base64
import hashlib
import logging
import shutil
import subprocess
import uuid

import httpx

from . import config

log = logging.getLogger("countersign.speech")
STT_URL = "https://api.sarvam.ai/speech-to-text"
TTS_URL = "https://api.sarvam.ai/text-to-speech"


def sha256(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def transcribe(audio: bytes, filename="audio.ogg", content_type="audio/ogg", language_code="unknown"):
    """Returns (transcript, language_code) or (None, None)."""
    if not config.SARVAM_API_KEY:
        return None, None
    data = {"mode": "transcribe", "language_code": language_code or "unknown"}
    if config.SARVAM_STT_MODEL:
        data["model"] = config.SARVAM_STT_MODEL
    try:
        with httpx.Client(timeout=30) as c:
            r = c.post(STT_URL, headers={"api-subscription-key": config.SARVAM_API_KEY},
                       data=data, files={"file": (filename, audio, content_type or "application/octet-stream")})
            if r.status_code >= 400:
                log.warning("Sarvam STT %s: %s", r.status_code, r.text[:300])
                # retry once as 16 kHz WAV, which Sarvam handles best
                wav = to_wav16k(audio)
                if wav:
                    r = c.post(STT_URL, headers={"api-subscription-key": config.SARVAM_API_KEY},
                               data=data, files={"file": ("audio.wav", wav, "audio/wav")})
            r.raise_for_status()
            j = r.json()
            return (j.get("transcript") or "").strip(), j.get("language_code")
    except Exception as e:
        log.warning("Sarvam STT failed: %s", e)
        return None, None


def synthesize(text: str, lang: str):
    """Returns WAV bytes or None."""
    if not config.SARVAM_API_KEY or not text:
        return None
    code = {"hi": "hi-IN", "mr": "mr-IN", "en": "en-IN"}.get(lang, "hi-IN")
    body = {"text": text[:2400], "language_code": code, "model": config.SARVAM_TTS_MODEL,
            "speaker": config.SARVAM_TTS_SPEAKER, "pace": 0.95, "speech_sample_rate": 24000, "output_audio_codec": "wav"}
    try:
        with httpx.Client(timeout=30) as c:
            r = c.post(TTS_URL, headers={"api-subscription-key": config.SARVAM_API_KEY}, json=body)
            if r.status_code == 400 and "speaker" in r.text.lower():
                body.pop("speaker")  # fall back to the model's default voice
                r = c.post(TTS_URL, headers={"api-subscription-key": config.SARVAM_API_KEY}, json=body)
            r.raise_for_status()
            audios = r.json().get("audios") or []
            if not audios:
                return None
            return base64.b64decode(audios[0])
    except Exception as e:
        log.warning("Sarvam TTS failed: %s", e)
        return None


def _ffmpeg(inp: bytes, args):
    if not shutil.which("ffmpeg"):
        return None
    try:
        p = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", "pipe:0", *args, "pipe:1"],
                           input=inp, capture_output=True, timeout=30)
        return p.stdout if p.returncode == 0 and p.stdout else None
    except Exception as e:
        log.warning("ffmpeg failed: %s", e)
        return None


def to_wav16k(audio: bytes):
    return _ffmpeg(audio, ["-ac", "1", "-ar", "16000", "-f", "wav"])


def to_ogg_opus(wav: bytes):
    # WhatsApp plays OGG/Opus natively as a voice note
    return _ffmpeg(wav, ["-ac", "1", "-c:a", "libopus", "-b:a", "32k", "-ar", "48000", "-f", "ogg"])


def save_media(data: bytes, ext: str) -> str:
    name = f"{uuid.uuid4().hex}.{ext}"
    (config.MEDIA_DIR / name).write_bytes(data)
    return f"/media/{name}"


def tts_prepare(text):
    """'₹1,500' -> '1500 रुपये' so the voice says the amount naturally; drop markdown stars."""
    import re
    text = re.sub(r"₹\s?([\d,]+)", lambda m: m.group(1).replace(",", "") + " रुपये", text)
    return text.replace("*", "")


def speak(text, lang):
    """Synthesize once; returns dict with relative URLs {'wav': ..., 'ogg': ...} or {}."""
    wav = synthesize(tts_prepare(text), lang)
    if not wav:
        return {}
    out = {"wav": save_media(wav, "wav")}
    ogg = to_ogg_opus(wav)
    if ogg:
        out["ogg"] = save_media(ogg, "ogg")
    return out
