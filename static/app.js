// Shared helpers: record rendering, chat rendering, voice capture.
const $ = (s, r = document) => r.querySelector(s);
const esc = s => (s ?? "").toString().replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const rupee = n => n == null ? "?" : "₹" + Number(n).toLocaleString("en-IN");
const STATUS = { CONFIRMED: "Confirmed", DIFFERENT: "Different", SENT: "Waiting for employer", NOTED: "Her note", UNANSWERED: "No reply (her note)", SUPERSEDED: "Corrected" };
const TYPE = { advance: "Advance", leave: "Leave", extra_work: "Extra work", deduction: "Deduction", salary_paid: "Salary paid" };
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const hhmm = iso => { try { return new Date(iso).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }); } catch { return ""; } };

const seenEntries = new Map();
function renderRecord(el, rec) {
  if (!rec) return;
  const ch = rec.chain || {};
  let h = `<div class="rh"><h2>Shared record · ${esc(rec.worker.name)}</h2>
    <span class="chip ${ch.ok ? "c-CONFIRMED" : "c-DIFFERENT"}" title="Each entry is hash-chained to the one before. This shows stored records weren't altered later; it is not legal proof.">
    ${ch.ok ? "✓ Tamper check passed" : "✗ Tamper check failed"} · ${ch.count ?? 0} entries</span></div>
    <div class="legend">${["CONFIRMED", "DIFFERENT", "SENT", "NOTED"].map(s => `<span class="chip c-${s}">${STATUS[s]}</span>`).join("")}</div>`;
  for (const hh of rec.households) {
    const t = hh.terms, p = hh.payday;
    const mname = MONTHS[(p.month?.[1] ?? 1) - 1];
    h += `<div class="hh"><h3>${esc(hh.label)} ${hh.employer ? `<span class="chip c-CONFIRMED">linked · ${esc(hh.employer)}</span>` : `<span class="chip c-NOTED">employer not linked</span>`}</h3>`;
    if (t) h += `<div class="meta">Terms: ${t.work ? esc(t.work) + " · " : ""}${rupee(t.monthly_pay)}/month · ${t.paid_leave_days} paid leave days${t.extra_leave_deduction ? ` · ${rupee(t.extra_leave_deduction)} per extra day` : ""} <span class="chip c-${t.status}">${STATUS[t.status] || t.status}</span></div>`;
    if (p.has_terms) {
      h += `<div class="payday"><div class="meta">Payday preview · ${mname} · confirmed items only</div><div class="due">${rupee(p.due)}</div><table>
        <tr><td>Salary (confirmed terms)</td><td>${rupee(p.pay)}</td></tr>
        ${p.advance_cut ? `<tr><td>Advance repayment</td><td>− ${rupee(p.advance_cut)}</td></tr>` : ""}
        <tr><td>Leave: ${p.leave_days} day(s) · ${p.extra_leave_days} extra</td><td>${p.leave_cut ? "− " + rupee(p.leave_cut) : rupee(0)}</td></tr>
        ${p.extra_work ? `<tr><td>Extra work</td><td>+ ${rupee(p.extra_work)}</td></tr>` : ""}
        ${p.deductions ? `<tr><td>Other deductions</td><td>− ${rupee(p.deductions)}</td></tr>` : ""}
        ${p.already_paid ? `<tr><td>Already received</td><td>− ${rupee(p.already_paid)}</td></tr>` : ""}
      </table>
      ${p.open_items.length ? `<div class="open"><b>Not counted, ask about:</b> ${p.open_items.map(i => `${TYPE[i.type]}${i.amount ? " " + rupee(i.amount) : ""}`).join(", ")}</div>` : ""}
      ${p.unagreed_advances.length ? `<div class="open">Advance repayment not agreed for ${p.unagreed_advances.map(i => rupee(i.amount)).join(", ")}, so not deducted.</div>` : ""}
      </div>`;
    } else {
      h += `<div class="open">Terms not confirmed by both sides yet, so no payday total is calculated.</div>`;
    }
    for (const e of hh.entries) {
      const key = `${e.id}:${e.status_effective}`;
      const isNew = seenEntries.size && !seenEntries.has(key);
      seenEntries.set(key, 1);
      const st = e.status_effective;
      let extra = "";
      if (st === "DIFFERENT") extra = e.counter_amount ? ` · other side says <b>${rupee(e.counter_amount)}</b>` : " · other side did not agree";
      h += `<div class="en ${isNew ? "flash" : ""}"><div class="who ${e.created_by === "worker" ? "w" : "e"}" title="${e.created_by === "worker" ? "Recorded by the worker" : "Recorded by the employer"}">${e.created_by === "worker" ? "W" : "E"}</div>
        <div class="main"><div class="s">${esc(e.summary_en)}</div>
        <div class="tx">${e.transcript && e.transcript !== "(demo seed)" ? "“" + esc(e.transcript) + "”" : e.transcript === "(demo seed)" ? "earlier this month" : ""}${extra}</div>
        <div class="h">#${e.id} · ${esc(e.entry_hash)}</div></div>
        <span class="chip c-${st}">${STATUS[st] || st}</span></div>`;
    }
    h += `</div>`;
  }
  h += `<div class="note">Only entries confirmed by both sides count toward payday. “Confirmed” means confirmed from the employer's registered phone; it is not legal proof.</div>`;
  el.innerHTML = h;
}

