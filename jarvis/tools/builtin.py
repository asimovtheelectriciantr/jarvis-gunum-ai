"""Aşama 1 araçları. Kabuk komutu çalıştıran veya dosya silen araç yoktur."""
from __future__ import annotations

import datetime as dt
from typing import TYPE_CHECKING

from ..permissions import Risk
from .registry import Param, ToolRegistry, ToolSpec

if TYPE_CHECKING:
    from ..app import App

GUNLER = ["Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar"]
AYLAR = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos",
         "Eylül", "Ekim", "Kasım", "Aralık"]


async def saat_tarih(app: "App") -> dict:
    now = dt.datetime.now().astimezone()
    return {"saat": now.strftime("%H:%M"),
            "tarih": f"{now.day} {AYLAR[now.month - 1]} {now.year}, {GUNLER[now.weekday()]}",
            "saat_dilimi": str(now.tzinfo)}


async def sistem_durumu(app: "App") -> dict:
    import psutil
    vm = psutil.virtual_memory()
    out = {"islemci_yuzde": psutil.cpu_percent(interval=0.3),
           "bellek_yuzde": vm.percent,
           "bellek_bos_gb": round(vm.available / 1e9, 1)}
    try:
        du = psutil.disk_usage(str(app.cfg.data_dir.anchor or "/"))
        out["disk_yuzde"] = du.percent
    except Exception:
        pass
    try:
        b = psutil.sensors_battery()
        if b:
            out["pil_yuzde"] = round(b.percent)
            out["sarjda"] = bool(b.power_plugged)
    except Exception:
        pass
    return out


async def belge_listele(app: "App") -> dict:
    return {"belgeler": [{"id": d["id"], "ad": d["name"], "karakter": d["chars"]}
                         for d in app.storage.list_documents()[:15]]}


async def belge_ozetle(app: "App", belge_id: str, odak: str = "") -> dict:
    task = app.start_summary(belge_id, odak)
    return {"gorev_id": task.id, "durum": "özet görevi başlatıldı; bitince sohbete eklenecek"}


SETTABLE = {"sesli_cevap": ("voice.speak_replies", {"acik": True, "kapali": False}),
            "ayrinti": ("assistant.verbosity", {"kisa": "kisa", "normal": "normal",
                                                "ayrintili": "ayrintili"})}


async def ayar_degistir(app: "App", ayar: str, deger: str) -> dict:
    key, allowed = SETTABLE[ayar]
    if deger not in allowed:
        return {"ok": False, "hata": f"izinli değerler: {list(allowed)}"}
    old = app.cfg.get(key)
    app.cfg.set(key, allowed[deger])
    app.bus.publish("settings_changed", {"key": key}, source="tools")
    return {"ok": True, "ayar": ayar, "eski": old, "yeni": allowed[deger],
            "geri_al": "aynı araçla eski değere döndürülebilir"}


async def veri_sil(app: "App", kapsam: str) -> dict:
    counts = app.storage.wipe(kapsam)
    return {"ok": True, "silinen": counts}


def register_builtin(reg: ToolRegistry) -> None:
    reg.register(ToolSpec("saat_tarih", "Şu anki saat ve tarih.", Risk.READ, saat_tarih))
    reg.register(ToolSpec("sistem_durumu", "Bilgisayarın işlemci, bellek, disk, pil durumu.",
                          Risk.READ, sistem_durumu))
    reg.register(ToolSpec("belge_listele", "Yüklenmiş belgeleri listeler.", Risk.READ,
                          belge_listele, capability="files"))
    reg.register(ToolSpec(
        "belge_ozetle", "Yüklenmiş bir belgeyi arka planda özetler.", Risk.READ, belge_ozetle,
        {"belge_id": Param("string", required=True, max_len=40),
         "odak": Param("string", "isteğe bağlı odak konusu", max_len=200)},
        capability="files"))
    reg.register(ToolSpec(
        "ayar_degistir", "Asistan ayarını değiştirir (geri alınabilir).", Risk.REVERSIBLE,
        ayar_degistir,
        {"ayar": Param("string", required=True, enum=list(SETTABLE)),
         "deger": Param("string", required=True, max_len=20)},
        summarize=lambda a: f"'{a['ayar']}' ayarını '{a['deger']}' yap"))
    reg.register(ToolSpec(
        "veri_sil", "Konuşma geçmişini, belgeleri veya işlem kaydını KALICI olarak siler.",
        Risk.CRITICAL, veri_sil,
        {"kapsam": Param("string", required=True,
                         enum=["history", "documents", "audit", "memory", "locations",
                               "camera", "all"])},
        summarize=lambda a: {"history": "Tüm konuşma geçmişini", "documents": "Yüklenen "
                             "tüm belgeleri", "audit": "İşlem kaydını", "memory": "Kalıcı hafızayı",
                             "locations": "Konum geçmişini",
                             "camera": "Kamera olay kayıtlarını",
                             "all": "TÜM yerel verileri"}[a["kapsam"]]
        + " kalıcı olarak sil (geri alınamaz)"))


# ---------------------------------------------------------------- Sürüm 0.2 araçları
async def hafiza_kaydet(app: "App", metin: str, kategori: str = "genel") -> dict:
    m = app.memory.add(metin, kategori, source="model")
    app.bus.publish("memory_changed", {"text": f"Hafızaya eklendi: {m['text'][:80]}"},
                    source="memory", feed=True)
    return {"ok": True, "id": m["id"], "geri_al": "hafiza_unut ile silinebilir"}


async def hafiza_ara(app: "App", sorgu: str) -> dict:
    return {"sonuclar": [{"id": m["id"], "kategori": m["category"], "metin": m["text"]}
                         for m in app.memory.search(sorgu)]}


