// Shared helpers: screen language (English / Hindi), record rendering, chat rendering, voice capture.
const $ = (s, r = document) => r.querySelector(s);
const esc = s => (s ?? "").toString().replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const rupee = n => n == null ? "?" : "₹" + Number(n).toLocaleString("en-IN");
const hhmm = iso => { try { return new Date(iso).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }); } catch { return ""; } };

// ---------- screen language ----------
let UI = localStorage.getItem("cs_ui") || "en";
const STR = {
  en: {
    tagline: "Every rupee, confirmed by both sides", demo: "live demo (web twin of the WhatsApp flow)", newdemo: "↺ New demo",
    screen: "Screen", voice: "Worker speaks", workerPane: "Worker · Sunita's phone (voice only)", recordPane: "What both sides see · updates live",
    employerPane: "Employer · Mrs. Sharma's phone (one tap, no app)", employerPane2: "Employer (one tap, no app)",
    micIdle: "Tap to speak, tap again to send", micOn: "Listening… tap to send", nomic: "no mic? type instead",
    workerEmpty: "Tap 🎤 and speak, e.g. “शर्मा मैडम ने पंद्रह सौ एडवांस दिया” or ask “मेरा एडवांस कितना बाकी है?”",
    employerEmpty: "Confirmation requests from the worker appear here.", listening: "listening…",
    shared: "Shared record", tamperOk: "✓ Tamper check passed", tamperBad: "✗ Tamper check failed", entries: "entries",
    tamperTip: "Each entry is hash-chained to the one before. This shows stored records weren't altered later; it is not legal proof.",
    linked: "linked", notLinked: "employer not linked", linkDemo: "Link employer on this page (demo)",
    terms: "Terms", perMonth: "/month", paidLeave: "paid leave days", perExtra: "per extra day",
    payday: "Payday preview", confOnly: "confirmed items only", salary: "Salary (confirmed terms)", advRep: "Advance repayment",
    leave: (d, x) => `Leave: ${d} day(s) · ${x} extra`, extra: "Extra work", ded: "Other deductions", paid: "Already received",
    notCounted: "Not counted, ask about:", unagreed: "Advance repayment not agreed, so not deducted:",
    noTerms: "Terms not confirmed by both sides yet, so no payday total is calculated.",
    earlier: "earlier this month", otherSays: "other side says", otherNo: "other side did not agree",
    byW: "Recorded by the worker", byE: "Recorded by the employer", W: "W", E: "E",
    foot: "Only entries confirmed by both sides count toward payday. “Confirmed” means confirmed from the employer's registered phone; it is not legal proof.",
    voiceNote: "🎤 voice note · transcript:", replied: s => `⏱ replied in ${s} s`,
    confirm: "1 · Confirm", different: "2 · Different", askAmount: "What amount is correct? (₹)",
    status: { CONFIRMED: "Confirmed", DIFFERENT: "Different", SENT: "Waiting for employer", NOTED: "Her note", UNANSWERED: "No reply (her note)", SUPERSEDED: "Corrected" },
    type: { advance: "Advance", leave: "Leave", extra_work: "Extra work", deduction: "Deduction", salary_paid: "Salary paid" },
    months: ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"],
    recordTag: "Shared record · the worker uses real WhatsApp voice notes · updates live", notFound: "Record not found.",
    replyPh: "Reply 1, 2 1000, or 'paid 2500 salary'", typePh: "Speak, or type here…",
  },
  hi: {
    tagline: "हर रुपया, दोनों तरफ़ से पक्का", demo: "लाइव डेमो (WhatsApp फ़्लो का वेब रूप)", newdemo: "↺ नया डेमो",
    screen: "स्क्रीन", voice: "कामगार की भाषा", workerPane: "कामगार · सुनीता का फ़ोन (सिर्फ़ आवाज़)", recordPane: "दोनों को जो दिखता है · लाइव",
    employerPane: "मालिक · मिसेज़ शर्मा का फ़ोन (एक टैप, कोई ऐप नहीं)", employerPane2: "मालिक (एक टैप, कोई ऐप नहीं)",
    micIdle: "बोलने के लिए दबाएँ, भेजने के लिए फिर दबाएँ", micOn: "सुन रही हूँ… भेजने के लिए दबाएँ", nomic: "माइक नहीं? लिखकर भेजें",
    workerEmpty: "🎤 दबाकर बोलिए, जैसे “शर्मा मैडम ने पंद्रह सौ एडवांस दिया” या पूछिए “मेरा एडवांस कितना बाकी है?”",
    employerEmpty: "कामगार की पक्की करने वाली बातें यहाँ आएँगी।", listening: "सुन रही हूँ…",
    shared: "साझा रिकॉर्ड", tamperOk: "✓ छेड़छाड़ जाँच ठीक", tamperBad: "✗ छेड़छाड़ जाँच फ़ेल", entries: "एंट्री",
    tamperTip: "हर एंट्री पिछली एंट्री से जुड़ी है। इससे पता चलता है कि रिकॉर्ड बाद में बदला नहीं गया; यह क़ानूनी सबूत नहीं है।",
    linked: "जुड़ी हैं", notLinked: "मालिक नहीं जुड़े", linkDemo: "मालिक को इसी पेज पर जोड़ें (डेमो)",
    terms: "शर्तें", perMonth: "/महीना", paidLeave: "छुट्टी मिलती हैं", perExtra: "हर ज़्यादा छुट्टी पर",
    payday: "तनख्वाह का अनुमान", confOnly: "सिर्फ़ पक्की बातें", salary: "तनख्वाह (पक्की शर्तें)", advRep: "एडवांस कटौती",
    leave: (d, x) => `छुट्टी: ${d} दिन · ${x} ज़्यादा`, extra: "एक्स्ट्रा काम", ded: "दूसरी कटौती", paid: "पहले मिल चुका",
    notCounted: "गिना नहीं, पूछ लें:", unagreed: "इन एडवांस की कटौती तय नहीं, इसलिए नहीं काटा:",
    noTerms: "शर्तें दोनों तरफ़ से पक्की नहीं हैं, इसलिए कुल रकम नहीं निकाली।",
    earlier: "इस महीने पहले", otherSays: "दूसरी तरफ़ कहती है", otherNo: "दूसरी तरफ़ ने नहीं माना",
    byW: "कामगार ने लिखा", byE: "मालिक ने लिखा", W: "का", E: "मा",
    foot: "तनख्वाह में सिर्फ़ वही गिना जाता है जो दोनों तरफ़ से पक्का है। “पक्का” का मतलब है मालिक के रजिस्टर्ड फ़ोन से पक्का किया गया; यह क़ानूनी सबूत नहीं है।",
    voiceNote: "🎤 वॉइस नोट · लिखा हुआ:", replied: s => `⏱ ${s} सेकंड में जवाब`,
    confirm: "1 · पक्का", different: "2 · फ़र्क़", askAmount: "सही रकम कितनी है? (₹)",
    status: { CONFIRMED: "पक्का", DIFFERENT: "फ़र्क़", SENT: "मालिक के जवाब का इंतज़ार", NOTED: "उसकी नोट", UNANSWERED: "जवाब नहीं (उसकी नोट)", SUPERSEDED: "सुधारा गया" },
    type: { advance: "एडवांस", leave: "छुट्टी", extra_work: "एक्स्ट्रा काम", deduction: "कटौती", salary_paid: "तनख्वाह मिली" },
    months: ["जनवरी", "फ़रवरी", "मार्च", "अप्रैल", "मई", "जून", "जुलाई", "अगस्त", "सितंबर", "अक्टूबर", "नवंबर", "दिसंबर"],
    recordTag: "साझा रिकॉर्ड · कामगार असली WhatsApp वॉइस नोट भेजती है · लाइव", notFound: "रिकॉर्ड नहीं मिला।",
    replyPh: "जवाब: 1, 2 1000, या 'paid 2500 salary'", typePh: "बोलिए या यहाँ लिखिए…",
  },
};
const L = k => STR[UI][k] ?? STR.en[k];
function applyUI() {
  document.documentElement.lang = UI;
  document.querySelectorAll("[data-i18n]").forEach(el => {
    if (el.dataset.en === undefined) el.dataset.en = el.textContent;   // the HTML text is the English default
    const v = STR[UI][el.dataset.i18n] ?? (UI === "en" ? (STR.en[el.dataset.i18n] ?? el.dataset.en) : el.dataset.en);
    if (typeof v === "string") el.textContent = v;
  });
  document.querySelectorAll("[data-i18n-ph]").forEach(el => { el.placeholder = L(el.dataset.i18nPh); });
  document.querySelectorAll("[data-ui]").forEach(b => b.classList.toggle("on", b.dataset.ui === UI));
}
function setUI(lang) { UI = lang; localStorage.setItem("cs_ui", lang); applyUI(); window.onUIChange && window.onUIChange(); }
document.addEventListener("DOMContentLoaded", () => {
  document.querySelectorAll("[data-ui]").forEach(b => b.onclick = () => setUI(b.dataset.ui));
  applyUI();
});