function bubble(m, opts = {}) {
  const me = m.direction === "in";
  const audio = m.audio_url ? `<audio controls preload="none" src="${esc(m.audio_url)}"></audio>` : "";
  const body = esc(m.text).replace(/\*([^*]+)\*/g, "<b>$1</b>").replace(/(https?:\/\/\S+)/g, '<a href="$1" target="_blank">$1</a>');
  const gl = m.text_en ? `<span class="gl">${esc(m.text_en)}</span>` : "";
  const mic = me && m.audio_url ? `<span class="mic">🎤 voice note · transcript:</span><br>` : "";
  const lat = (m.latency_ms && m.audio_url) ? `<span class="lat" title="From her message arriving to this spoken reply being ready (speech-to-text, understanding, number check, voice)">⏱ replied in ${(m.latency_ms / 1000).toFixed(1)} s</span>` : "";
  return `<div class="b ${me ? "me" : ""}" data-id="${m.id}">${me ? mic : audio}${body}${gl}<span class="tm">${lat}${hhmm(m.created_at)}</span>${opts.extra || ""}</div>`;
}

// ---------- voice capture ----------
class Recorder {
  constructor(onAudio, onText, getLang) { this.onAudio = onAudio; this.onText = onText; this.getLang = getLang; this.rec = null; this.mode = "server"; }
  static pickMime() {
    const c = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4", "audio/ogg;codecs=opus"];
    for (const m of c) if (window.MediaRecorder && MediaRecorder.isTypeSupported(m)) return m;
    return "";
  }
  get active() { return !!this.rec; }
  async start() {
    if (this.mode === "browser") return this.startBrowser();
    const stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } });
    const mime = Recorder.pickMime();
    const r = new MediaRecorder(stream, mime ? { mimeType: mime } : undefined);
    const chunks = [];
    r.ondataavailable = e => e.data.size && chunks.push(e.data);
    r.onstop = () => {
      stream.getTracks().forEach(t => t.stop());
      const type = r.mimeType || mime || "audio/webm";
      const ext = type.includes("mp4") ? "m4a" : type.includes("ogg") ? "ogg" : "webm";
      this.onAudio(new Blob(chunks, { type }), `voice.${ext}`);
    };
    r.start(); this.rec = r;
    this.timer = setTimeout(() => this.stop(), 30000);
  }
  startBrowser() {
    const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SR) { alert("Voice needs Chrome here (or set SARVAM_API_KEY on the server)."); return; }
    const r = new SR(); r.lang = this.getLang() === "mr" ? "mr-IN" : "hi-IN"; r.interimResults = false; r.maxAlternatives = 1;
    r.onresult = e => this.onText(e.results[0][0].transcript);
    r.onend = () => { this.rec = null; this.onEnd && this.onEnd(); };
    r.start(); this.rec = r;
  }
  stop() { clearTimeout(this.timer); if (this.rec) { this.rec.stop(); if (this.mode !== "browser") this.rec = null; } }
}
