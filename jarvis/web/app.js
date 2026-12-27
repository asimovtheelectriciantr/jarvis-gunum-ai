/* JARVIS kontrol merkezi — bağımlılıksız istemci. */
"use strict";

const TOKEN = document.querySelector('meta[name="jarvis-token"]').content;
const $ = (id) => document.getElementById(id);
const KIND_LABEL = { real: "GERÇEK", inferred: "ÇIKARIM", simulation: "SİM" };
const STATE_LABEL = {
  idle: "Hazır", listening: "Dinliyor", transcribing: "Anlıyor", thinking: "Düşünüyor",
  working: "İşlem yapıyor", speaking: "Konuşuyor", error: "Hata",
};
const ui = {
  state: "idle", speaking: false, status: null, streams: new Map(), sim: false,
  level: 0, pttDown: false, pendingConfirm: null, devices: new Map(),
};

/* ------------------------------------------------------------------ API */
async function api(path, opts = {}) {
  const headers = { "X-Jarvis-Token": TOKEN, ...(opts.headers || {}) };
  let body = opts.body;
  if (body && !(body instanceof FormData)) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(body);
  }
  const r = await fetch(path, { redirect: "error", method: opts.method || (body ? "POST" : "GET"), headers, body });
  let data = null;
  try { data = await r.json(); } catch { /* boş yanıt */ }
  if (!r.ok) throw new Error((data && (data.error || data.hata)) || `HTTP ${r.status}`);
  return data;
}

