"""SQLite storage. Entries are append-only and hash-chained; status changes go to events_log."""
import hashlib
import json
import sqlite3
import threading
from datetime import datetime, timezone

from . import config

_lock = threading.RLock()
_conn = None

SCHEMA = """
CREATE TABLE IF NOT EXISTS people(
  id INTEGER PRIMARY KEY, address TEXT UNIQUE, role TEXT, name TEXT, language TEXT DEFAULT 'hi',
  record_key TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS households(
  id INTEGER PRIMARY KEY, worker_id INTEGER, employer_id INTEGER, label TEXT, aliases TEXT,
  invite_code TEXT UNIQUE, created_at TEXT);
CREATE TABLE IF NOT EXISTS terms(
  id INTEGER PRIMARY KEY, household_id INTEGER, monthly_pay INTEGER, paid_leave_days INTEGER,
  extra_leave_deduction INTEGER, work TEXT, status TEXT, created_by TEXT, counter_note TEXT,
  created_at TEXT, decided_at TEXT);
CREATE TABLE IF NOT EXISTS entries(
  id INTEGER PRIMARY KEY, household_id INTEGER, created_by TEXT, type TEXT, amount INTEGER,
  leave_days REAL, event_date TEXT, repay_per_month INTEGER, transcript TEXT, language TEXT,
  audio_sha256 TEXT, status TEXT, counter_amount INTEGER, counter_note TEXT, supersedes_id INTEGER,
  created_at TEXT, decided_at TEXT, prev_hash TEXT, entry_hash TEXT);
CREATE TABLE IF NOT EXISTS events_log(
  id INTEGER PRIMARY KEY, entry_id INTEGER, terms_id INTEGER, action TEXT, actor TEXT, detail TEXT, at TEXT);
CREATE TABLE IF NOT EXISTS sessions(address TEXT PRIMARY KEY, state TEXT);
CREATE TABLE IF NOT EXISTS messages(
  id INTEGER PRIMARY KEY, person_id INTEGER, direction TEXT, text TEXT, text_en TEXT,
  audio_url TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS processed(sid TEXT PRIMARY KEY, at TEXT);
"""


def now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def conn():
    global _conn
    with _lock:
        if _conn is None:
            config.DATA_DIR.mkdir(parents=True, exist_ok=True)
            config.MEDIA_DIR.mkdir(parents=True, exist_ok=True)
            _conn = sqlite3.connect(str(config.DB_PATH), check_same_thread=False)
            _conn.row_factory = sqlite3.Row
            _conn.executescript(SCHEMA)
            try:
                _conn.execute("ALTER TABLE messages ADD COLUMN latency_ms INTEGER")
            except sqlite3.OperationalError:
                pass  # column already there
            _conn.commit()
        return _conn


def q(sql, args=(), one=False):
    with _lock:
        cur = conn().execute(sql, args)
        rows = cur.fetchall()
        return (rows[0] if rows else None) if one else rows


def x(sql, args=()):
    with _lock:
        cur = conn().execute(sql, args)
        conn().commit()
        return cur.lastrowid


# ---------- people / households ----------
def get_person(address):
    return q("SELECT * FROM people WHERE address=?", (address,), one=True)


def person_by_id(pid):
    return q("SELECT * FROM people WHERE id=?", (pid,), one=True)


def create_person(address, role, name, language="hi"):
    import secrets
    return x("INSERT INTO people(address,role,name,language,record_key,created_at) VALUES(?,?,?,?,?,?)",
             (address, role, name, language, secrets.token_urlsafe(8), now_iso()))


def set_language(pid, lang):
    x("UPDATE people SET language=? WHERE id=?", (lang, pid))


def households_for_worker(wid):
    return q("SELECT * FROM households WHERE worker_id=? ORDER BY id", (wid,))


def household(hid):
    return q("SELECT * FROM households WHERE id=?", (hid,), one=True)


def create_household(wid, label, aliases):
    import secrets, string
    code = "".join(secrets.choice(string.ascii_uppercase[:20] + "23456789") for _ in range(5))
    return x("INSERT INTO households(worker_id,label,aliases,invite_code,created_at) VALUES(?,?,?,?,?)",
             (wid, label, json.dumps(aliases, ensure_ascii=False), code, now_iso()))


def link_employer(hid, eid):
    x("UPDATE households SET employer_id=? WHERE id=?", (eid, hid))


# ---------- terms ----------
def current_terms(hid):
    """Latest terms version (any status)."""
    return q("SELECT * FROM terms WHERE household_id=? ORDER BY id DESC LIMIT 1", (hid,), one=True)


def confirmed_terms(hid):
    return q("SELECT * FROM terms WHERE household_id=? AND status='CONFIRMED' ORDER BY id DESC LIMIT 1", (hid,), one=True)


