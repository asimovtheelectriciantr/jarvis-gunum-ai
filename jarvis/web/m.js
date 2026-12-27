/* JARVIS mobil sayfası: eşleştirme, SOS, güvendeyim, konum paylaşımı, okuma yetkili sohbet. */
"use strict";
const $ = (id) => document.getElementById(id);
$("pairHost").textContent = location.host;
const KEY = "jarvis_device_token";
let token = null, me = null, watchId = null, lastSent = 0;
try { token = localStorage.getItem(KEY); } catch (e) { /* özel mod */ }
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const hm = (ts) => new Date(ts * 1000).toLocaleTimeString("tr-TR", { hour: "2-digit", minute: "2-digit" });

async function api(path, body) {
  const r = await fetch(path, { redirect:"error", cache:"no-store", method: body ? "POST" : "GET", headers: { "Content-Type": "application/json", "X-Device-Token": token || "" }, body: body ? JSON.stringify(body) : undefined });
  let d = null; try { d = await r.json(); } catch (e) { /* */ }
  if (r.status === 401 && token && path !== "/api/m/pair") { forget(); throw new Error("Eşleşme geçersiz; yeniden eşleştirin."); }
  if (!r.ok) throw new Error((d && d.error) || `HTTP ${r.status}`);
  if (!d) throw new Error("Oturumunuzu yenilemek için sunucu adresini yeniden açın.");
  return d;
}
function forget() { stopWatch(); me=null;
  for(const id of ["mTasks","mBrief","mStatus","mCity","chatOut","feed","who","sosInfo"]) $(id).replaceChildren();
  document.querySelectorAll(".owner").forEach(el=>el.hidden=true);
  token = null; try { localStorage.removeItem(KEY); } catch (e) { /* */ } show(); }

async function show() {
  $("pairView").hidden = !!token; $("mainView").hidden = !token;
  if (!token) return;
  try { me = await api("/api/m/me"); } catch (e) { $("who").textContent = e.message; return; }
  $("who").textContent = `${me.person} · ${me.role === "owner" ? "sahip" : "aile"}`;
  document.querySelectorAll(".owner").forEach((el) => el.hidden = me.role !== "owner");
  $("sosBox").hidden = !me.sos;
  if (me.sos) $("sosInfo").textContent = `${me.sos.person} · ${me.sos.source} · ${hm(me.sos.ts)}`;
  $("ciInfo").textContent = me.checkin ? `Kontrol saati: ${hm(me.checkin)}. Bu saate kadar “Güvendeyim”e dokun; dokunmazsan önce sana, sonra kişilerine haber verilir.` : "Kurulu kontrol yok.";
  const sharing = me.sharing_always || (me.sharing_until && me.sharing_until > Date.now() / 1000);
  $("shStart").disabled=$("shAlways").disabled=!me.location_enabled;
  $("shInfo").textContent = !me.location_enabled ? "Bilgisayarda konum gizlilik anahtarı kapalı." : me.sharing_always ? "Sürekli paylaşım etkin. Durdur ile kapatabilirsiniz." : sharing ? `Paylaşılıyor: ${hm(me.sharing_until)}'e kadar (bu sayfa açıkken).` : "Paylaşım kapalı.";
  if (me.location_enabled && sharing && watchId === null) startWatch();
  if (!me.location_enabled || !sharing) stopWatch();
  if (me.role === "owner") {loadFeed();loadDay();}

}

$("pairForm").onsubmit = async (e) => {
  e.preventDefault(); const f = e.target; $("pairErr").textContent = "";
  try {
    const r = await api("/api/m/pair", { code: f.elements.code.value, name: f.elements.namedItem("name").value, person: f.elements.person.value });
    f.reset();
    token = r.token; try { localStorage.setItem(KEY, token); } catch (err) { /* */ }
    show();
  } catch (err) { $("pairErr").textContent = err.message; }
};

/* SOS: 2 sn basılı tut */
(function () {
  const b = $("sosBtn"); let t = null;
  const go = () => { b.classList.add("arming"); if (navigator.vibrate) navigator.vibrate(60); t = setTimeout(sos, 2000); };
  const stop = () => { b.classList.remove("arming"); clearTimeout(t); };
  b.addEventListener("pointerdown", go); b.addEventListener("pointerup", stop); b.addEventListener("pointerleave", stop); b.addEventListener("pointercancel", stop);
})();
async function sos() {
  $("sosBtn").classList.remove("arming");
  if (navigator.vibrate) navigator.vibrate([200, 100, 200]);
  try { await api("/api/m/sos", { note: "" }); } catch (e) { alert("SOS gönderilemedi: " + e.message + "\n\nAcil durumda 112'yi doğrudan arayın."); }
  if(me?.location_enabled && confirm("SOS için bu cihazın konumu bir kez iletilsin mi?")) {lastSent = 0; sendPositionOnce();}
  show();
}
$("sosResolve").onclick = async () => { await api("/api/m/sos/resolve", {}); show(); };

