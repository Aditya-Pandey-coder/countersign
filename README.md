# Countersign

**Every rupee, confirmed by both sides.**

A voice-first pay record for India's cash-paid domestic workers. She speaks a WhatsApp voice note in Hindi or Marathi; Countersign reads it back, and only when she says *"भेजो"* (send) does her employer get a one-tap message: **1 Confirm** or **2 Different**. Payday totals are worked out by plain code from terms and entries **both sides confirmed**.

Built for the Wispr Flow × Scaler *Build for Bharat* hackathon, Round 2.

---

## The one core flow (what the prototype does end to end)

1. **Worker speaks:** "शर्मा मैडम ने आज पंद्रह सौ एडवांस दिया, हर महीने पांच सौ कटेगा"
2. **Speech-to-text (Sarvam)** → **understanding** (rules first, Gemini only if unsure) → **number guard** checks the amount
3. **Spoken read-back** in her language (Sarvam TTS): "शर्मा मैडम से ₹1,500 एडवांस, आज। हर महीने ₹500 कटेगा। सही है?"
4. **She says "हाँ भेजो"**: the entry is saved (hash-chained) and sent to the employer
5. **Employer taps 1 / 2** on WhatsApp → the worker hears the result in her language
6. **"शर्मा मैडम का हिसाब बताओ"** → spoken payday total from confirmed items only, plus "ask about these" items

Two doors, one engine:
- **WhatsApp** (Twilio sandbox): the real channel.
- **Web twin** (`/twin`): the same flow in a browser, side by side with the live shared record. Judges can try it instantly; it's also the backup if WhatsApp or venue Wi-Fi fails.

## Voice upgrades