// ---------- record ----------
const seenEntries = new Map();
function renderRecord(el, rec, opts = {}) {
  if (!rec) return;
  const ch = rec.chain || {}, S = L("status"), TY = L("type");
  let h = `<div class="rh"><h2>${L("shared")} · ${esc(rec.worker.name)}</h2>
    <span class="chip ${ch.ok ? "c-CONFIRMED" : "c-DIFFERENT"}" title="${esc(L("tamperTip"))}">${ch.ok ? L("tamperOk") : L("tamperBad")} · ${ch.count ?? 0} ${L("entries")}</span></div>
    <div class="legend">${["CONFIRMED", "DIFFERENT", "SENT", "NOTED"].map(s => `<span class="chip c-${s}">${S[s]}</span>`).join("")}</div>`;
  for (const hh of rec.households) {
    const t = hh.terms, p = hh.payday;
    const mname = L("months")[(p.month?.[1] ?? 1) - 1];
    const linkBtn = (!hh.employer && opts.demoLink) ? ` <button class="mini" data-link="${hh.id}">${L("linkDemo")}</button>` : "";
    h += `<div class="hh"><h3>${esc(hh.label)} ${hh.employer ? `<span class="chip c-CONFIRMED">${L("linked")} · ${esc(hh.employer)}</span>` : `<span class="chip c-NOTED">${L("notLinked")}</span>`}${linkBtn}</h3>`;
    if (t) h += `<div class="meta">${L("terms")}: ${t.work ? esc(t.work) + " · " : ""}${rupee(t.monthly_pay)}${L("perMonth")} · ${t.paid_leave_days} ${L("paidLeave")}${t.extra_leave_deduction ? ` · ${rupee(t.extra_leave_deduction)} ${L("perExtra")}` : ""} <span class="chip c-${t.status}">${S[t.status] || t.status}</span></div>`;
    if (p.has_terms) {
      h += `<div class="payday"><div class="meta">${L("payday")} · ${mname} · ${L("confOnly")}</div><div class="due">${rupee(p.due)}</div><table>
        <tr><td>${L("salary")}</td><td>${rupee(p.pay)}</td></tr>
        ${p.advance_cut ? `<tr><td>${L("advRep")}</td><td>− ${rupee(p.advance_cut)}</td></tr>` : ""}
        <tr><td>${L("leave")(p.leave_days, p.extra_leave_days)}</td><td>${p.leave_cut ? "− " + rupee(p.leave_cut) : rupee(0)}</td></tr>
        ${p.extra_work ? `<tr><td>${L("extra")}</td><td>+ ${rupee(p.extra_work)}</td></tr>` : ""}
        ${p.deductions ? `<tr><td>${L("ded")}</td><td>− ${rupee(p.deductions)}</td></tr>` : ""}
        ${p.already_paid ? `<tr><td>${L("paid")}</td><td>− ${rupee(p.already_paid)}</td></tr>` : ""}
      </table>
      ${p.open_items.length ? `<div class="open"><b>${L("notCounted")}</b> ${p.open_items.map(i => `${TY[i.type]}${i.amount ? " " + rupee(i.amount) : ""}`).join(", ")}</div>` : ""}
      ${p.unagreed_advances.length ? `<div class="open">${L("unagreed")} ${p.unagreed_advances.map(i => rupee(i.amount)).join(", ")}</div>` : ""}
      </div>`;
    } else {
      h += `<div class="open">${L("noTerms")}</div>`;
    }
    for (const e of hh.entries) {
      const key = `${e.id}:${e.status_effective}`;
      const isNew = seenEntries.size && !seenEntries.has(key);
      seenEntries.set(key, 1);
      const st = e.status_effective;
      let extra = "";
      if (st === "DIFFERENT") extra = e.counter_amount ? ` · ${L("otherSays")} <b>${rupee(e.counter_amount)}</b>` : ` · ${L("otherNo")}`;
      const summ = UI === "hi" ? (e.summary_hi || e.summary_en) : e.summary_en;
      const seed = e.transcript === "(demo seed)";
      h += `<div class="en ${isNew ? "flash" : ""}"><div class="who ${e.created_by === "worker" ? "w" : "e"}" title="${e.created_by === "worker" ? L("byW") : L("byE")}">${e.created_by === "worker" ? L("W") : L("E")}</div>
        <div class="main"><div class="s">${esc(summ)}</div>
        <div class="tx">${e.transcript && !seed ? "“" + esc(e.transcript) + "”" : seed ? L("earlier") : ""}${extra}</div>
        <div class="h">#${e.id} · ${esc(e.entry_hash)}</div></div>
        <span class="chip c-${st}">${S[st] || st}</span></div>`;
    }
    h += `</div>`;
  }
  h += `<div class="note">${L("foot")}</div>`;
  el.innerHTML = h;
  el.querySelectorAll("[data-link]").forEach(b => b.onclick = () => opts.onLink && opts.onLink(b.dataset.link));
}