/* --------------------------------------------------------------- yardımcı */
function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}
function md(text) {
  // Basit ve güvenli markdown: önce HTML kaçışı, sonra sınırlı biçimlendirme.
  let s = esc(text);
  s = s.replace(/```([\s\S]*?)```/g, (_, c) => `<pre>${c.trim()}</pre>`);
  s = s.replace(/`([^`\n]+)`/g, "<code>$1</code>");
  s = s.replace(/\*\*([^*\n]+)\*\*/g, "<b>$1</b>");
  const lines = s.split("\n");
  let out = "", inList = false;
  for (const ln of lines) {
    const m = ln.match(/^\s*(?:[-*•]|\d+[.)])\s+(.*)$/);
    if (m) { if (!inList) { out += "<ul>"; inList = true; } out += `<li>${m[1]}</li>`; continue; }
    if (inList) { out += "</ul>"; inList = false; }
    out += ln.trim() ? ln + "<br>" : "<br>";
  }
  if (inList) out += "</ul>";
  return out.replace(/(<br>){3,}/g, "<br><br>");
}
const hhmm = (ts) => new Date(ts * 1000).toLocaleTimeString("tr-TR", { hour: "2-digit", minute: "2-digit", second: "2-digit" }).slice(0, 8);

/* ---------------------------------------------------------------- sohbet */
const messagesEl = $("messages");
function scrollChat() { messagesEl.scrollTop = messagesEl.scrollHeight; }
function addMsg(role, text, { kind = "real", provider = "", html = false } = {}) {
  const el = document.createElement("div");
  el.className = `msg ${role}` + (kind === "simulation" ? " sim" : "");
  if (role === "assistant") {
    el.innerHTML = `<div class="meta"><span>JARVIS</span>${provider ? `<span>${esc(provider)}</span>` : ""}` +
      `<span class="badge k-${kind}">${kind === "simulation" ? "SİMÜLASYON" : kind === "local" ? "YEREL" : "MODEL ÜRETİMİ"}</span></div><div class="content"></div>`;
    if (kind === "local") { el.querySelector(".content").textContent = text; el.classList.add("localText"); }
    else el.querySelector(".content").innerHTML = html ? text : md(text);
  } else {
    el.innerHTML = html ? text : md(text);
  }
  messagesEl.appendChild(el);
  scrollChat();
  return el;
}
function streamDelta(d) {
  let st = ui.streams.get(d.turn);
  if (!st) {
    const el = addMsg("assistant", "", { kind: d.kind, provider: d.provider });
    el.classList.add("streaming");
    st = { el, text: "" };
    ui.streams.set(d.turn, st);
  }
  st.text += d.text;
  st.el.querySelector(".content").innerHTML = md(st.text);
  scrollChat();
}
function streamDone(d) {
  const st = ui.streams.get(d.turn);
  if (st) {
    st.el.classList.remove("streaming");
    if (d.interrupted) st.el.querySelector(".content").insertAdjacentHTML("beforeend", ' <span class="muted">(kesildi)</span>');
    if (!st.text.trim() && !d.interrupted) st.el.remove();
    ui.streams.delete(d.turn);
  }
}

/* ------------------------------------------------------------------ ses */
const speech = { queue: [], playing: false, audio: null, voice: null, warned: false };
function pickVoice() {
  if (!("speechSynthesis" in window)) return;
  const vs = speechSynthesis.getVoices();
  speech.voice = vs.find((v) => /tr[-_]TR/i.test(v.lang) && /natural|online/i.test(v.name))
    || vs.find((v) => /^tr/i.test(v.lang)) || null;
}
if ("speechSynthesis" in window) { pickVoice(); speechSynthesis.onvoiceschanged = pickVoice; }

function enqueueSpeech(item) { speech.queue.push(item); if (!speech.playing) playNext(); }
function setSpeaking(on) { ui.speaking = on; renderState(); }
function playNext() {
  const item = speech.queue.shift();
  if (!item) { speech.playing = false; setSpeaking(false); return; }
  speech.playing = true; setSpeaking(true);
  if (item.url) {
    const a = new Audio(`${item.url}?token=${encodeURIComponent(TOKEN)}`);
    speech.audio = a;
    a.onended = a.onerror = () => { speech.audio = null; playNext(); };
    a.play().catch(() => playNext());
  } else if ("speechSynthesis" in window) {
    if (!speech.voice) {
      if (speech.warned) { speech.queue = []; speech.playing = false; setSpeaking(false); return; }
      speech.warned = true;
      pushEvent({ ts: Date.now() / 1000, type: "voice_error", kind: "real", data: { error: "Windows'ta Türkçe ses bulunamadı. Ayarlar > Saat ve dil > Konuşma bölümünden Türkçe ses ekleyin ya da Piper'ı seçin." } });
      speech.queue = []; speech.playing = false; setSpeaking(false); return;
    }
    const u = new SpeechSynthesisUtterance(item.text);
    u.voice = speech.voice; u.lang = speech.voice.lang; u.rate = 1.03;
    u.onend = u.onerror = () => playNext();
    speechSynthesis.speak(u);
  } else { playNext(); }
}
function stopSpeech() {
  speech.queue = [];
  if (speech.audio) { speech.audio.pause(); speech.audio = null; }
  if ("speechSynthesis" in window) speechSynthesis.cancel();
  speech.playing = false; setSpeaking(false);
}

/* ---------------------------------------------------------------- durum */
function renderState() {
  const s = ui.speaking && ui.state === "idle" ? "speaking" : ui.state;
  $("orbLabel").textContent = STATE_LABEL[s] || s;
  $("stateTag").textContent = (STATE_LABEL[s] || s).toUpperCase();
  orb.state = s;
}
function chip(id, cls, title) {
  const el = $(id); el.className = "chip " + cls; el.title = title || "";
}
function renderStatus(st) {
  ui.status = st;
  const llm = st.llm || {};
  const order = llm.order || [];
  const first = order.map((n) => [n, (llm.status || {})[n]]).find(([, s]) => s && s.ok);
  if (!order.length) chip("chipModel", "bad", "model yapılandırılmadı");
  else if (first) {
    const s = first[1];
    chip("chipModel", s.kind === "simulation" ? "sim" : "ok", s.detail);
    $("chipModel").lastChild.textContent = s.kind === "simulation" ? "Model: SİMÜLASYON" : `Model: ${s.label}`;
    $("providerTag").textContent = s.label;
  } else {
    const anyS = Object.values(llm.status || {})[0];
    chip("chipModel", "bad", anyS ? anyS.detail : "kontrol ediliyor");
    $("chipModel").lastChild.textContent = "Model: ÇEVRİMDIŞI";
    $("providerTag").textContent = anyS ? anyS.detail : "";
  }
  const v = st.voice || {};
  chip("chipMic", !st.privacy.mic ? "warn" : v.mic && v.mic.ok ? "ok" : "bad", v.mic && v.mic.detail);
  $("chipMic").lastChild.textContent = st.privacy.mic ? "Mikrofon" : "Mikrofon: KAPALI";
  chip("chipStt", v.stt && v.stt.ok ? "ok" : "bad", v.stt && v.stt.detail);
  chip("chipTts", v.tts && v.tts.ok ? "ok" : "warn", v.tts && v.tts.detail);
  $("tgMic").checked = st.privacy.mic; $("tgCam").checked = st.privacy.camera; $("tgLoc").checked = st.privacy.location;
  $("btnPtt").classList.toggle("disabled", !st.privacy.mic);
  setSim(st.simulation);
  renderModules(st);
  const pend = (st.pending_confirmations || [])[0];
  if (pend && !ui.pendingConfirm && !$("dlgConfirm").open) showConfirm(pend);
}
const MOD_NAMES = { memory: "Kalıcı hafıza", notify: "Mobil bildirim", phone: "Telefon bağlantısı", camera: "Kameralar", cellular: "Hücresel modül", esp32: "ESP32-C3", gods_eye: "God's Eye haritası" };
const ST_LABEL = { ok: ["ok", "ÇALIŞIYOR"], disabled: ["ni", "KAPALI"], error: ["bad", "HATA"], warn: ["warn", "EKSİK"], simulation: ["sim", "SİMÜLASYON"] };
function renderModules(st) {
  const v = st.voice || {};
  const rows = [
    ["Günüm ve hatırlatıcılar", ["ok", "YEREL", "Model olmadan çalışır"]],
    ["Genel sohbet modeli", (st.llm.order || []).some((n) => (st.llm.status[n] || {}).ok) ? ["ok", "ÇALIŞIYOR", ""] : ["bad", "BAĞLI DEĞİL", ""]],
    ["Konuşma tanıma", v.stt && v.stt.ok ? ["ok", "HAZIR", v.stt.detail] : ["bad", "EKSİK", v.stt && v.stt.detail]],
    ["Sesli cevap", v.tts && v.tts.ok ? ["ok", v.tts.mode.toUpperCase(), v.tts.detail] : ["bad", "EKSİK", v.tts && v.tts.detail]],
    ["Belge özetleme", (st.llm.order || []).some(n=>st.llm.status[n]?.ok) ? ["ok","HAZIR",""] : ["warn","MODEL GEREKİR",""]],
  ];
  for (const [k, m] of Object.entries(st.modules || {})) {
    const [c, t] = ST_LABEL[m.state] || ["ni", m.state];
    rows.push([MOD_NAMES[k] || k, [c, t, m.detail || ""]]);
  }
  $("modList").innerHTML = rows.map(([n, [c, t, d]]) => `<li title="${esc(d || "")}"><span>${esc(n)}</span><span class="st ${c}">${t}</span></li>`).join("");
  if (window.onStatus) window.onStatus(st);
}
function setSim(on) {
  ui.sim = !!on;
  $("simBanner").hidden = !ui.sim;
  $("tgSim").checked = ui.sim;
  if (!ui.sim) ui.devices.clear();
}
function renderDevices() { if (window.renderDevices2) window.renderDevices2(); }

/* ---------------------------------------------------------------- olaylar */
const FEED_TEXT = {
  model_error: (d) => `Model hatası (${d.provider}): ${d.error}`,
  model_fallback: (d) => `${d.from} yanıt vermedi → ${d.to} kullanılıyor`,
  model_status_change: (d) => `${d.provider}: ${d.ok ? "bağlandı" : "bağlantı yok"} — ${d.detail}`,
  assistant_error: (d) => `Cevap üretilemedi: ${d.error}`,
  tool_result: (d) => `Araç ${d.tool}: ${d.ok ? "tamamlandı — " + JSON.stringify(d.result).slice(0, 160) : "hata — " + d.error}`,
  tool_blocked: (d) => `Araç ${d.tool} engellendi: ${d.reason}`,
  confirm_request: (d) => `Onay bekliyor: ${d.summary}`,
  confirm_resolved: (d) => `Onay ${d.approved ? "verildi" : "reddedildi"}`,
  task_update: (d) => `Görev "${d.name}": ${({ running: "başladı", succeeded: "doğrulandı ✓", unverified: "bitti (doğrulanamadı)", failed: "başarısız", cancelled: "iptal edildi" })[d.state] || d.state}${d.error ? " — " + d.error : ""}`,
  document_added: (d) => `Belge yüklendi: ${d.name} (${d.chars.toLocaleString("tr-TR")} karakter)${d.notes.length ? " — " + d.notes.join("; ") : ""}`,
  voice_error: (d) => d.error,
  privacy: (d) => `Gizlilik: mikrofon ${d.mic ? "açık" : "KAPALI"}, kamera ${d.camera ? "açık" : "KAPALI"}, konum ${d.location ? "açık" : "KAPALI"}`,
  simulation: (d) => `Simülasyon ${d.enabled ? "AÇILDI" : "kapatıldı"}`,
  settings_changed: () => "Ayarlar güncellendi",
  config_warning: (d) => d.message,
  stopped: (d) => `DURDURULDU — ${d.tasks} görev iptal edildi`,
  phone_paired: (d) => `Telefon eşleşti: ${d.name} (${d.person}, ${d.role === "owner" ? "sahip" : "aile"})`,
  phone_pair_locked: () => "Eşleştirme kodu çok fazla hatalı deneme yüzünden iptal edildi",
  location_share: (d) => d.until ? `${d.person} konum paylaşımını başlattı (${new Date(d.until * 1000).toLocaleTimeString("tr-TR", { hour: "2-digit", minute: "2-digit" })}'e kadar)` : `${d.person} konum paylaşımını durdurdu`,
  checkin_set: (d) => `${d.person} güvendeyim kontrolü kurdu: ${new Date(d.deadline * 1000).toLocaleTimeString("tr-TR", { hour: "2-digit", minute: "2-digit" })}`,
  checkin_ok: (d) => `${d.person}: “Güvendeyim”`,
  checkin_missed: (d) => d.stage === 1 ? `${d.person} güvendeyim kontrolünü kaçırdı — kendisine haber verildi` : `${d.person} hâlâ yanıt vermiyor — kişilere haber veriliyor`,
  sos_resolved: (d) => `SOS çözüldü (${d.by})`,
  delivery_failed: (d) => `Teslim edilemedi (${d.channel}): ${d.error}`,
  module_error: (d) => `${d.module} hatası: ${d.error}`,
};
const BAD = new Set(["model_error", "assistant_error", "tool_blocked", "voice_error", "config_warning", "sos", "checkin_missed", "delivery_failed", "module_error", "phone_pair_locked"]);
function pushEvent(evt) {
  const fn = FEED_TEXT[evt.type];
  const text = fn ? fn(evt.data) : evt.data.text;
  if (!text) return;
  const el = document.createElement("div");
  el.className = `evt k-${evt.kind}` + (BAD.has(evt.type) || (evt.type === "task_update" && evt.data.state === "failed") ? " lvl-bad" : "");
  el.innerHTML = `<time>${hhmm(evt.ts)}</time><div class="body"><div class="top"><span class="badge k-${evt.kind}">${KIND_LABEL[evt.kind]}</span><span class="muted">${esc(evt.source || "")}</span></div><div>${esc(text)}</div></div>`;
  const box = $("events");
  box.prepend(el);
  while (box.children.length > 200) box.lastChild.remove();
}

