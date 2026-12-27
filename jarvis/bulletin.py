"""Yerel bülten, kaynak bazında son başarılı sonuç ve bölgesel bildirimler."""
import asyncio
import json
import logging
import re
from datetime import timedelta

from .agenda import alert, parse_time, stamp
from .permissions import Risk
from .sources import CENTERS, REGIONAL, SOURCES, fold, read_source

DEFAULT = dict(city="", daily=False, hour="08:00", mobile=False, alerts=[],
               enabled=["tr", "world", "tech", "fx", "weather", "roads", "local", "town"],
               configured=False, version=0)
REGION_ALERTS = {"roads", "local", "town"}
log = logging.getLogger(__name__)


def get(db, key, fallback=None):
    row = db.execute("SELECT payload FROM bulletin WHERE key=?", (key,)).fetchone()
    return json.loads(row[0]) if row else fallback


def put(db, key, value):
    db.execute("INSERT INTO bulletin(key,payload) VALUES(?,?) "
               "ON CONFLICT(key) DO UPDATE SET payload=excluded.payload",
               (key, json.dumps(value, ensure_ascii=False)))


def support(key, o):
    if key in REGIONAL and not o["city"]:
        return "Önce bir il seçin."
    if key == "town" and o["city"] != "Kahramanmaraş":
        return "Belediye yayını sadece Kahramanmaraş için var."
    return ""