/* güvendeyim */
$("ciSet").onclick = async () => { await api("/api/m/checkin", { minutes: Number($("ciMin").value) }); show(); };
$("ciOk").onclick = async () => { await api("/api/m/checkin", { ok: true }); show(); };

/* konum */
function post(pos) {
  const now = Date.now();
  if (now - lastSent < 20000) return;
  lastSent = now;
  api("/api/m/location", { lat: pos.coords.latitude, lon: pos.coords.longitude, accuracy: pos.coords.accuracy }).catch(() => {});
}
function startWatch() {
  if (!navigator.geolocation) { $("shInfo").textContent = "Bu tarayıcı konum vermiyor."; return; }
  watchId = navigator.geolocation.watchPosition(post, (err) => { $("shInfo").textContent = "Konum alınamadı: " + err.message + (location.protocol !== "https:" ? " (HTTPS gerekir — Tailscale adresini kullanın)" : ""); }, { enableHighAccuracy: true, maximumAge: 15000, timeout: 30000 });
}
function stopWatch() { if (watchId !== null) navigator.geolocation.clearWatch(watchId); watchId = null; }
function sendPositionOnce() { if (navigator.geolocation) navigator.geolocation.getCurrentPosition((p) => { lastSent = 0; post(p); }, () => {}, { enableHighAccuracy: true, timeout: 15000 }); }
$("shStart").onclick = async () => { await api("/api/m/share", { minutes: Number($("shMin").value) }); lastSent = 0; startWatch(); show(); };
$("shAlways").onclick = async () => { if(!confirm("Bu cihazın konumu, Durdur’a basana kadar sayfa açıkken paylaşılacak. Onaylıyor musunuz?"))return; await api("/api/m/share", { always: true }); lastSent = 0; startWatch(); show(); };
$("shStop").onclick = async () => { await api("/api/m/share", { stop: true }); stopWatch(); show(); };

/* sahip: sohbet ve olaylar */
$("chatForm").onsubmit = async (e) => {
  e.preventDefault(); const t = $("chatIn").value.trim(); if (!t) return;
  $("chatOut").textContent = "Düşünüyor…"; $("chatIn").value = "";
  try { const r = await api("/api/m/chat", { text: t }); $("chatOut").textContent = r.reply; } catch (err) { $("chatOut").textContent = err.message; }
};
function dateText(x){
  if(!x)return "Henüz alınmadı";
  const [ymd,tm]=x.split("T");return ymd.split("-").reverse().join(".")+" · "+tm.slice(0,5);
}
async function loadDay(){
  const before=token;
  try{
    const d=await api("/api/m/agenda");
    if(before!==token||me?.role!=="owner")return;
    $("mCity").textContent=d.city || "GÜNÜM";
    $("mStatus").textContent="Bilgisayar saati · "+dateText(d.now)+(d.hour?" · Özet "+d.hour:"");
    $("mTasks").innerHTML=d.entries.map(r=>`<article class="mItem ${r.pending?"due":""}"><small>${dateText(r.pending||r.due)} · ${esc(r.repeat)}</small><b>${esc(r.title)}</b>${r.checklist.map((x,i)=>"<div>"+(r.checked.includes(i)?"✓ ":"○ ")+esc(x)+"</div>").join("")}</article>`).join("")||'<p class="muted">Yaklaşan görev yok.</p>';
    const box=$("mBrief");
    const opened=new Set([...box.querySelectorAll("details[open]")].map(x=>x.dataset.key));
    box.innerHTML=d.sections.map(s=>`<details data-key="${s.key}" ${opened.has(s.key)?"open":""}><summary>${esc(s.name)}<small>${esc(s.note||dateText(s.at))}</small></summary>
        ${s.items.map(i=>`<article class="mItem">${esc(i.title)}<small>${esc(i.date)}</small><code>${esc(i.url)}</code></article>`).join("")}
        <small>Son alım · ${dateText(s.at)}</small></details>`).join("")||"Kaynak seçilmedi.";
  }catch(e){$("mStatus").textContent="Güncellenemedi · "+e.message;}
}
$("mRefresh").onclick=loadDay;
async function loadFeed() {
  try {
    const d = await api("/api/m/feed");
    $("feed").innerHTML = d.events.filter((e) => e.feed).slice(0, 25).map((e) => `<div class="k-${e.kind}"><time>${hm(e.ts)}</time>${e.kind === "simulation" ? "[SİM] " : ""}${esc(e.data.text || e.data.summary || e.data.error || e.data.message || e.type)}</div>`).join("") || '<p class="muted">Olay yok</p>';
  } catch (e) { /* */ }
}
$("ackBtn").onclick = () => api("/api/m/ack", {});
$("unpair").onclick = () => { if (confirm("Bu telefonun eşleşmesi silinsin mi?")) forget(); };
setInterval(() => { if (token && !document.hidden) show(); }, 15000);
document.addEventListener("visibilitychange", () => { if (!document.hidden && token) show(); });
show();