function bubble(m, opts = {}) {
  const me = m.direction === "in";
  const audio = m.audio_url ? `<audio controls preload="none" src="${esc(m.audio_url)}"></audio>` : "";
  const body = esc(m.text).replace(/\*([^*]+)\*/g, "<b>$1</b>").replace(/(https?:\/\/\S+)/g, '<a href="$1" target="_blank">$1</a>');
  const gl = m.text_en ? `<span class="gl">${esc(m.text_en)}</span>` : "";
  const mic = me && m.audio_url ? `<span class="mic">${L("voiceNote")}</span><br>` : "";
  const lat = (m.latency_ms && m.audio_url) ? `<span class="lat">${L("replied")((m.latency_ms / 1000).toFixed(1))}</span>` : "";
  return `<div class="b ${me ? "me" : ""}" data-id="${m.id}">${me ? mic : audio}${body}${gl}<span class="tm">${lat}${hhmm(m.created_at)}</span>${opts.extra || ""}</div>`;
}

function employerChat(el, msgs, send) {
  const lastPrompt = [...msgs].reverse().find(m => m.direction === "out");
  el.innerHTML = (msgs.length ? "" : `<div class="typing" style="font-style:italic">${L("employerEmpty")}</div>`) +
    msgs.map(m => bubble(m, { extra: (m === lastPrompt && /Reply \*1\*/.test(m.text)) ? `<div class="qr"><button data-r="1">${L("confirm")}</button><button data-r="2">${L("different")}</button></div>` : "" })).join("");
  el.querySelectorAll(".qr button").forEach(b => b.onclick = () => {
    if (b.dataset.r === "1") return send("1");
    if (/leave/.test(lastPrompt.text) || /terms/.test(lastPrompt.text)) return send("2");
    const v = prompt(L("askAmount")); if (v) send("2 " + v.replace(/[^0-9]/g, ""));
  });
  el.scrollTop = el.scrollHeight;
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
    this.timer = setTimeout(() => this.stop(), 45000);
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