async def hafiza_unut(app: "App", id: int) -> dict:
    ok = app.memory.forget(id)
    if ok:
        app.bus.publish("memory_changed", {"text": f"Hafıza kaydı #{id} çöpe taşındı "
                                           "(geri alınabilir)"}, source="memory", feed=True)
    return {"ok": ok}


async def bildirim_gonder(app: "App", baslik: str, mesaj: str) -> dict:
    return await app.notifier.send(baslik, mesaj, tags=["robot"])


async def sms_gonder(app: "App", kisi: str, metin: str) -> dict:
    c = app.entities.find_contact(kisi)
    if not c:
        return {"ok": False, "hata": f"'{kisi}' kişiler listesinde yok"}
    return await app.cellular.send_sms(c, metin)


async def arama_yap(app: "App", kisi: str) -> dict:
    c = app.entities.find_contact(kisi)
    if not c:
        return {"ok": False, "hata": f"'{kisi}' kişiler listesinde yok"}
    return await app.cellular.ring(c)


async def konum_durumu(app: "App") -> dict:
    import time as _t
    if not app.privacy()["location"]:
        return {"ok": False, "hata": "konum kapalı"}
    return {"konumlar": [{"kisi": l["name"], "enlem": round(l["lat"], 5),
                          "boylam": round(l["lon"], 5), "dogruluk_m": l["accuracy_m"],
                          "dakika_once": int((_t.time() - l["ts"]) / 60)}
                         for l in app.phone.latest_locations()]}


async def kamera_olaylari(app: "App", adet: int = 5) -> dict:
    if not app.privacy()["camera"]:
        return {"ok": False, "hata": "kamera kapalı"}
    return {"olaylar": [{"kamera": e["camera"], "olay": e["text"], "zaman": e["ts"],
                         "yanlis_alarm": bool(e["false_alarm"])}
                        for e in app.cameras.events(adet)]}


async def cihaz_durumu(app: "App") -> dict:
    s = app.status()["modules"]
    return {k: {"durum": v["state"], "ayrinti": v.get("detail", "")} for k, v in s.items()}


async def kutuphane_ara(app: "App", sorgu: str) -> dict:
    res = app.library.search(sorgu, limit=8)
    return {"bulunan": [{"baslik": r["title"], "kaynak": r["source"], "alinti": r["snippet"]}
                        for r in res["results"]],
            "kiwix": [k["label"] for k in res["kiwix"]],
            "not": "Alıntılar çevrimdışı kütüphandendir; kullanıcıya kaynak başlığıyla sun."}


def register_v02(reg: ToolRegistry) -> None:
    from ..memory import CATEGORIES
    reg.register(ToolSpec("hafiza_kaydet", "Kullanıcı hakkında kalıcı bilgi kaydeder.",
                          Risk.REVERSIBLE, hafiza_kaydet,
                          {"metin": Param("string", required=True, max_len=500),
                           "kategori": Param("string", enum=list(CATEGORIES))}))
    reg.register(ToolSpec("hafiza_ara", "Kalıcı hafızada arar.", Risk.READ, hafiza_ara,
                          {"sorgu": Param("string", required=True, max_len=200)}))
    reg.register(ToolSpec("hafiza_unut", "Hafıza kaydını çöpe taşır (geri alınabilir).",
                          Risk.REVERSIBLE, hafiza_unut,
                          {"id": Param("integer", required=True, minimum=1)}))
    reg.register(ToolSpec("bildirim_gonder", "Kullanıcının KENDİ telefonuna bildirim gönderir.",
                          Risk.SENSITIVE, bildirim_gonder,
                          {"baslik": Param("string", required=True, max_len=100),
                           "mesaj": Param("string", required=True, max_len=1000)},
                          capability="network",
                          summarize=lambda a: f"Telefonuna bildirim: “{a['baslik']}” — "
                                              f"{a['mesaj'][:120]}"))
    reg.register(ToolSpec("sms_gonder", "Kişiler listesindeki izinli birine SMS gönderir.",
                          Risk.SENSITIVE, sms_gonder,
                          {"kisi": Param("string", required=True, max_len=40),
                           "metin": Param("string", required=True, max_len=300)},
                          summarize=lambda a: f"{a['kisi']} kişisine SMS: “{a['metin']}”"))
    reg.register(ToolSpec("arama_yap", "İzinli bir kişiyi dikkat çekmek için çaldırır.",
                          Risk.SENSITIVE, arama_yap,
                          {"kisi": Param("string", required=True, max_len=40)},
                          summarize=lambda a: f"{a['kisi']} kişisini telefonla ara (çaldır)"))
    reg.register(ToolSpec("konum_durumu", "İzinli cihazların son konumları.", Risk.READ,
                          konum_durumu, capability="location"))
    reg.register(ToolSpec("kamera_olaylari", "Son kamera olayları.", Risk.READ,
                          kamera_olaylari, {"adet": Param("integer", minimum=1, maximum=20)},
                          capability="camera"))
    reg.register(ToolSpec("cihaz_durumu", "Telefon, ESP32, hücresel modül, kamera, bildirim "
                          "modüllerinin gerçek durumu.", Risk.READ, cihaz_durumu))
    reg.register(ToolSpec("kutuphane_ara", "Çevrimdışı bilgi kütüphanesinde (kullanıcının "
                          "kendi belgeleri ve arşivleri) tam metin arama yapar.", Risk.READ,
                          kutuphane_ara, {"sorgu": Param("string", required=True, max_len=200)},
                          capability="files"))