const tasks = new Map();
function renderTasks() {
  const list = [...tasks.values()].sort((a, b) => b.started - a.started).slice(0, 8);
  if (!list.length) { $("tasks").innerHTML = '<div class="empty">Görev yok</div>'; return; }
  const lbl = { running: ["ok", "SÜRÜYOR"], succeeded: ["ok", "DOĞRULANDI"], unverified: ["ni", "DOĞRULANMADI"], failed: ["bad", "BAŞARISIZ"], cancelled: ["ni", "İPTAL"] };
  $("tasks").innerHTML = list.map((t) => `<div class="task"><div class="row"><span>${esc(t.name)}</span><span class="st ${lbl[t.state][0]}">${lbl[t.state][1]}</span></div>
    <div class="muted">${esc(t.note || t.error || "")}</div>
    ${t.state === "running" ? `<div class="bar"><i style="width:${Math.round(t.progress * 100)}%"></i></div><div class="row"><span></span><button class="btn ghost" data-cancel="${t.id}">İptal</button></div>` : ""}</div>`).join("");
}
$("tasks").addEventListener("click", (e) => {
  const id = e.target.dataset.cancel;
  if (id) api(`/api/tasks/${id}/cancel`, { method: "POST", body: {} }).catch(showError);
});

function handle(evt) {
  const d = evt.data;
  if (evt.replay) { if (evt.feed) pushEvent(evt); return; }
  switch (evt.type) {
    case "assistant_state":
      ui.state = d.state; renderState();
      if (d.state !== "listening") setPtt(false);
      break;
    case "user_message": if (d.origin !== "user-local") addMsg("user", d.text); break;
    case "assistant_delta": streamDelta(d); break;
    case "assistant_done": streamDone(d); break;
    case "assistant_message": addMsg("assistant", d.text, { kind: d.kind, provider: d.provider }); break;
    case "assistant_error": addMsg("error", d.error); break;
    case "tts": enqueueSpeech(d); break;
    case "tts_stop": stopSpeech(); break;
    case "mic_level": ui.level = Math.min(1, d.level * 8); break;
    case "transcript": break;
    case "model_status": ui.status && (ui.status.llm = d, renderStatus(ui.status)); break;
    case "privacy": ui.status && (ui.status.privacy = d, renderStatus(ui.status)); break;
    case "simulation": setSim(d.enabled); refreshStatus(); break;
    case "confirm_request": showConfirm(d); break;
    case "task_update": tasks.set(d.id, d); renderTasks(); break;
    case "document_added": addDocChip(d); break;
    case "location": ui.devices.set(d.name, { ...d, kind: evt.kind }); renderDevices(); break;
  }
  if (window.agendaHandle) window.agendaHandle(evt);
  if (window.moduleHandle) window.moduleHandle(evt);
  if (evt.feed) pushEvent(evt);
}

