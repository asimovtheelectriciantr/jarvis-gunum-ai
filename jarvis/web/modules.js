/* JARVIS 0.2 — God's Eye haritası, kameralar, cihazlar, SOS ve Kurulum penceresi. */
"use strict";

/* ================================================================ God's Eye */
const GE = { z: 12, lat: 41.015, lon: 28.979, tiles: new Map(), data: null, dirty: true, failed: 0, loaded: 0, sim: new Map(), init: false };
const TS = 256;
const lon2x = (lon, z) => ((lon + 180) / 360) * TS * 2 ** z;
const lat2y = (lat, z) => { const r = (lat * Math.PI) / 180; return ((1 - Math.log(Math.tan(r) + 1 / Math.cos(r)) / Math.PI) / 2) * TS * 2 ** z; };
const x2lon = (x, z) => (x / (TS * 2 ** z)) * 360 - 180;
const y2lat = (y, z) => { const n = Math.PI - (2 * Math.PI * y) / (TS * 2 ** z); return (180 / Math.PI) * Math.atan(0.5 * (Math.exp(n) - Math.exp(-n))); };
const mPerPx = (lat, z) => (156543.03392 * Math.cos((lat * Math.PI) / 180)) / 2 ** z;

function tile(z, x, y) {
  const n = 2 ** z; x = ((x % n) + n) % n;
  if (y < 0 || y >= n) return null;
  const key = `${z}/${x}/${y}`;
  let t = GE.tiles.get(key);
  if (!t && GE.permitted && GE.data && GE.data.tile_url) {
    t = new Image();
    t.onload = () => { GE.loaded++; GE.dirty = true; };
    t.onerror = () => { GE.failed++; t.bad = true; GE.dirty = true; };
    t.src = GE.data.tile_url.replace("{z}", z).replace("{x}", x).replace("{y}", y);
    GE.tiles.set(key, t);
    if (GE.tiles.size > 400) GE.tiles.delete(GE.tiles.keys().next().value);
  }
  return t;
}

window.drawMap = function drawMap() {
  const c = $("mapCanvas");
  const r = c.getBoundingClientRect();
  const dpr = window.devicePixelRatio || 1;
  const W = Math.round(r.width * dpr), H = Math.round(r.height * dpr);
  if (!W || !H) return;
  if (c.width !== W || c.height !== H) { c.width = W; c.height = H; GE.dirty = true; }
  if (!GE.dirty) return;
  GE.dirty = false;
  const g = c.getContext("2d");
  g.setTransform(dpr, 0, 0, dpr, 0, 0);
  const w = r.width, h = r.height, z = GE.z;
  const cx = lon2x(GE.lon, z), cy = lat2y(GE.lat, z);
  const ox = cx - w / 2, oy = cy - h / 2;
  g.fillStyle = "#06101a"; g.fillRect(0, 0, w, h);
  for (let tx = Math.floor(ox / TS); tx <= Math.floor((ox + w) / TS); tx++) {
    for (let ty = Math.floor(oy / TS); ty <= Math.floor((oy + h) / TS); ty++) {
      const t = tile(z, tx, ty);
      const px = tx * TS - ox, py = ty * TS - oy;
      if (t && t.complete && !t.bad && t.naturalWidth) g.drawImage(t, px, py, TS, TS);
      else { g.strokeStyle = "rgba(110,200,255,.08)"; g.strokeRect(px, py, TS, TS); }
    }
  }
  // koyu tema: karoları karart
  g.fillStyle = "rgba(4,10,18,.45)"; g.fillRect(0, 0, w, h);
  const P = (lat, lon) => [lon2x(lon, z) - ox, lat2y(lat, z) - oy];
  const d = GE.data || {};
  for (const f of d.geofences || []) {
    const [x, y] = P(f.lat, f.lon), rad = f.radius_m / mPerPx(f.lat, z);
    g.beginPath(); g.arc(x, y, Math.max(3, rad), 0, Math.PI * 2);
    g.fillStyle = "rgba(62,230,154,.10)"; g.fill(); g.strokeStyle = "rgba(62,230,154,.7)"; g.lineWidth = 1.5; g.stroke();
    label(g, x, y - Math.max(3, rad) - 4, f.name, "#3ee69a");
  }
  for (const cam of d.cameras || []) {
    const [x, y] = P(cam.lat, cam.lon);
    g.fillStyle = "#4fd1ff"; g.fillRect(x - 4, y - 4, 8, 8); label(g, x + 8, y + 4, "📷 " + cam.name, "#bfe9ff");
  }
  const now = Date.now() / 1000;
  for (const l of d.locations || []) {
    if (l.trail && l.trail.length > 1) {
      g.beginPath(); l.trail.forEach((p, i) => { const [x, y] = P(p.lat, p.lon); i ? g.lineTo(x, y) : g.moveTo(x, y); });
      g.strokeStyle = "rgba(79,209,255,.45)"; g.lineWidth = 2; g.stroke();
    }
    const [x, y] = P(l.lat, l.lon);
    const acc = (l.accuracy_m || 0) / mPerPx(l.lat, z);
    if (acc > 4) { g.beginPath(); g.arc(x, y, acc, 0, Math.PI * 2); g.fillStyle = "rgba(79,209,255,.12)"; g.fill(); }
    const stale = now - l.ts > 900;
    g.beginPath(); g.arc(x, y, 6, 0, Math.PI * 2); g.fillStyle = stale ? "#7d93a8" : "#4fd1ff"; g.fill();
    g.strokeStyle = "#fff"; g.lineWidth = 1.5; g.stroke();
    label(g, x + 9, y - 6, `${l.name} · ${ago(l.ts)}${l.accuracy_m ? " · ±" + Math.round(l.accuracy_m) + " m" : ""}`, stale ? "#9fb0c0" : "#eaf7ff");
  }
  for (const s of GE.sim.values()) {
    const [x, y] = P(s.lat, s.lon);
    g.beginPath(); g.arc(x, y, 5, 0, Math.PI * 2); g.fillStyle = "#ff9f1c"; g.fill();
    label(g, x + 8, y - 6, `SİM · ${s.name}`, "#ff9f1c");
  }
  if (!d.location_enabled) banner(g, w, "Konum gizlilik anahtarı kapalı — konumlar gösterilmiyor");
  else if (GE.failed > 3 && !GE.loaded) banner(g, w, "Harita karoları yüklenemedi (internet bağlantısı?)");
};
function label(g, x, y, text, color) {
  g.font = "600 11px Consolas, monospace";
  const tw = g.measureText(text).width;
  g.fillStyle = "rgba(4,8,14,.75)"; g.fillRect(x - 3, y - 11, tw + 6, 15);
  g.fillStyle = color; g.fillText(text, x, y);
}
function banner(g, w, text) { g.fillStyle = "rgba(255,159,28,.15)"; g.fillRect(0, 0, w, 22); g.fillStyle = "#ffc24b"; g.font = "12px Segoe UI, sans-serif"; g.fillText(text, 8, 15); }
function ago(ts) { const m = Math.round((Date.now() / 1000 - ts) / 60); return m < 1 ? "şimdi" : m < 60 ? `${m} dk önce` : `${Math.round(m / 60)} sa önce`; }

