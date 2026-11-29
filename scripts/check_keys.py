"""Run this once after filling in .env:  python scripts/check_keys.py

Checks each external service with a tiny real request and tells you exactly what to fix.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import httpx  # noqa: E402

from app import config, speech  # noqa: E402

ok = True


def show(name, good, msg):
    global ok
    ok &= good
    print(f"{'✅' if good else '❌'} {name}: {msg}")


# Sarvam TTS + STT round trip
if config.SARVAM_API_KEY:
    wav = speech.synthesize("शर्मा मैडम ने पंद्रह सौ एडवांस दिया", "hi")
    show("Sarvam text-to-speech", bool(wav), f"{len(wav)} bytes of audio" if wav else "failed, check the key and SARVAM_TTS_SPEAKER")
    if wav:
        ogg = speech.to_ogg_opus(wav)
        show("ffmpeg (WhatsApp voice notes)", bool(ogg), "OGG/Opus conversion works" if ogg else "install ffmpeg (brew install ffmpeg / apt install ffmpeg)")
        txt, lang = speech.transcribe(wav, "test.wav", "audio/wav", "unknown")
        show("Sarvam speech-to-text", bool(txt), f"heard: {txt!r} ({lang})" if txt else "failed, check the key or SARVAM_STT_MODEL")
else:
    show("Sarvam", False, "SARVAM_API_KEY missing (browser demo will fall back to Chrome speech)")

# Gemini
if config.GEMINI_API_KEY:
    from app import nlu
    res = nlu.llm_parse("शर्मा मैडम ने पंद्रह सौ एडवांस दिया", [], __import__("datetime").date.today())
    if res:
        show("Gemini", True, f"model {config.GEMINI_MODEL} → {res}")
    else:
        try:
            r = httpx.get("https://generativelanguage.googleapis.com/v1beta/models", headers={"x-goog-api-key": config.GEMINI_API_KEY}, timeout=15)
            names = [m["name"].split("/")[-1] for m in r.json().get("models", []) if "flash" in m["name"] and "generateContent" in m.get("supportedGenerationMethods", [])]
            show("Gemini", False, f"model '{config.GEMINI_MODEL}' failed. Set GEMINI_MODEL in .env to one of: {', '.join(names[:8]) or 'see AI Studio'}")
        except Exception as e:
            show("Gemini", False, f"key check failed: {e}")
else:
    show("Gemini", False, "GEMINI_API_KEY missing (rules-only understanding still works)")

# Twilio
if config.TWILIO_ACCOUNT_SID and config.TWILIO_AUTH_TOKEN:
    r = httpx.get(f"https://api.twilio.com/2010-04-01/Accounts/{config.TWILIO_ACCOUNT_SID}.json",
                  auth=(config.TWILIO_ACCOUNT_SID, config.TWILIO_AUTH_TOKEN), timeout=15)
    show("Twilio", r.status_code == 200, "credentials OK" if r.status_code == 200 else f"HTTP {r.status_code}: check SID/token")
else:
    show("Twilio", False, "TWILIO_ACCOUNT_SID / TWILIO_AUTH_TOKEN missing (WhatsApp disabled; web twin still works)")

show("Public URL", not config.PUBLIC_BASE_URL.startswith("http://localhost"),
     config.PUBLIC_BASE_URL + ("  (WhatsApp needs a public https URL: ngrok or Render)" if config.PUBLIC_BASE_URL.startswith("http://localhost") else ""))
print("\nAll good!" if ok else "\nFix the ❌ items above, then run again.")