/* --------------------------------------------------------- olay bağlantısı */
let es = null;
function connect() {
  es = new EventSource(`/api/events?token=${encodeURIComponent(TOKEN)}`);
  es.addEventListener("hello", (e) => { chip("chipLink", "ok", "yerel sunucu bağlı"); window.agendaReconnect?.(); renderStatus(JSON.parse(e.data)); });
  es.onmessage = (e) => { try { handle(JSON.parse(e.data)); } catch (err) { console.error(err); } };
  es.onerror = () => { chip("chipLink", "bad", "yerel sunucuya bağlanılamıyor"); };
}
async function refreshStatus() { try { renderStatus(await api("/api/status")); } catch (e) { /* bağlantı çipi gösterir */ } }

/* ------------------------------------------------------------------ PTT */
function setPtt(on) {
  ui.pttDown = on;
  $("btnPtt").classList.toggle("active", on);
  $("pttText").textContent = on ? "DİNLİYOR…" : "BAS-KONUŞ";
}
async function pttStart() {
  if (ui.pttDown) return;
  if (ui.status && !ui.status.privacy.mic) { showError("Mikrofon kapalı."); return; }
  stopSpeech(); // kesme: kullanıcı konuşunca cevap susar
  setPtt(true);
  try {
    const r = await api("/api/ptt/start", { body: {} });
    if (!r.ok) { setPtt(false); showError(r.error); }
  } catch (e) { setPtt(false); showError(e.message); }
}
async function pttStop() {
  if (!ui.pttDown) return;
  setPtt(false);
  try {
    const r = await api("/api/ptt/stop", { body: {} });
    if (!r.ok && r.error) addMsg("system", r.error);
  } catch (e) { showError(e.message); }
}
const ptt = $("btnPtt");
ptt.addEventListener("pointerdown", (e) => { e.preventDefault(); ptt.setPointerCapture(e.pointerId); pttStart(); });
ptt.addEventListener("pointerup", pttStop);
ptt.addEventListener("pointercancel", pttStop);
const typing = () => ["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement.tagName) || document.querySelector("dialog[open]");
document.addEventListener("keydown", (e) => {
  if (e.code === "Space" && !e.repeat && !typing()) { e.preventDefault(); pttStart(); }
  if (e.key === "Escape" && !document.querySelector("dialog[open]")) emergencyStop();
});
document.addEventListener("keyup", (e) => { if (e.code === "Space" && ui.pttDown) { e.preventDefault(); pttStop(); } });
window.addEventListener("blur", () => ui.pttDown && pttStop());

/* ---------------------------------------------------------------- kontroller */
function showError(msg) { addMsg("error", msg); }
async function emergencyStop() { stopSpeech(); setPtt(false); try { await api("/api/stop", { body: {} }); } catch (e) { showError(e.message); } }
$("btnStop").addEventListener("click", emergencyStop);

const input = $("input");
input.addEventListener("input", () => { input.style.height = "auto"; input.style.height = Math.min(160, input.scrollHeight) + "px"; });
input.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); $("composer").requestSubmit(); } });
$("composer").addEventListener("submit", async (e) => {
  e.preventDefault();
  const text = input.value.trim();
  if (!text) return;
  stopSpeech();
  input.value = ""; input.style.height = "auto";
  try { await api("/api/chat", { body: { text } }); } catch (err) { showError(err.message); }
});