async function loadMap(fit) {
  try {
    GE.data = await api("/api/map");
    if (!GE.init) { GE.init = true; GE.lat = GE.data.center[0]; GE.lon = GE.data.center[1]; GE.z = GE.data.zoom; fit = true; }
    if (fit) fitMap();
    const n = GE.data.locations.length;
    $("mapInfo").textContent = `${n} izinli konum · ${GE.data.geofences.length} güvenli bölge · ${GE.data.road_notices.detail}`;
    GE.dirty = true;
  } catch (e) { /* bağlantı çipi gösterir */ }
}
function fitMap() {
  const d = GE.data || {};
  const pts = [...(d.locations || []), ...(d.geofences || []), ...(d.cameras || []), ...GE.sim.values()];
  if (!pts.length) return;
  const lats = pts.map((p) => p.lat), lons = pts.map((p) => p.lon);
  GE.lat = (Math.min(...lats) + Math.max(...lats)) / 2; GE.lon = (Math.min(...lons) + Math.max(...lons)) / 2;
  const r = $("mapCanvas").getBoundingClientRect();
  for (GE.z = 17; GE.z > 3; GE.z--) {
    const dx = lon2x(Math.max(...lons), GE.z) - lon2x(Math.min(...lons), GE.z);
    const dy = lat2y(Math.min(...lats), GE.z) - lat2y(Math.max(...lats), GE.z);
    if (dx < r.width * 0.8 && dy < r.height * 0.8) break;
  }
  GE.dirty = true;
}
(function mapInteraction() {
  const c = $("mapCanvas");
  let drag = null;
  c.addEventListener("pointerdown", (e) => { drag = { x: e.clientX, y: e.clientY, cx: lon2x(GE.lon, GE.z), cy: lat2y(GE.lat, GE.z) }; c.setPointerCapture(e.pointerId); });
  c.addEventListener("pointermove", (e) => {
    if (!drag) return;
    GE.lon = x2lon(drag.cx - (e.clientX - drag.x), GE.z); GE.lat = y2lat(drag.cy - (e.clientY - drag.y), GE.z); GE.dirty = true;
  });
  c.addEventListener("pointerup", () => { drag = null; });
  c.addEventListener("wheel", (e) => { e.preventDefault(); GE.z = Math.max(2, Math.min(19, GE.z + (e.deltaY < 0 ? 1 : -1))); GE.dirty = true; }, { passive: false });
  $("allowTiles").onclick = () => {
    if (!GE.permitted && !confirm("Görüntülenen bölge harita sağlayıcısına iletilir. Bu oturumda izin verilsin mi?")) return;
    GE.permitted = !GE.permitted; GE.dirty = true; GE.tiles.clear();
    $("allowTiles").textContent = GE.permitted ? "Haritayı kapat" : "Harita yükle";
  };
  $("mapFit").addEventListener("click", fitMap);
  // Belediye/KGM siteleri panel içinde gömülmeye izin vermiyor; resmî sayfayı ayrı
  // JARVIS penceresinde (pencere yoksa tarayıcıda) açıyoruz — bu her zaman çalışır.
  async function openOfficial(ep, label) {
    try {
      const page = ep.includes("camera") ? GE.data?.public_cameras?.[0] : GE.data?.road_notices?.pages?.[0];
      if (!page || !confirm("Sistem tarayıcısında açılsın mı?\n" + page.url)) return;
      const r = await api(ep, { body: { index: 0 } });
      addMsg("system", `${label} ayrı pencerede açıldı${r && r.url ? `: ${r.url}` : ""}.`);
    } catch (e) { showError(e.message); }
  }
  $("cityCams").addEventListener("click", () => openOfficial("/api/public-cameras/open", "Kahramanmaraş Büyükşehir Belediyesi resmî şehir kameraları"));
  $("trafficBtn").addEventListener("click", () => openOfficial("/api/road-notices/open", "KGM resmî yol ve trafik duyuruları"));
  if ($("ccClose")) $("ccClose").addEventListener("click", () => { $("cityCamView").hidden = true; $("ccFrame").src = "about:blank"; $("panelMap").classList.remove("expanded"); GE.dirty = true; });
  $("mapExpand").addEventListener("click", () => { $("panelMap").classList.toggle("expanded"); GE.dirty = true; });
})();

