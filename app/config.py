import os
from pathlib import Path


def _bool(name, default=False):
    v = os.getenv(name)
    if v is None:
        return default
    return v.strip().lower() in ("1", "true", "yes", "on")


def _load_dotenv():
    p = Path(__file__).resolve().parent.parent / ".env"
    if p.exists():
        for line in p.read_text().splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


_load_dotenv()

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.getenv("DATA_DIR", BASE_DIR / "data"))
MEDIA_DIR = DATA_DIR / "media"
DB_PATH = Path(os.getenv("DB_PATH", DATA_DIR / "countersign.db"))

SARVAM_API_KEY = os.getenv("SARVAM_API_KEY", "")
SARVAM_STT_MODEL = os.getenv("SARVAM_STT_MODEL", "")          # empty = Sarvam's default model
SARVAM_TTS_MODEL = os.getenv("SARVAM_TTS_MODEL", "bulbul:v3")
SARVAM_TTS_SPEAKER = os.getenv("SARVAM_TTS_SPEAKER", "priya")

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")

TWILIO_ACCOUNT_SID = os.getenv("TWILIO_ACCOUNT_SID", "")
TWILIO_AUTH_TOKEN = os.getenv("TWILIO_AUTH_TOKEN", "")
TWILIO_WHATSAPP_FROM = os.getenv("TWILIO_WHATSAPP_FROM", "whatsapp:+14155238886")
TWILIO_SANDBOX_JOIN = os.getenv("TWILIO_SANDBOX_JOIN", "")      # e.g. "join example-word"
VALIDATE_TWILIO_SIGNATURE = _bool("VALIDATE_TWILIO_SIGNATURE", False)
# Send the written text too after a voice note? Off by default: halves Twilio trial usage (100 free messages).
WA_TEXT_WITH_VOICE = _bool("WA_TEXT_WITH_VOICE", False)

# Meta WhatsApp Cloud API (free test number; works for up to 5 recipient phones)
META_WA_TOKEN = os.getenv("META_WA_TOKEN", "")
META_WA_PHONE_ID = os.getenv("META_WA_PHONE_ID", "")
META_VERIFY_TOKEN = os.getenv("META_VERIFY_TOKEN", "countersign-verify")
META_GRAPH_VERSION = os.getenv("META_GRAPH_VERSION", "v23.0")
META_DISPLAY_NUMBER = os.getenv("META_DISPLAY_NUMBER", "")      # e.g. +1 555 123 4567, shown in invites

PUBLIC_BASE_URL = os.getenv("PUBLIC_BASE_URL", "http://localhost:8000").rstrip("/")
ADMIN_TOKEN = os.getenv("ADMIN_TOKEN", "change-me")
TIMEZONE = os.getenv("TIMEZONE", "Asia/Kolkata")
UNANSWERED_HOURS = int(os.getenv("UNANSWERED_HOURS", "72"))


def features():
    return {
        "server_stt": bool(SARVAM_API_KEY),
        "server_tts": bool(SARVAM_API_KEY),
        "llm": bool(GEMINI_API_KEY),
        "whatsapp": bool((TWILIO_ACCOUNT_SID and TWILIO_AUTH_TOKEN) or (META_WA_TOKEN and META_WA_PHONE_ID)),
        "meta": bool(META_WA_TOKEN and META_WA_PHONE_ID),
    }