def add_terms(hid, pay, leave, ded, work, status, created_by):
    tid = x("INSERT INTO terms(household_id,monthly_pay,paid_leave_days,extra_leave_deduction,work,status,created_by,created_at)"
            " VALUES(?,?,?,?,?,?,?,?)", (hid, pay, leave, ded, work, status, created_by, now_iso()))
    log(None, tid, "created:" + status, created_by)
    return tid


def set_terms_status(tid, status, actor, note=None):
    x("UPDATE terms SET status=?, counter_note=COALESCE(?,counter_note), decided_at=? WHERE id=?",
      (status, note, now_iso(), tid))
    log(None, tid, status, actor, note)


# ---------- entries (hash chained) ----------
HASH_FIELDS = ("household_id", "created_by", "type", "amount", "leave_days", "event_date",
               "repay_per_month", "transcript", "audio_sha256", "supersedes_id", "created_at")


def _norm(v):
    if isinstance(v, float) and v.is_integer():
        return int(v)
    return v


def _canon(d):
    return json.dumps({k: _norm(d.get(k)) for k in HASH_FIELDS}, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def add_entry(**f):
    with _lock:
        last = q("SELECT entry_hash FROM entries ORDER BY id DESC LIMIT 1", one=True)
        prev = last["entry_hash"] if last else "GENESIS"
        f.setdefault("created_at", now_iso())
        for k in HASH_FIELDS:
            f.setdefault(k, None)
        h = hashlib.sha256((prev + "|" + _canon(f)).encode()).hexdigest()
        cols = list(HASH_FIELDS) + ["language", "status", "prev_hash", "entry_hash"]
        vals = [f.get(k) for k in HASH_FIELDS] + [f.get("language"), f.get("status", "NOTED"), prev, h]
        eid = x(f"INSERT INTO entries({','.join(cols)}) VALUES({','.join('?' * len(cols))})", vals)
        log(eid, None, "created:" + f.get("status", "NOTED"), f.get("created_by"))
        return eid


def entry(eid):
    return q("SELECT * FROM entries WHERE id=?", (eid,), one=True)


def set_entry_status(eid, status, actor, counter_amount=None, note=None):
    x("UPDATE entries SET status=?, counter_amount=COALESCE(?,counter_amount), counter_note=COALESCE(?,counter_note),"
      " decided_at=? WHERE id=?", (status, counter_amount, note, now_iso(), eid))
    log(eid, None, status, actor, json.dumps({"counter_amount": counter_amount, "note": note}, ensure_ascii=False))


def entries_for_household(hid):
    return q("SELECT * FROM entries WHERE household_id=? ORDER BY id", (hid,))


def verify_chain():
    rows = q("SELECT * FROM entries ORDER BY id")
    prev = "GENESIS"
    for r in rows:
        d = dict(r)
        if d["prev_hash"] != prev:
            return {"ok": False, "broken_at": d["id"], "count": len(rows)}
        h = hashlib.sha256((prev + "|" + _canon(d)).encode()).hexdigest()
        if h != d["entry_hash"]:
            return {"ok": False, "broken_at": d["id"], "count": len(rows)}
        prev = h
    return {"ok": True, "count": len(rows), "head": prev[:16]}


def log(eid, tid, action, actor, detail=None):
    x("INSERT INTO events_log(entry_id,terms_id,action,actor,detail,at) VALUES(?,?,?,?,?,?)",
      (eid, tid, action, actor, detail, now_iso()))


# ---------- sessions / messages ----------
def get_state(address):
    r = q("SELECT state FROM sessions WHERE address=?", (address,), one=True)
    return json.loads(r["state"]) if r else {"state": "idle", "queue": []}


def save_state(address, st):
    x("INSERT INTO sessions(address,state) VALUES(?,?) ON CONFLICT(address) DO UPDATE SET state=excluded.state",
      (address, json.dumps(st, ensure_ascii=False)))


def add_message(pid, direction, text, text_en=None, audio_url=None, latency_ms=None):
    return x("INSERT INTO messages(person_id,direction,text,text_en,audio_url,created_at,latency_ms) VALUES(?,?,?,?,?,?,?)",
             (pid, direction, text, text_en, audio_url, now_iso(), latency_ms))


def set_message_audio(mid, url):
    x("UPDATE messages SET audio_url=? WHERE id=?", (url, mid))


def messages_for(pids, after=0):
    if not pids:
        return []
    qs = ",".join("?" * len(pids))
    return q(f"SELECT * FROM messages WHERE person_id IN ({qs}) AND id>? ORDER BY id", (*pids, after))


def mark_processed(sid):
    """True if this Twilio message SID is new (Twilio may retry webhooks)."""
    try:
        x("INSERT INTO processed(sid,at) VALUES(?,?)", (sid, now_iso()))
        return True
    except sqlite3.IntegrityError:
        return False