/* ================================================================ kameralar */
let camKey = "";
function renderCameras(st) {
  const cam = (st.modules || {}).camera || {};
  const cams = cam.cameras || [];
  $("camSummary").textContent = cam.detail || "";
  const key = cams.map((c) => c.id).join(",") + "|" + (st.privacy || {}).camera;
  if (key !== camKey) {
    camKey = key;
    $("camGrid").innerHTML = cams.length ? cams.map((c) => `<figure class="cam-live" data-id="${c.id}">
      <img alt="${esc(c.name)}" src="/api/cameras/${c.id}/mjpeg?token=${encodeURIComponent(TOKEN)}">
      <figcaption><span>${esc(c.name)}</span><span class="st ${c.ok ? "ok" : "bad"}" data-st>${c.ok ? "CANLI" : "BAĞLI DEĞİL"}</span></figcaption></figure>`).join("")
      : `<div class="empty pad">${esc(cam.detail || "Kamera yok")}</div>`;
  } else {
    for (const c of cams) {
      const el = document.querySelector(`.cam-live[data-id="${c.id}"] [data-st]`);
      if (el) { el.className = "st " + (c.ok ? "ok" : "bad"); el.textContent = c.ok ? "CANLI" : "BAĞLI DEĞİL"; el.title = c.status; }
    }
  }
}
async function loadCamEvents() {
  try {
    const evs = await api("/api/cameras/events");
    $("camEvents").innerHTML = evs.slice(0, 12).map((e) => `<div class="cev${e.false_alarm ? " fa" : ""}">
      <time>${hhmm(e.ts)}</time><span class="badge k-inferred">ÇIKARIM</span>
      <span>${esc(e.camera)}: ${esc(e.text)}${e.confidence ? ` (güven %${Math.round(e.confidence * 100)})` : ""}</span>
      ${e.snapshot ? `<a href="/api/cameras/file/${e.snapshot}?token=${encodeURIComponent(TOKEN)}" target="_blank">görüntü</a>` : ""}
      ${e.clip ? `<a href="/api/cameras/file/${e.clip}?token=${encodeURIComponent(TOKEN)}" target="_blank">kayıt</a>` : ""}
      <button class="btn ghost mini" data-fa="${e.id}" data-v="${e.false_alarm ? 0 : 1}">${e.false_alarm ? "geri al" : "yanlış alarm"}</button></div>`).join("") || '<div class="empty pad">Kamera olayı yok</div>';
  } catch (e) { /* sessiz */ }
}
$("camEvents").addEventListener("click", async (e) => {
  const id = e.target.dataset.fa; if (!id) return;
  try {
    const r = await api(`/api/cameras/events/${id}/false-alarm`, { body: { value: e.target.dataset.v === "1" } });
    if (r.advice) addMsg("system", r.advice);
    loadCamEvents();
  } catch (err) { showError(err.message); }
});

/* ================================================================ cihazlar */
let lastStatus = null;
window.renderDevices2 = function () {
  const st = lastStatus; if (!st) return;
  const m = st.modules || {};
  const row = (name, mod) => { const [c, t] = ST_LABEL[mod.state] || ["ni", mod.state]; return `<li title="${esc(mod.detail || "")}"><span>${esc(name)}<small>${esc(mod.detail || "")}</small></span><span class="st ${c}">${t}</span></li>`; };
  let html = `<li><span>Bu bilgisayar</span><span class="st ok">ÇEVRİMİÇİ</span></li>`;
  html += row("Telefon bağlantısı", m.phone || {}) + row("Mobil bildirim", m.notify || {}) + row("ESP32-C3", m.esp32 || {}) + row("Hücresel modül", m.cellular || {});
  for (const [name, d] of ui.devices) if (d.kind === "simulation") html += `<li><span>${esc(name)} <small>±${d.accuracy_m} m</small></span><span class="st sim">SİM KONUM</span></li>`;
  $("devList").innerHTML = html;
};
window.onStatus = function (st) {
  lastStatus = st;
  renderDevices2(); renderCameras(st);
  setSos(st.sos);
};

/* ================================================================ SOS */
function setSos(s) {
  $("sosBanner").hidden = !s;
  document.body.classList.toggle("sos-on", !!s);
  if (s) $("sosText").textContent = `${s.person} · ${s.source} · ${new Date(s.ts * 1000).toLocaleTimeString("tr-TR")}`;
}
(function sosButton() {
  const b = $("btnSos"); let timer = null;
  const start = () => { b.classList.add("arming"); timer = setTimeout(async () => {
    b.classList.remove("arming");
    try { const r = await api("/api/sos", { body: { note: "" } }); addMsg("error", r.message + "\n" + r.emergency_hint); refreshStatus(); }
    catch (e) { showError(e.message); }
  }, 2000); };
  const cancel = () => { b.classList.remove("arming"); clearTimeout(timer); };
  b.addEventListener("pointerdown", start); b.addEventListener("pointerup", cancel); b.addEventListener("pointerleave", cancel);
})();
$("btnSosResolve").addEventListener("click", async () => { try { await api("/api/sos/resolve", { body: {} }); refreshStatus(); } catch (e) { showError(e.message); } });