class Bulletin:
    def __init__(self, app):
        self.app = app
        self.storage = app.storage
        self.reader = read_source
        self.lock = asyncio.Lock()

    def value(self, key, fallback=None):
        rows = self.storage.query("SELECT payload FROM bulletin WHERE key=?", (key,))
        return json.loads(rows[0]["payload"]) if rows else fallback

    def options(self):
        return self.value("options", DEFAULT.copy())

    def configure(self, data):
        with self.storage.transaction() as db:
            old = get(db, "options", DEFAULT)
            if data.get("version") != old["version"]:
                raise ValueError("Tercihler değişti. Yeniden açın.")
            o = {**old, **{k: data[k] for k in DEFAULT if k in data}}
            if (any(type(o[k]) is not bool for k in ("mobile", "daily"))
                    or not isinstance(o["city"], str) or (o["city"] and o["city"] not in CENTERS)
                    or not isinstance(o["hour"], str)
                    or not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", o["hour"])):
                raise ValueError("Şehir veya saat geçersiz.")
            for field, allowed in (("enabled", SOURCES), ("alerts", REGION_ALERTS)):
                v = o[field]
                if (not isinstance(v, list) or not all(isinstance(k, str) and k in allowed for k in v)
                        or len(set(v)) != len(v)):
                    raise ValueError("Kaynak seçimi geçersiz.")
            if any(k not in o["enabled"] or support(k, o) for k in o["alerts"]):
                raise ValueError("Uyarı için ili ve ilgili kaynağı etkinleştirin.")
            for k in SOURCES:
                if k not in o["enabled"] or (k in REGIONAL and o["city"] != old["city"]):
                    db.execute("DELETE FROM bulletin WHERE key=?", (k,))
                if k not in o["alerts"] or o["city"] != old["city"]:
                    db.execute("DELETE FROM bulletin WHERE key=?", ("seen_" + k,))
            o.update(configured=True, version=old["version"] + 1)
            put(db, "options", o)
            put(db, "poll", "")
        self.app.bus.publish("agenda_changed", {}, source="bulletin")
        return o

    def allowed(self, capability):
        d = self.app.policy.evaluate("bulten", Risk.READ, capability, "user")
        return d.allowed and not d.needs_confirmation

    def view(self, query="", mobile=False):
        if not isinstance(query, str) or len(query) > 160:
            raise ValueError("Arama en fazla 160 karakter olabilir.")
        o, sections = self.options(), []
        terms = fold(query).split()
        for k, (name, _) in SOURCES.items():
            if k not in o["enabled"]:
                continue
            v = self.value(k, {})
            items = [i for i in v.get("items", []) if all(
                w in fold(name + " " + i["title"]) for w in terms)]
            note = support(k, o) or v.get("error", "")
            if not note and not v:
                note = "Henüz alınmadı."
            if not note and not items:
                note = "Eşleşme bulunamadı." if terms else "Kaynakta bu il için kayıt bulunamadı."
            if not note and self.app.agenda.now() - parse_time(v["at"]) > timedelta(hours=6):
                note = "Eski önbellek · yenileyin."
            sections.append(dict(key=k, name=name, note=note, at=v.get("at"), tried=v.get("tried"),
                                 items=items[:10 if terms else 5], count=len(items)))
        result = dict(entries=self.app.agenda.entries(not mobile), sections=sections,
                      city=o["city"], hour=o["hour"] if o["daily"] else "",
                      now=stamp(self.app.agenda.now()), documents=[])
        if mobile:
            return result
        result.update(options=o, cities=list(CENTERS), unread=self.app.agenda.unread(),
                      sources={k: v[0] for k, v in SOURCES.items()},
                      notify=bool(self.app.cfg.get("notify.enabled")))
        if terms and self.allowed("files"):
            result["documents"] = [
                {k: row[k] for k in ("title", "source", "snippet")}
                for row in self.app.library.search(query, 6)["results"]]
        return result

    async def refresh(self, region_only=False, daily=False):
        async with self.lock:
            o = self.options()
            now = self.app.agenda.now()
            today = now.date().isoformat()
            if daily and (not o["daily"] or self.value("daily") == today
                          or now.strftime("%H:%M") < o["hour"]):
                return
            keys = [k for k in o["enabled"] if not support(k, o)
                    and (not region_only or k in o["alerts"])]
            if not self.allowed("network"):
                raise ValueError("Ağ erişimi kapalı.")

            async def read(k):
                try:
                    return await asyncio.wait_for(asyncio.to_thread(self.reader, k, o["city"]), 15)
                except Exception:
                    return None

            results = await asyncio.gather(*(read(k) for k in keys))
            ready = []
            now = self.app.agenda.now()
            with self.storage.transaction() as db:
                if get(db, "options", DEFAULT) != o or not self.allowed("network"):
                    return
                for k, items in zip(keys, results):
                    if items is None:
                        old = get(db, k, {})
                        put(db, k, {**old, "tried": stamp(now), "error": "Alınamadı. " +
                                   ("Son başarılı kayıt gösteriliyor." if old.get("at") else "Veri yok.")})
                        continue
                    put(db, k, dict(items=items, at=stamp(now), tried=stamp(now)))
                    if k in o["alerts"]:
                        seen = get(db, "seen_" + k)
                        ids = [r.get("identity") or r["date"] + r["title"] for r in items]
                        if seen is not None:
                            fresh = [r for r, uid in zip(items, ids) if uid not in seen]
                            if fresh:
                                detail = f"{o['city']} · {len(fresh)} yeni kayıt · " + fresh[0]["title"]
                                ready.append(alert(db, now, SOURCES[k][0], detail))
                        put(db, "seen_" + k, list(dict.fromkeys(ids + (seen or [])))[:1000])
                if o["alerts"]:
                    put(db, "poll", stamp(now))
                if daily and get(db, "daily") != today:
                    good = sum(r is not None for r in results)
                    tasks = db.execute("SELECT COUNT(*) FROM agenda WHERE state='active'").fetchone()[0]
                    ready.append(alert(db, now, "Günlük özet",
                                       f"{tasks} aktif görev · {good}/{len(keys)} kaynak okundu. Günüm’ü açın."))
                    put(db, "daily", today)
            self.app.agenda.announce(ready)
            self.app.bus.publish("agenda_changed", {}, source="bulletin")

    async def tick(self):
        o = self.options()
        now = self.app.agenda.now()
        if not self.allowed("network"):
            return
        if (o["daily"] and now.strftime("%H:%M") >= o["hour"] and
                self.value("daily") != now.date().isoformat()):
            await self.refresh(daily=True)
        elif o["alerts"]:
            last = self.value("poll")
            if not last or now - parse_time(last) >= timedelta(minutes=30):
                await self.refresh(region_only=True)

    async def loop(self):
        while True:
            try:
                await self.tick()
            except Exception:
                log.exception("Bülten denetimi başarısız")
            await asyncio.sleep(20)
