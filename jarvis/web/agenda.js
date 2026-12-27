"use strict";
(() => {
  let data, editing, current = "plan", rev = 0, seq = 0, dirty = false, debounce;
  const day = $("day"), scroll = day.querySelector(".dayScroll");
  const text = (id, value) => { $(id).textContent = value; };
  const date = x => x ? new Date(x).toLocaleString("tr-TR",{day:"numeric",month:"short",hour:"2-digit",minute:"2-digit"}) : "—";
  const local = d => new Date(+d - d.getTimezoneOffset()*60000).toISOString().slice(0,16);
  const active = () => data.entries.filter(r => r.state === "active");
  const show = (s="",error=false) => {
    text("dayMsg",s); $("dayMsg").classList.toggle("problem",error);
    if (s && !day.open && error) showError(s);
  };
  const setPage = key => {
    current = key;
    for (const b of $("dayTabs").children) {
      b.classList.toggle("active",b.dataset.page===key);
      $(b.dataset.page).hidden = b.dataset.page!==key;
    }
    scroll.scrollTop=0; show();
  };
  const open = key => {
    if (!day.open) day.showModal();
    setPage(key); load({action:"search"});
  };
  $("dayTabs").onclick = e => { if(e.target.dataset.page) setPage(e.target.dataset.page); };
  $("dayClose").onclick = () => day.close();
  $("openDay").onclick = $("peekPlan").onclick = () => open("plan");
  $("quickNews").onclick = () => open("news");
  $("quickPlan").onclick = () => { open("plan"); $("planTitle").focus(); };
  const templates = [
    ["Günü planla","daily",""],["Ders çalış","weekdays","Ödevleri kontrol et\nDers notlarını gözden geçir"],
    ["Randevuya hazırlan","once","Saat ve adresi kontrol et"],
    ["Yolculuk öncesi kontrol","once","Kimlik / pasaport\nBilet ve rezervasyon\nGerekli belgeler\nŞarj cihazı"]
  ];
  function fill(r=null) {
    editing=r;
    text("planMode",r ? "Düzenle · #"+r.id : "Yeni hatırlatıcı");
    $("planTitle").value = r?.title || "";
    $("planRepeat").value = r?.rhythm || "once";
    $("planList").value = r?.checklist.join("\n") || "";
    $("planWhen").value = r?.due?.slice(0,16) || local(new Date(Date.now()+3600000));
    $("planSamples").hidden = !!r;
  }
  fill();
  $("planForm").onreset = () => setTimeout(()=>fill(),0);
  Array.from($("planSamples").children).forEach((b,i)=> b.onclick=()=>{
    [$("planTitle").value,$("planRepeat").value,$("planList").value]=templates[i];
    $("planWhen").focus();
  });
  $("planForm").onsubmit = async e => {
    e.preventDefault();
    $("planSave").disabled=true;
    const ok=await load({action:editing?"edit":"add",id:editing?.id,revision:editing?.revision,
      title:$("planTitle").value,when:$("planWhen").value,rhythm:$("planRepeat").value,
      checklist:$("planList").value.split("\n").map(x=>x.trim()).filter(Boolean)});
    if(ok){fill();show("Hatırlatıcı kaydedildi.");}
    $("planSave").disabled=false;
  };
  function entry(r) {
    return `<article class="taskCard ${r.pending?"waiting":""}" data-id="${r.id}">
      <small>${r.pending?"BEKLİYOR · ":""}${date(r.pending || r.due)} · ${r.repeat} · #${r.id}</small>
      <strong>${esc(r.title)}</strong>
      ${r.pending && r.due?`<small>Sonraki · ${date(r.due)}</small>`:""}
      ${r.checklist.map((s,i)=>`<label class="line"><input type="checkbox" value="${i}" ${r.checked.includes(i)?"checked":""}>${esc(s)}</label>`).join("")}
      <div class="taskActions"><button data-act="done">${r.rhythm==="once"?"Tamamla":"Bu tekrarı tamamla"}</button>
      <button data-act="snooze">Ertele</button><button data-act="edit">Düzenle</button><button data-act="cancel">İptal et</button></div>
    </article>`;
  }
  function record(e) {
    const id=Number(e.target.closest("[data-id]")?.dataset.id);
    return data.entries.find(r=>r.id===id);
  }
  $("planItems").onchange = async e => {
    const r=record(e);
    const checked=Array.from(e.target.closest("article").querySelectorAll("input:checked"),i=>Number(i.value));
    await load({action:"check",id:r.id,revision:r.revision,checked});
  };
  $("planItems").onclick = async e => {
    const action=e.target.dataset.act;
    if (!action) return;
    const r=record(e);
    if(action==="edit"){fill(r);$("planTitle").focus();return;}
    if(action==="cancel"&&!confirm("Bu hatırlatıcı ve gelecek tekrarları iptal edilsin mi?")) return;
    if(action==="snooze"){
      $("delayInput").value="10";
      $("delay").showModal();
      $("applyDelay").onclick=async()=>{
        if(!$("delayInput").reportValidity())return;
        $("delay").close();
        await load({action,id:r.id,revision:r.revision,minutes:Number($("delayInput").value)});
      };
      return;
    }
    await load({action,id:r.id,revision:r.revision});
    if(editing?.id===r.id)fill();
  };
  $("delayClose").onclick=()=>$("delay").close();
  $("alerts").onclick=e=>{
    const id=Number(e.target.dataset.seen);
    if(id) load({action:"seen",id});
    else open(e.target.closest("[data-view]")?.dataset.view || "plan");
  };
  const choice=(k,label,on)=>`<label class="line"><input type="checkbox" value="${k}" ${on?"checked":""}>${esc(label)}</label>`;
  const checked=id=>Array.from($(id).querySelectorAll("input:checked"),b=>b.value);
  function regions(){
    const city=$("dayCity").value, enabled=checked("newsSources");
    for(const b of $("regionAlerts").querySelectorAll("input")){
      b.disabled=!city || !enabled.includes(b.value) || (b.value==="town" && city!=="Kahramanmaraş");
      if(b.disabled)b.checked=false;
    }
  }
  function settings(){
    const o=data.options; rev=o.version;
    $("newsSources").innerHTML=Object.entries(data.sources).map(([k,v])=>choice(k,v,o.enabled.includes(k))).join("");
    $("regionAlerts").innerHTML=["roads","local","town"].map(k=>choice(k,data.sources[k],o.alerts.includes(k))).join("");
    $("dayCity").innerHTML='<option value="">İl seçilmedi</option>'+data.cities.map(c=>`<option>${esc(c)}</option>`).join("");
    $("dayCity").value=o.city; $("dayHour").value=o.hour;
    $("dayDaily").checked=o.daily; $("dayPhone").checked=o.mobile;
    text("phoneHint",(data.notify?"Kanal açık. ":"Kanal kapalı. Kurulum → Telefon ve Bildirim bölümünden etkinleştirebilirsiniz. ")+"Yalnız bildirim türü gönderilir. Sessiz saatler ve sınırlar geçerlidir.");
    regions();
  }
  $("daySettings").oninput=()=>{dirty=true;regions();};
  $("daySettings").onsubmit=async e=>{
    e.preventDefault();
    const ok=await load({action:"settings",version:rev,enabled:checked("newsSources"),
      alerts:checked("regionAlerts"),city:$("dayCity").value,hour:$("dayHour").value,
      daily:$("dayDaily").checked,mobile:$("dayPhone").checked});
    if(ok){ dirty=false;settings();setPage("news");show("Kaydedildi. Yayınları almak için Şimdi yenile’yi seçin."); }
  };
  $("newsSearch").onsubmit=e=>{e.preventDefault();load({action:"search"});};
  $("dayQuery").onsearch=()=>load({action:"search"});
  $("newsReload").onclick=async()=>{
    $("newsReload").disabled=true; show("Seçili yayınlar okunuyor…");
    if(await load({action:"refresh"}))show("Kontrol tamamlandı. Her kaynağın durumunu aşağıda görebilirsiniz.");
    $("newsReload").disabled=false;
  };
  function news(rows){
    const tasks=rows.slice(0,4).map(r=>`<span>${date(r.pending||r.due)} · ${esc(r.title)}</span>`).join("");
    $("summaryStrip").innerHTML=`<b>${esc(data.city||"İl seçilmedi")} · ${data.hour?"Her gün "+data.hour:"Otomatik özet kapalı"}</b>${tasks || "<span>Yaklaşan görev yok.</span>"}`;
    const docs=data.documents.map(d=>`<article><small>Yerel · ${esc(d.source)}</small><strong>${esc(d.title)}</strong>${esc(d.snippet)}</article>`).join("");
    $("dayNews").innerHTML=docs+data.sections.map(s=>`<article><h4>${esc(s.name)}</h4>
      <small>${s.at?"Son veri alımı · "+date(s.at):"Bekleniyor"}${s.tried!==s.at?" · Deneme "+date(s.tried):""}</small>
      ${s.note?`<p class="note">${esc(s.note)}</p>`:""}
      ${s.items.map(i=>`<div class="headline">${esc(i.title)}<small>${esc(i.date)}</small>
      <details><summary>Kaynak · ${esc(new URL(i.url).hostname)}</summary><code>${esc(i.url)}</code><button type="button" data-copy="${esc(i.url)}">Adresi kopyala</button></details></div>`).join("")}
      ${s.count>s.items.length?`<small>${s.count} kayıttan ${s.items.length} tanesi gösteriliyor. Aramayla daraltabilirsiniz.</small>`:""}
      ${s.key==="roads"?"<small>İl adına göre KGM kayıtları. Tüm kazalar ve ilçe yolları kapsanmayabilir.</small>":""}
      ${s.key==="fx"?"<small>Gösterge kurları · yatırım tavsiyesi içermez.</small>":""}
      </article>`).join("") || "Yayın seçmek için Tercihler’i açın.";
  }
  $("dayNews").onclick=async e=>{
    if(e.target.dataset.copy){
      try{await navigator.clipboard.writeText(e.target.dataset.copy);e.target.textContent="Kopyalandı";}
      catch{show("Adres metnini seçip kopyalayabilirsiniz.");}
    }
  };
  function render(){
    const rows=active(), first=rows[0], old=data.entries.filter(r=>r.state!=="active");
    text("dayDate",new Date(data.now).toLocaleDateString("tr-TR",{weekday:"long",day:"numeric",month:"long"}));
    text("peekPlan",first?date(first.pending||first.due)+" · "+first.title:"Ajandayı aç");
    text("planCount",rows.length+" aktif");
    $("planItems").innerHTML=rows.map(entry).join("")||'<div class="dayEmpty"><strong>Henüz bir plan yok</strong>Bir şablon seçin veya sohbetten “20 dakika sonra mola vermeyi hatırlat” deyin.</div>';
    $("planOld").innerHTML=old.map(r=>`<p>${r.state==="done"?"Tamamlandı":"İptal"} · ${esc(r.title)}</p>`).join("")||"Kayıt yok.";
    $("alerts").hidden=!data.unread.length;
    $("alerts").innerHTML=data.unread.map(a=>`<div class="alertItem"><button data-view="${a.rid?"plan":"news"}">${esc(a.label)} · ${esc(a.detail)}</button><button data-seen="${a.id}">Gördüm</button></div>`).join("");
    news(rows); if(!dirty)settings();
  }
  async function load(body){
    const n=++seq;
    try {
      const response=await api("/api/agenda",body?{body:{...body,query:$("dayQuery").value}}:{});
      if(n===seq){data=response;render();}
      else if(body?.action==="refresh")await load({action:"search"});
      return true;
    } catch(e){ if(body && body.action!=="search") await load({action:"search"}); show(e.message,true); return false; }
  }
  window.agendaHandle=evt=>{
    if(!["agenda_changed","agenda_alert"].includes(evt.type))return;
    clearTimeout(debounce); debounce=setTimeout(()=>load({action:"search"}),240);
  };
  window.agendaReconnect=()=>{ if(data)load({action:"search"}); };
  load().then(ok=>{
    if(ok&&data&&!data.options.configured&&!data.unread.length&&!document.querySelector("dialog[open]")){
      day.showModal();setPage("prefs");
      show("Hoş geldiniz. İzinleriniz değişmez. Otomatik okuma kapalı başlayacak. Tercihlerinizi kaydedin veya kapatarak devam edin.");
    }
  });
})();