/* ================================================================ olaylar */
window.moduleHandle = function (evt) {
  const d = evt.data;
  switch (evt.type) {
    case "location":
      if (evt.kind === "simulation") GE.sim.set(d.name, d); else loadMap();
      GE.dirty = true; break;
    case "camera_event": if (evt.kind !== "simulation") loadCamEvents(); break;
    case "sos": setSos(d); break;
    case "sos_resolved": setSos(null); break;
    case "geofence": case "phone_paired": case "location_share": case "esp32": case "cellular_status": refreshStatus(); break;
    case "simulation": if (!d.enabled) { GE.sim.clear(); GE.dirty = true; } break;
  }
};
async function loadSystem() {
  try {
    const d = await api("/api/system");
    const bar = (pct) => `<span class="meter"><i style="width:${Math.min(100, pct)}%"></i></span>`;
    let html = `<div class="sys-top"><b>${esc(d.host || "Bilgisayar")}</b> <span class="muted">${esc(d.os || "")}</span></div>`;
    html += `<div class="sys-row"><span>İşlemci (${d.cores || "?"} çekirdek)</span>${bar(d.cpu)}<b>%${Math.round(d.cpu)}</b></div>`;
    html += `<div class="sys-row"><span>Bellek ${d.mem_free_gb}/${d.mem_total_gb} GB boş</span>${bar(d.mem)}<b>%${Math.round(d.mem)}</b></div>`;
    for (const dk of d.disks || []) html += `<div class="sys-row"><span>Disk ${esc(dk.mount)} · ${dk.free_gb} GB boş</span>${bar(dk.pct)}<b>%${Math.round(dk.pct)}</b></div>`;
    const extra = [];
    if (d.battery != null) extra.push(`Pil %${d.battery}${d.charging ? " (şarjda)" : ""}`);
    extra.push(`Ağ ${d.net_up ? "bağlı" : "yok"}`);
    extra.push(`Açık ${d.uptime_h} saat`);
    if (d.defender) {
      if (d.defender.error) extra.push("Defender: durum okunamadı");
      else extra.push(`Defender: ${d.defender.antivirus && d.defender.realtime ? "açık ✓" : "DİKKAT, kapalı"}${d.defender.signature_age_days != null ? ` · imza ${d.defender.signature_age_days} gün` : ""}`);
    }
    html += `<div class="sys-extra">${extra.map(esc).join(" · ")}</div>`;
    $("sysInfo").innerHTML = html;
  } catch (e) { $("sysInfo").textContent = "Bilgisayar durumu alınamadı."; }
}
loadSystem();
setInterval(loadSystem, 10000);
setInterval(() => { refreshStatus(); }, 15000);
setInterval(() => { if (lastStatus && lastStatus.privacy.location) loadMap(); }, 30000);
loadMap(true); loadCamEvents();