for (const [id, cap] of [["tgMic", "mic"], ["tgCam", "camera"], ["tgLoc", "location"]]) {
  $(id).addEventListener("change", async (e) => {
    try { await api("/api/privacy", { body: { [cap]: e.target.checked } }); refreshStatus(); }
    catch (err) { showError(err.message); e.target.checked = !e.target.checked; }
  });
}

/* belgeler */
$("fileInput").addEventListener("change", async (e) => {
  const f = e.target.files[0]; e.target.value = "";
  if (!f) return;
  const fd = new FormData(); fd.append("file", f);
  addMsg("system", `“${f.name}” okunuyor…`);
  try { await api("/api/documents", { body: fd }); } catch (err) { showError(`Belge okunamadı: ${err.message}`); }
});
function addDocChip(d) {
  const el = document.createElement("span");
  el.className = "doc-chip";
  el.innerHTML = `${esc(d.name)} <button type="button">Özetle</button>`;
  el.querySelector("button").addEventListener("click", async () => {
    try { await api(`/api/documents/${d.id}/summarize`, { body: { focus: "" } }); }
    catch (err) { showError(err.message); }
  });
  $("docs").prepend(el);
  while ($("docs").children.length > 5) $("docs").lastChild.remove();
}

/* onay */
function showConfirm(d) {
  ui.pendingConfirm = d;
  $("confirmText").textContent = d.summary;
  const left = Math.max(0, Math.round(d.expires - Date.now() / 1000));
  $("confirmMeta").textContent = `Araç: ${d.tool} · Risk: ${d.risk} · ${left} sn içinde geçerli`;
  $("dlgConfirm").showModal();
}
async function resolveConfirm(approve) {
  const d = ui.pendingConfirm; ui.pendingConfirm = null; $("dlgConfirm").close();
  if (!d) return;
  try {
    const r = await api("/api/confirm", { body: { id: d.id, approve } });
    if (approve && r.result) addMsg("system", r.result.ok ? "İşlem yapıldı ve kaydedildi." : `İşlem başarısız: ${r.result.hata}`);
  } catch (e) { showError(e.message); }
}
$("btnApprove").addEventListener("click", () => resolveConfirm(true));
$("btnReject").addEventListener("click", () => resolveConfirm(false));
$("dlgConfirm").addEventListener("cancel", () => resolveConfirm(false));