- **Whole week in one voice note.** "इस हफ्ते शर्मा मैडम के यहाँ दो दिन छुट्टी ली, शर्मा मैडम ने पंद्रह सौ एडवांस दिया और कुलकर्णी दीदी ने दो सौ एक्स्ट्रा काम के दिए" becomes 3 entries with one numbered read-back. Fix one by voice ("दूसरी गलत है, बारह सौ") or drop it ("तीसरी हटाओ"). The employer confirms them one by one.
- **Messy speech.** "Sharma aunty ne kal dedh hazaar diye the, agle mahine se paanch sau kaat lena", "1.5k", "नहीं गई", Marathi "पगारातून दोनशे कापले"... With a Gemini key the AI proposes the structure, and **every amount must pass the rule-based number guard**. Without a key, rules alone pass all 28 cases in `tests/test_messy_speech.py`.
- **Ask anything.** "मेरा एडवांस कितना बाकी है?", "इस महीने कितनी छुट्टी ली?" are answered from **her confirmed record**: the AI may only use numbers that exist in it (otherwise plain code answers instead). General questions ("घरेलू कामगार को हफ़्ते में छुट्टी का हक़ है क्या?") get a short answer checked with **Gemini + Google Search**, with sources, and a line that a local domestic workers' union can help with her case. Without a key she gets an honest "I can't answer that yet".
- **Help by voice.** "तुम क्या कर सकती हो?" explains everything in her language.
- **English / हिंदी screens.** Every page has a Screen toggle (EN / हिंदी), separate from the worker's spoken language (हिंदी / मराठी).
- **Self-serve WhatsApp.** Any phone that joins the sandbox gets a welcome plus a link to its shared record. On that page, "Link employer on this page" plays the employer (Twilio's trial allows one phone).
- **Add a new home by voice.** "नया घर जोड़ना है" starts a guided conversation (name → monthly pay → days off → cut per extra day). If she mentions a home that isn't in her list ("वर्मा आंटी ने 500 दिए"), it says so, adds the home, then continues with her entry.
- **Corrections any time.** During the read-back ("दूसरी गलत है, बारह सौ") or after saving ("गलत हो गया, बारह सौ था"): the old entry is marked *Corrected*, and the new one goes to the employer again. "दूसरी हटा दो" withdraws one. "रहने दो" cancels.
- **Real-life money events:** cash returned to the employer (लौटाए / वापस दिए / परत दिले, which reduces this month's advance cut), festival bonus, half-day leave, "पिछले महीने", and pay raises ("अगले महीने से 3500 देंगी" becomes new terms the employer confirms).
- **Reply timer.** Each spoken reply shows "⏱ replied in X s" (from her message arriving to the voice reply being ready).

## Architecture

```
Worker (WhatsApp voice / web mic) ──► Twilio / web API ──► FastAPI
                                                       │
         ┌──────────────── engine.py (countersign loop, state machine) ───────────────┐
         │  speech.py: Sarvam STT + TTS, ffmpeg → OGG/Opus voice notes                 │
         │  nlu.py: rules first → Gemini (JSON schema) only when unsure                 │
         │  numbers.py: deterministic Indian-number guard (पंद्रह सौ, डेढ़ हज़ार, पंधराशे) │
         │  calc.py: payday from CONFIRMED terms + entries only (never the AI)          │
         │  db.py: SQLite, append-only entries, SHA-256 hash chain, event log           │
         └────────────────────────────────────────────────────────────────────────────┘
Employer (WhatsApp text: 1 / 2 <amount> / "paid 2500 salary") ◄── delivery.py
```

- The WhatsApp webhook answers Twilio **immediately** and sends the spoken reply separately, so slow speech processing never hits Twilio's 15-second timeout.
- Duplicate webhook deliveries are ignored (MessageSid de-duplication).
- Without keys the app still runs: rules-only understanding, browser speech in the web twin, WhatsApp off.

## Run locally (10 minutes)

```bash
git clone https://github.com/<you>/countersign.git && cd countersign
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env          # then fill in the keys (see below)
brew install ffmpeg           # Mac. Linux: sudo apt install ffmpeg
python scripts/check_keys.py  # tells you exactly what's missing
uvicorn app.main:app --reload --port 8000
```
Open http://localhost:8000/twin (Chrome, allow the microphone).

Run tests: `python -m pytest -q` (65 tests, including 19 unscripted real-life conversations in `tests/test_conversations.py`; earlier count was 46 tests: end-to-end flows, 28 messy-speech cases, question answering incl. a wrong-number AI answer being rejected; no keys needed).

### Keys
| Key | Where |
|---|---|
| `SARVAM_API_KEY` | dashboard.sarvam.ai → API keys |
| `GEMINI_API_KEY` | aistudio.google.com → Get API key. If `check_keys.py` says the model failed, set `GEMINI_MODEL` to one it lists. |
| `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN` | console.twilio.com home page |
| `TWILIO_WHATSAPP_FROM`, `TWILIO_SANDBOX_JOIN` | Twilio Console → Messaging → Try it out → Send a WhatsApp message |
| `PUBLIC_BASE_URL` | your ngrok or Render https URL |
| `ADMIN_TOKEN` | any long random string |

## WhatsApp setup (Twilio sandbox)

**If WhatsApp replies "standard auto-reply… configure a custom webhook":** Twilio can't reach your server yet. Your server needs a public https address (ngrok or Render), and that address must be pasted into the sandbox's "When a message comes in" box (see below).


1. Twilio Console → Messaging → Try it out → **Send a WhatsApp message**. From both demo phones, send the `join <words>` code to the sandbox number.
2. Expose your server: deploy to Render (below) or run `ngrok http 8000` and put the https URL in `PUBLIC_BASE_URL`.
3. Sandbox settings → **When a message comes in**: `https://<PUBLIC_BASE_URL>/webhook/twilio`, method **POST**. Save.
4. From the worker phone, send "नमस्ते" (or a voice note). Follow the spoken instructions.

**Fast demo setup.** Twilio's trial connects **one phone at a time**, so by default the worker uses real WhatsApp and the employer uses the browser panel on the record page (same engine, same records):
```bash
curl -X POST $PUBLIC_BASE_URL/api/admin/seed-whatsapp -H 'content-type: application/json' \
  -d '{"token":"<ADMIN_TOKEN>","worker_phone":"+91XXXXXXXXXX","lang":"hi"}'
```
It returns a `record_url`: open it on the laptop. Left side: the shared record. Right side: the employer's one-tap panel.
(With a paid Twilio number you can add `"employer_phone":"+91YYYYYYYYYY"` to put the employer on WhatsApp too.)

Replies are voice notes only by default, which halves Twilio trial usage (100 free messages). Set `WA_TEXT_WITH_VOICE=true` to also send the text.

Sandbox notes: only numbers that joined can receive messages; voice notes and free-form replies work inside the 24-hour window after the user's last message. If a phone stops receiving, send any message (or the join code) again.

## Deploy to Render (live link)

1. Push this repo to GitHub.
2. Render → New → **Blueprint** → pick the repo (uses `render.yaml` and the Dockerfile, which includes ffmpeg).
3. Fill in the env vars; set `PUBLIC_BASE_URL` to the Render URL (e.g. `https://countersign.onrender.com`), then redeploy.
4. Point the Twilio sandbox webhook to `https://countersign.onrender.com/webhook/twilio`.
5. **Free plan sleeps after 15 min idle and its disk is temporary.** Before judging, add a free UptimeRobot monitor on `/healthz` every 5 minutes, then run the seed command again.

## Project structure

```
app/main.py          routes: pages, web twin API, Twilio webhook, admin seed
app/engine.py        the countersign loop (worker + employer state machines)
app/nlu.py           rules + Gemini understanding
app/numbers.py       Indian number guard (Hindi, Marathi, Hinglish)
app/speech.py        Sarvam STT/TTS + ffmpeg
app/calc.py          payday maths (confirmed only)
app/db.py            SQLite + hash chain
app/i18n.py          Hindi / Marathi / English sentences
app/delivery.py      sends to WhatsApp or stores for the web twin
static/              landing, web twin, live record page
tests/test_flow.py   end-to-end tests
scripts/check_keys.py  verifies every external key with a real call
```

## Honest limits

- "Confirmed" means confirmed from the employer's registered phone number. It is **not legal proof** and does not identify a person.
- The hash chain shows whether stored records were altered later; it does not prove what happened in the real world.
- Nothing is paid or deducted through Countersign. Nothing is sent to an employer unless the worker says so.
- Prototype: demo data only, Hindi/Marathi/English, Twilio sandbox, SQLite.

## Next (not in this prototype)

Phone-call (IVR) channel for basic phones, PIN-protected statements, more languages, WhatsApp Business API with approved templates, field validation with domestic workers' unions.