/* ================================================================ Kütüphane */
$("btnLibrary").addEventListener("click", () => { $("dlgLibrary").showModal(); loadLibrary(); });
$("btnCloseLibrary").addEventListener("click", () => $("dlgLibrary").close());
const libMsg = (t) => { $("libMsg").textContent = t; };
async function loadLibrary() {
  try {
    const d = await api("/api/library");
    const s = d.stats;
    $("libSources").innerHTML = (d.sources || []).map((x) => `<li><span>${x.kind === "kiwix" ? "🌐" : "📁"} <b>${esc(x.label)}</b> <small>${esc(x.location)}</small>${x.kind === "folder" ? ` · ${x.docs} belge` : ""}</span>
      ${x.kind === "folder" ? `<button class="btn ghost mini" data-reindex="${x.id}">Yeniden tara</button>` : `<button class="btn ghost mini" data-kiwix="${x.id}" data-host="${esc(x.location)}">Wikipedia'da ara</button>`}
      <button class="btn danger mini" data-rmsrc="${x.id}">Kaldır</button></li>`).join("") || '<li class="muted">Henüz kaynak yok</li>';
    libMsg(`${s.folders} klasör · ${s.kiwix} Kiwix · ${s.chunks} aranabilir parça`);
    bindLib();
  } catch (e) { libMsg(e.message); }
}
function bindLib() {
  $("libSources").querySelectorAll("[data-reindex]").forEach((b) => b.onclick = async () => { try { await api(`/api/library/${b.dataset.reindex}/reindex`, { body: {} }); libMsg("Tarama başladı; Aktif Görevler'de ilerliyor."); } catch (e) { libMsg(e.message); } });
  $("libSources").querySelectorAll("[data-rmsrc]").forEach((b) => b.onclick = async () => { await api(`/api/library/${b.dataset.rmsrc}/remove`, { body: {} }); loadLibrary(); });
  $("libSources").querySelectorAll("[data-kiwix]").forEach((b) => b.onclick = async () => { try { if (!confirm("Yerel Kiwix açılsın mı? " + b.dataset.host)) return; await api("/api/library/kiwix-open", { body: { sid: Number(b.dataset.kiwix), term: $("libQuery").value } }); } catch (e) { libMsg(e.message); } });
}
async function libSearch() {
  const q = $("libQuery").value.trim();
  if (!q) return;
  $("libResults").innerHTML = '<div class="muted">Aranıyor…</div>';
  try {
    const d = await api("/api/library/search?q=" + encodeURIComponent(q));
    let html = (d.results || []).map((r) => `<div class="lib-hit"><b>${esc(r.title)}</b><div class="snip">${esc(r.snippet)}</div><div class="src">Kaynak: ${esc(r.source)}</div></div>`).join("");
    if (d.kiwix && d.kiwix.length) html += d.kiwix.map((k) => `<div class="lib-kiwix"><button class="btn ghost mini" data-kurl="${k.id}" data-host="${esc(k.home_url)}">🌐 ${esc(k.label)}'de aç: "${esc(q)}"</button></div>`).join("");
    $("libResults").innerHTML = html || '<div class="muted">Sonuç yok. Belge klasörü eklediysen "tara" bitmiş mi, bak.</div>';
    $("libResults").querySelectorAll("[data-kurl]").forEach((b) => b.onclick = async () => { if (confirm("Yerel Kiwix açılsın mı? " + b.dataset.host)) await api("/api/library/kiwix-open", {body:{sid:Number(b.dataset.kurl),term:q}}).catch(e=>libMsg(e.message)); });
  } catch (e) { $("libResults").innerHTML = `<div class="msg error">${esc(e.message)}</div>`; }
}
$("libSearchBtn").addEventListener("click", libSearch);
$("libQuery").addEventListener("keydown", (e) => { if (e.key === "Enter") libSearch(); });
$("libAddFolder").addEventListener("click", async () => {
  const path = $("libFolder").value.trim(); if (!path) return;
  libMsg("Klasör ekleniyor ve taranıyor…");
  try { await api("/api/library/folder", { body: { path } }); $("libFolder").value = ""; loadLibrary(); libMsg("Klasör eklendi; tarama Aktif Görevler'de sürüyor."); }
  catch (e) { libMsg(e.message); }
});
$("libAddKiwix").addEventListener("click", async () => {
  const url = $("libKiwix").value.trim(); if (!url) return;
  try { await api("/api/library/kiwix", { body: { url } }); $("libKiwix").value = ""; loadLibrary(); }
  catch (e) { libMsg(e.message); }
});

/* ================================================================ Kurulum */
let setupTab = "phone", schema = null;
$("btnSetup").addEventListener("click", async () => { $("dlgSetup").showModal(); renderSetup(); });
$("btnCloseSetup").addEventListener("click", () => { $("dlgSetup").close(); refreshStatus(); loadMap(); });
$("setupTabs").addEventListener("click", (e) => {
  const t = e.target.dataset.tab; if (!t) return;
  setupTab = t; for (const b of $("setupTabs").children) b.classList.toggle("active", b.dataset.tab === t);
  renderSetup();
});
const msg = (t, bad) => { $("setupMsg").textContent = t; $("setupMsg").style.color = bad ? "var(--bad)" : ""; };
async function saveSettings(changes) {
  try { await api("/api/settings", { body: { changes } }); msg("Kaydedildi."); refreshStatus(); return true; }
  catch (e) { msg("Hata: " + e.message, true); return false; }
}
function field(key, label, val, type = "text", extra = "") {
  if (type === "bool") return `<label class="chk"><input type="checkbox" data-key="${key}" ${val ? "checked" : ""}> ${label}</label>`;
  return `<label>${label}<input data-key="${key}" type="${type}" value="${esc(val ?? "")}" ${extra}></label>`;
}
function collect(root) {
  const ch = {};
  for (const el of root.querySelectorAll("[data-key]")) ch[el.dataset.key] = el.type === "checkbox" ? el.checked : el.type === "number" ? Number(el.value) : el.value;
  return ch;
}
async function renderSetup() {
  msg("");
  const body = $("setupBody");
  body.innerHTML = '<div class="empty">Yükleniyor…</div>';
  try {
    const { settings: S } = await api("/api/settings");
    if (setupTab === "phone") return renderPhone(body, S);
    if (["contacts", "geofences", "cameras"].includes(setupTab)) return renderEntities(body, setupTab, S);
    if (setupTab === "esp32") return renderEsp(body, S);
    if (setupTab === "cellular") return renderCell(body, S);
    if (setupTab === "memory") return renderMemory(body);
    if (setupTab === "deliveries") return renderDeliveries(body);
  } catch (e) { body.innerHTML = `<div class="msg error">${esc(e.message)}</div>`; }
}

async function renderPhone(body, S) {
  const [info, ninfo] = await Promise.all([api("/api/phone/info"), api("/api/notify/info")]);
  body.innerHTML = `
  <div class="cols">
   <section><h4>Mobil bildirim (ntfy)</h4>
    <p class="muted">Telefona ücretsiz <b>ntfy</b> uygulamasını kur → “+” → sunucu <code>${esc(ninfo.server)}</code>, konu:<br><code class="big">${esc(ninfo.topic)}</code><br>Konu adı gizli bir anahtar gibidir; kimseyle paylaşma.</p>
    <div class="form-grid" id="fNotify">
     ${field("notify.enabled", "Bildirimler açık", S["notify.enabled"], "bool")}
     ${field("notify.server", "Sunucu", S["notify.server"])}
     ${field("notify.family_topic", "Aile/SOS konusu (aile üyeleri abone olur)", S["notify.family_topic"])}
     ${field("notify.quiet_start", "Sessiz saat başlangıcı", S["notify.quiet_start"])}
     ${field("notify.quiet_end", "Sessiz saat bitişi", S["notify.quiet_end"])}
     ${field("notify.max_per_hour", "Saatlik en fazla", S["notify.max_per_hour"], "number")}
    </div>
    <div class="row"><button class="btn primary" id="saveNotify">Kaydet</button><button class="btn ghost" id="testNotify">Test bildirimi gönder</button><span class="st ${(ST_LABEL[ninfo.status.state] || ["ni"])[0]}">${esc(ninfo.status.detail)}</span></div>
   </section>
   <section><h4>Telefon bağlantısı</h4>
    <ol class="muted steps">
     <li>Özel HTTPS alan adını girip telefon bağlantısını kaydet.</li>
     <li>JARVIS’i <code>--web-port 8787</code> ile yeniden başlat. Cloudflare Access korumalı tüneli yalnızca bu porta bağla. Kurulum kılavuzunu izle.</li>
     <li>“Eşleştirme kodu” üret; telefonda <code>https://ADRES/m</code> aç, kodu gir.</li>
    </ol>
    <div class="form-grid" id="fPhone">
     ${field("phone.enabled", "Telefon bağlantısı açık", S["phone.enabled"], "bool")}
     ${field("phone.public_host", "Özel alan adı", S["phone.public_host"], "text", 'placeholder="asistan.example.com"')}
     ${field("phone.checkin_grace_minutes", "Güvendeyim ek süresi (dk)", S["phone.checkin_grace_minutes"], "number")}
    </div>
    <div class="row"><button class="btn primary" id="savePhone">Kaydet</button>
     <button class="btn ghost" data-pair="owner">Eşleştirme kodu (benim telefonum)</button>
     <button class="btn ghost" data-pair="family">Eşleştirme kodu (aile üyesi)</button></div>
    <div id="pairOut"></div>
    <p class="muted">Telefon adresi: ${info.url ? `<code>${esc(info.url)}</code>` : "Alan adı girilmedi"} · Aynı bilgisayardan deneme: <code>${esc(info.local_url)}</code></p>
    <h4>Eşleşmiş cihazlar</h4>
    <ul class="elist">${info.devices.map((d) => `<li><span><b>${esc(d.name)}</b> · ${esc(d.person)} · ${d.role === "owner" ? "sahip" : "aile"} · son görülme ${d.last_seen ? ago(d.last_seen) : "hiç"}${d.sharing_until ? " · konum paylaşıyor" : ""}</span><button class="btn danger mini" data-revoke="${d.id}">Kaldır</button></li>`).join("") || '<li class="muted">Yok</li>'}</ul>
   </section>
  </div>`;
  $("saveNotify").onclick = () => saveSettings(collect($("fNotify")));
  $("savePhone").onclick = async () => { if (await saveSettings(collect($("fPhone")))) renderSetup(); };
  $("testNotify").onclick = async () => { try { await api("/api/notify/test", { body: {} }); msg("Test bildirimi gönderildi. Telefonuna geldi mi?"); } catch (e) { msg("Gönderilemedi: " + e.message, true); } };
  body.querySelectorAll("[data-pair]").forEach((b) => b.onclick = async () => {
    try { const r = await api("/api/phone/pair-code", { body: { role: b.dataset.pair } });
      $("pairOut").innerHTML = `<div class="pair-code">${r.code}</div><p class="muted">${r.role === "owner" ? "Senin telefonun" : "Aile üyesi (yalnızca kendi konumu, SOS, güvendeyim)"} · 5 dakika geçerli, tek kullanımlık.</p>`;
    } catch (e) { msg(e.message, true); } });
  body.querySelectorAll("[data-revoke]").forEach((b) => b.onclick = async () => { await api(`/api/phone/devices/${b.dataset.revoke}/revoke`, { body: {} }); renderSetup(); });
}

async function renderEntities(body, kind, S) {
  schema = schema || await api("/api/entity-schema");
  const sc = schema[kind], items = await api(`/api/entities/${kind}`);
  const help = {
    contacts: "SOS'ta haber verilecek kişiler. SMS/arama yalnızca izin verdiğin kişilere ve hücresel modül hazırsa yapılır. 112 asla otomatik aranmaz.",
    geofences: "Güvenli bölge: eşleşmiş telefonlar konum paylaşırken giriş/çıkışta bildirim. Koordinatları haritada sağ tık > koordinat kopyala ile alabilirsin (OpenStreetMap).",
    cameras: "Kendi kameraların. USB kamera için 0, 1…; IP kamera için rtsp://kamera.example.com:554/stream1 gibi (parolayı adrese yazma, aşağıdaki alana yaz). Algılama kimlik tespiti yapmaz.",
  }[kind];
  const input = (n, f, v) => f.type === "bool" ? `<label class="chk"><input type="checkbox" name="${n}" ${v ? "checked" : ""}> ${f.label}</label>`
    : f.type === "enum" ? `<label>${f.label}<select name="${n}">${f.choices.map((c) => `<option ${c === v ? "selected" : ""}>${c}</option>`).join("")}</select></label>`
    : `<label>${f.label}${f.required ? " *" : ""}<input name="${n}" ${f.secret ? 'type="password" placeholder="(değiştirmek için yaz)"' : ""} value="${f.secret ? "" : esc(v ?? "")}"></label>`;
  let camExtra = "";
  if (kind === "cameras") camExtra = `<h4>Kamera kuralları</h4><div class="form-grid" id="fCam">
    ${field("camera.cooldown_seconds", "Aynı olay için bekleme (sn)", S["camera.cooldown_seconds"], "number")}
    ${field("camera.dwell_seconds", "Bulunma süresi eşiği (sn)", S["camera.dwell_seconds"], "number")}
    ${field("camera.retention_days", "Kayıt saklama (gün)", S["camera.retention_days"], "number")}
    ${field("camera.yolo_onnx", "İsteğe bağlı YOLOv8 .onnx yolu (boş = OpenCV HOG)", S["camera.yolo_onnx"])}
    </div><div class="row"><button class="btn primary" id="saveCam">Kuralları kaydet</button><span class="muted">Kamera paneli için soldaki “Kamera” anahtarı açık olmalı.</span></div>`;
  body.innerHTML = `<p class="muted">${help}</p>
    <div class="ent-list">${items.map((it) => `<form class="ent" data-id="${it.id}"><div class="form-grid">${Object.entries(sc).map(([n, f]) => input(n, f, it[n])).join("")}</div>
      <div class="row"><button class="btn primary mini" type="submit">Güncelle</button><button class="btn danger mini" type="button" data-del="${it.id}">Sil</button>
      ${kind === "contacts" ? `<button class="btn ghost mini" type="button" data-test="sms" data-cid="${it.id}">Test SMS</button><button class="btn ghost mini" type="button" data-test="call" data-cid="${it.id}">Test arama</button>` : ""}</div></form>`).join("")}</div>
    <h4>Yeni ekle</h4><form class="ent" id="entNew"><div class="form-grid">${Object.entries(sc).map(([n, f]) => input(n, f, f.default ?? "")).join("")}</div>
    <div class="row"><button class="btn primary" type="submit">Ekle</button></div></form>${camExtra}`;
  const formData = (form) => { const d = {}; for (const [n, f] of Object.entries(sc)) { const el = form.elements[n]; if (!el) continue; if (f.type === "bool") d[n] = el.checked; else if (el.value !== "") d[n] = el.value; } return d; };
  body.querySelectorAll("form.ent").forEach((form) => form.onsubmit = async (e) => {
    e.preventDefault();
    try {
      if (form.id === "entNew") await api(`/api/entities/${kind}`, { body: formData(form) });
      else await api(`/api/entities/${kind}/${form.dataset.id}`, { body: formData(form) });
      msg("Kaydedildi."); renderSetup(); loadMap();
    } catch (err) { msg(err.message, true); }
  });
  body.querySelectorAll("[data-del]").forEach((b) => b.onclick = async () => { await api(`/api/entities/${kind}/${b.dataset.del}`, { body: { _delete: true } }); renderSetup(); loadMap(); });
  body.querySelectorAll("[data-test]").forEach((b) => b.onclick = async () => {
    try { const r = await api("/api/cellular/test", { body: { contact_id: Number(b.dataset.cid), kind: b.dataset.test } }); msg(r.durum || r.hata || "İstek gönderildi"); }
    catch (e) { msg(e.message, true); } });
  if ($("saveCam")) $("saveCam").onclick = () => saveSettings(collect($("fCam")));
}

async function renderEsp(body, S) {
  const ports = await api("/api/serial-ports");
  const st = (lastStatus.modules || {}).esp32 || {};
  body.innerHTML = `<div class="cols"><section>
   <h4>ESP32-C3</h4>
   <ol class="muted steps"><li>Arduino IDE'de <code>firmware/esp32c3_jarvis/esp32c3_jarvis.ino</code> dosyasını aç.</li>
   <li>Kart: <b>ESP32C3 Dev Module</b> · Tools › <b>USB CDC On Boot: Enabled</b> · Yükle.</li>
   <li>Kartı USB ile tak, burada “Açık”ı işaretle. Port boşsa otomatik bulunur.</li>
   <li>Kart üstündeki BOOT düğmesine <b>2 sn</b> basılı tutmak SOS'tur; kısa basış konuşmayı keser.</li></ol>
   <div class="form-grid" id="fEsp">
    ${field("esp32.enabled", "Açık", S["esp32.enabled"], "bool")}
    ${field("esp32.simulate", "SİMÜLASYON (kart yokken dene)", S["esp32.simulate"], "bool")}
    <label>Port<select data-key="esp32.port"><option value="">Otomatik</option>${ports.map((p) => `<option ${p.device === S["esp32.port"] ? "selected" : ""} value="${esc(p.device)}">${esc(p.device)} — ${esc(p.description || "")}</option>`).join("")}</select></label>
   </div>
   <div class="row"><button class="btn primary" id="saveEsp">Kaydet ve bağlan</button></div>
   <p>Durum: <span class="st ${(ST_LABEL[st.state] || ["ni"])[0]}">${esc((ST_LABEL[st.state] || ["", st.state])[1])}</span> ${esc(st.detail || "")}</p>
   ${ports.length ? "" : '<p class="muted">Seri port bulunamadı (pyserial kurulu mu, kart takılı mı?).</p>'}
   <h4>LED testi</h4><div class="row">${["ok", "busy", "alert", "sos", "off"].map((m) => `<button class="btn ghost mini" data-led="${m}">${m}</button>`).join("")}</div>
  </section></div>`;
  $("saveEsp").onclick = async () => { await saveSettings(collect($("fEsp"))); setTimeout(renderSetup, 2500); };
  body.querySelectorAll("[data-led]").forEach((b) => b.onclick = async () => { try { await api("/api/esp32/led", { body: { mode: b.dataset.led } }); msg("Gönderildi: " + b.dataset.led); } catch (e) { msg(e.message, true); } });
}

async function renderCell(body, S) {
  const ports = await api("/api/serial-ports");
  const st = (lastStatus.modules || {}).cellular || {};
  body.innerHTML = `<section>
   <h4>Hücresel modül</h4>
   <p class="muted">LTE + VoLTE destekli bir modül önerilir (docs/DONANIM.md). Modülü bilgisayara USB ile tak; AT komut portunu seç. Modül, ESP32 kartının pininden beslenmemeli. Gelen SMS ve arayan numara komut sayılmaz. Arama yalnızca dikkat çekmek içindir (çaldırır); özet SMS ve bildirimle gider.</p>
   <div class="form-grid" id="fCell">
    ${field("cellular.enabled", "Açık", S["cellular.enabled"], "bool")}
    ${field("cellular.simulate", "SİMÜLASYON (modül yokken dene — hiçbir şey göndermez)", S["cellular.simulate"], "bool")}
    <label>AT portu<select data-key="cellular.port"><option value="">(seç)</option>${ports.map((p) => `<option ${p.device === S["cellular.port"] ? "selected" : ""} value="${esc(p.device)}">${esc(p.device)} — ${esc(p.description || "")}</option>`).join("")}</select></label>
    ${field("cellular.max_sms_per_hour", "Saatlik en fazla SMS", S["cellular.max_sms_per_hour"], "number")}
    ${field("cellular.max_calls_per_hour", "Saatlik en fazla arama", S["cellular.max_calls_per_hour"], "number")}
   </div>
   <div class="row"><button class="btn primary" id="saveCell">Kaydet ve bağlan</button><button class="btn ghost" id="cellRefresh">Durumu yenile</button></div>
   <p>Durum: <span class="st ${(ST_LABEL[st.state] || ["ni"])[0]}">${esc((ST_LABEL[st.state] || ["", st.state])[1])}</span> ${esc(st.detail || "")}</p>
   <p class="muted">Test SMS/arama: Kişiler sekmesinde, izin verilmiş kişinin yanındaki düğmeler. Her gönderim onay kartı ister.</p></section>`;
  $("saveCell").onclick = async () => { await saveSettings(collect($("fCell"))); setTimeout(renderSetup, 2500); };
  $("cellRefresh").onclick = async () => { await api("/api/cellular/refresh", { body: {} }); refreshStatus(); setTimeout(renderSetup, 500); };
}

async function renderMemory(body) {
  const items = await api("/api/memory");
  const cats = ["tercih", "proje", "kisi", "rutin", "genel"];
  const sel = (v) => `<select name="category">${cats.map((c) => `<option ${c === v ? "selected" : ""}>${c}</option>`).join("")}</select>`;
  body.innerHTML = `<p class="muted">JARVIS her konuşmada bu kayıtları bilir. Düzenleyebilir, sabitleyebilir, silebilirsin. Silinenler çöpe gider; oradan geri alınabilir veya kalıcı silinebilir.</p>
   <form class="mem-new" id="memNew">${sel("genel")}<input name="text" placeholder="Ör. Kahveyi şekersiz içerim" maxlength="500"><button class="btn primary">Ekle</button></form>
   <ul class="elist mem">${items.map((m) => `<li class="${m.deleted ? "deleted" : ""}" data-id="${m.id}">
     ${sel(m.category)}<input name="text" value="${esc(m.text)}" ${m.deleted ? "disabled" : ""}>
     <span class="muted">${m.source === "model" ? "JARVIS kaydetti" : "sen"}</span>
     ${m.deleted ? `<button class="btn ghost mini" data-a="restore">Geri al</button><button class="btn danger mini" data-a="purge">Kalıcı sil</button>`
       : `<label class="chk"><input type="checkbox" name="pinned" ${m.pinned ? "checked" : ""}> sabit</label><button class="btn ghost mini" data-a="save">Kaydet</button><button class="btn ghost mini" data-a="forget">Sil</button>`}</li>`).join("") || '<li class="muted">Kayıt yok</li>'}</ul>
   <div class="row"><button class="btn danger" id="memWipe">Tüm hafızayı kalıcı sil…</button></div>`;
  $("memNew").onsubmit = async (e) => { e.preventDefault(); const f = e.target; try { await api("/api/memory", { body: { text: f.text.value, category: f.category.value } }); renderSetup(); } catch (err) { msg(err.message, true); } };
  body.querySelectorAll("[data-a]").forEach((b) => b.onclick = async () => {
    const li = b.closest("li"), id = li.dataset.id, a = b.dataset.a;
    const payload = a === "save" ? { action: "update", text: li.querySelector("[name=text]").value, category: li.querySelector("[name=category]").value, pinned: li.querySelector("[name=pinned]").checked } : { action: a };
    try { await api(`/api/memory/${id}`, { body: payload }); renderSetup(); } catch (err) { msg(err.message, true); }
  });
  $("memWipe").onclick = async () => { $("dlgSetup").close(); await api("/api/data/wipe", { body: { scope: "memory" } }); };
}

async function renderDeliveries(body) {
  const rows = await api("/api/deliveries");
  body.innerHTML = `<p class="muted">Bildirim, SMS ve arama denemeleri. Başarısız olanlar burada görünür.</p><div class="audit">${rows.map((r) => `<div><span>${new Date(r.ts * 1000).toLocaleString("tr-TR")}</span><span>${esc(r.channel)} → ${esc(r.target)}</span><span>${esc(r.summary)}</span><span class="${/başarısız|gönderilmedi|yapılmadı/.test(r.outcome) ? "bad-t" : ""}">${esc(r.outcome)} (${r.attempts})</span></div>`).join("") || '<div class="empty">Kayıt yok</div>'}</div>`;
}