/* ayarlar */
const form = $("settingsForm");
$("btnSettings").addEventListener("click", async () => {
  try {
    const { settings, secrets } = await api("/api/settings");
    for (const el of form.elements) {
      if (!el.name || !(el.name in settings)) continue;
      const v = settings[el.name];
      el.value = Array.isArray(v) ? v.join(",") : String(v);
      if (el.tagName === "SELECT" && el.selectedIndex < 0) {
        el.add(new Option(Array.isArray(v) ? v.join(" → ") : v, el.value)); el.value = Array.isArray(v) ? v.join(",") : String(v);
      }
    }
    $("secretInfo").textContent = `API anahtarları ayar dosyasında tutulmaz. Anthropic anahtarı: ${secrets.anthropic ? "tanımlı ✓" : "tanımlı değil"} · OpenAI uyumlu anahtar: ${secrets.openai_compat ? "tanımlı ✓" : "yok"} (README'deki komutla ekleyin).`;
    $("settingsMsg").textContent = "";
    $("dlgSettings").showModal();
  } catch (e) { showError(e.message); }
});
$("btnSaveSettings").addEventListener("click", async (e) => {
  e.preventDefault();
  const changes = {};
  for (const el of form.elements) {
    if (!el.name) continue;
    let v = el.value;
    if (el.name === "llm.order") v = v.split(",");
    else if (v === "true" || v === "false") v = v === "true";
    changes[el.name] = v;
  }
  try { await api("/api/settings", { body: { changes } }); $("settingsMsg").textContent = "Kaydedildi."; refreshStatus(); }
  catch (err) { $("settingsMsg").textContent = "Hata: " + err.message; }
});
$("tgSim").addEventListener("change", (e) => api("/api/simulation", { body: { enabled: e.target.checked } }).catch(showError));
form.addEventListener("click", async (e) => {
  const scope = e.target.dataset && e.target.dataset.wipe;
  if (!scope) return;
  $("dlgSettings").close();
  try { await api("/api/data/wipe", { body: { scope } }); } catch (err) { showError(err.message); }
});

/* işlem kaydı */
$("btnAudit").addEventListener("click", async () => {
  try {
    const rows = await api("/api/audit");
    $("auditList").innerHTML = rows.map((r) => `<div><span>${new Date(r.ts * 1000).toLocaleString("tr-TR")}</span><span>${esc(r.actor)}</span><span>${esc(r.action)}</span><span>${esc(r.outcome)} — ${esc(r.detail)}</span></div>`).join("") || '<div class="empty">Kayıt yok</div>';
    $("dlgAudit").showModal();
  } catch (e) { showError(e.message); }
});
$("btnCloseAudit").addEventListener("click", () => $("dlgAudit").close());

/* saat */
setInterval(() => { $("clock").textContent = new Date().toLocaleTimeString("tr-TR", { hour: "2-digit", minute: "2-digit" }); }, 1000);

/* ------------------------------------------------------------ çekirdek küre */
const orb = { state: "idle", t: 0, amp: 0 };
const COLORS = { idle: [79, 209, 255], listening: [62, 230, 154], transcribing: [62, 230, 154], thinking: [138, 125, 255], working: [255, 194, 75], speaking: [79, 209, 255], error: [255, 84, 104] };
const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
function drawOrb() {
  const c = $("orb"), g = c.getContext("2d"), W = c.width, H = c.height, cx = W / 2, cy = H / 2;
  const [r, gg, b] = COLORS[orb.state] || COLORS.idle;
  const col = (a) => `rgba(${r},${gg},${b},${a})`;
  orb.t += reduced ? 0.004 : 0.016;
  let target = 0.05;
  if (orb.state === "listening") target = ui.level;
  else if (orb.state === "speaking") target = 0.35 + 0.25 * Math.sin(orb.t * 9) * Math.sin(orb.t * 3.3);
  else if (orb.state === "thinking" || orb.state === "working") target = 0.15;
  orb.amp += (target - orb.amp) * 0.15;
  g.clearRect(0, 0, W, H);
  const glow = g.createRadialGradient(cx, cy, 20, cx, cy, 250);
  glow.addColorStop(0, col(0.22)); glow.addColorStop(1, col(0));
  g.fillStyle = glow; g.fillRect(0, 0, W, H);
  // halkalar
  g.lineWidth = 1.2;
  for (let i = 0; i < 3; i++) {
    g.strokeStyle = col(0.18 + i * 0.08);
    g.beginPath(); g.arc(cx, cy, 120 + i * 34, 0, Math.PI * 2); g.stroke();
  }
  // dönen yaylar
  const spin = orb.state === "thinking" || orb.state === "working" ? 3 : 1;
  g.lineWidth = 3;
  for (let i = 0; i < 4; i++) {
    const a0 = orb.t * spin * (i % 2 ? -1 : 1) + i * 1.57;
    g.strokeStyle = col(0.75 - i * 0.12);
    g.beginPath(); g.arc(cx, cy, 154 + i * 17, a0, a0 + 0.7 + i * 0.15); g.stroke();
  }
  // dalga halkası
  g.beginPath();
  const N = 120;
  for (let i = 0; i <= N; i++) {
    const a = (i / N) * Math.PI * 2;
    const n = Math.sin(a * 6 + orb.t * 4) * 0.5 + Math.sin(a * 11 - orb.t * 6) * 0.35 + Math.sin(a * 3 + orb.t * 2) * 0.15;
    const rad = 92 + n * 46 * orb.amp + 6 * orb.amp;
    const x = cx + Math.cos(a) * rad, y = cy + Math.sin(a) * rad;
    i ? g.lineTo(x, y) : g.moveTo(x, y);
  }
  g.closePath(); g.strokeStyle = col(0.95); g.lineWidth = 2.2; g.shadowColor = col(0.9); g.shadowBlur = 18; g.stroke(); g.shadowBlur = 0;
  // çekirdek
  const core = g.createRadialGradient(cx, cy, 0, cx, cy, 70);
  core.addColorStop(0, col(0.9)); core.addColorStop(0.4, col(0.35)); core.addColorStop(1, col(0));
  g.fillStyle = core; g.beginPath(); g.arc(cx, cy, 70 + orb.amp * 10, 0, Math.PI * 2); g.fill();
}

let lastFrame = 0;
function loop(ts) {
  if (!document.hidden && ts - lastFrame > (reduced ? 120 : 30)) { lastFrame = ts; drawOrb(); if (window.drawMap) window.drawMap(); }
  requestAnimationFrame(loop);
}

/* --------------------------------------------------------------- başlangıç */
(async function init() {
  connect();
  requestAnimationFrame(loop);
  try {
    const hist = await api("/api/history");
    for (const m of hist) addMsg(m.role === "user" ? "user" : "assistant", m.content, { kind: m.kind });
    if (!hist.length) addMsg("system", "JARVIS hazır. “Yarın 09.00’da derse gitmeyi hatırlat” veya “Günlük özet” yazın. Bas-konuş da aynı komutları anlar.");
    for (const t of await api("/api/tasks")) tasks.set(t.id, t);
    renderTasks();
    for (const d of (await api("/api/documents")).slice(0, 5).reverse()) addDocChip(d);
  } catch (e) { showError(e.message); }
})();
