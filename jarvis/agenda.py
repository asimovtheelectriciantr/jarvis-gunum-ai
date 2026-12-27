"""Yerel duvar saatiyle kalıcı ajanda. Ağdan ve modelden bağımsızdır."""
import asyncio
import json
import logging
import re
from datetime import datetime, timedelta

from .permissions import Risk

log = logging.getLogger(__name__)
RHYTHMS = {"once": "Tek sefer", "daily": "Her gün", "weekdays": "Hafta içi",
           "weekly": "Her hafta", "yearly": "Her yıl"}
TRAVEL = ["Kimlik / pasaport", "Bilet ve rezervasyon", "Gerekli belgeler", "Şarj cihazı"]


def stamp(t):
    return t.isoformat(timespec="seconds")


def parse_time(value):
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d(:\d\d)?", value):
        raise ValueError("Yerel tarih ve saat seçin.")
    try:
        t = datetime.fromisoformat(value)
        if not 1971 <= t.year <= 9900:
            raise ValueError()
        return t
    except ValueError:
        raise ValueError("Tarih veya saat geçersiz.") from None


def following(anchor, rhythm, after):
    """İlk oluşum ve diziyi koru. 29 Şubat yalnızca artık yıllarda."""
    if rhythm == "once":
        return None
    if rhythm == "yearly":
        for year in range(max(anchor.year, after.year), after.year + 10):
            try:
                t = anchor.replace(year=year)
            except ValueError:
                continue
            if t > after:
                return t
        return anchor if anchor > after else None
    t = max(anchor, datetime.combine(after.date(), anchor.time()))
    if t <= after:
        t += timedelta(days=1)
    if rhythm == "weekly":
        t += timedelta(days=(anchor.weekday() - t.weekday()) % 7)
    if rhythm == "weekdays" and t.weekday() > 4:
        t += timedelta(days=7 - t.weekday())
    return t


def public(row):
    r = dict(row)
    for k in ("checklist", "checked"):
        r[k] = json.loads(r[k])
    r["repeat"] = RHYTHMS[r["rhythm"]]
    return r


def alert(db, now, label, detail, rid=None):
    cursor = db.execute("INSERT INTO agenda_alerts(created,rid,label,detail) VALUES (?,?,?,?)",
                        (stamp(now), rid, label, detail))
    db.execute("DELETE FROM agenda_alerts WHERE seen=1 AND id < ?", (cursor.lastrowid - 100,))
    return {"id": cursor.lastrowid, "rid": rid, "label": label, "detail": detail}


class Agenda:
    def __init__(self, app):
        self.app = app
        self.storage = app.storage
        self.now = datetime.now
        self.outbox = asyncio.Queue()
        self.desktop = None

    def entries(self, history=False):
        sql = "SELECT * FROM agenda WHERE state='active' ORDER BY COALESCE(pending,due),id"
        rows = self.storage.query(sql)
        if history:
            rows += self.storage.query("SELECT * FROM agenda WHERE state!='active' "
                                       "ORDER BY id DESC LIMIT 30")
        return [public(r) for r in rows]

    def unread(self):
        return self.storage.query("SELECT * FROM agenda_alerts WHERE seen=0 ORDER BY id DESC")

    def change(self, d):
        action, rid = d.get("action"), d.get("id")
        if action != "add" and (type(rid) is not int or not 0 < rid < 2**63):
            raise ValueError("Kayıt numarası geçersiz.")
        now = self.now().replace(microsecond=0)
        with self.storage.transaction() as db:
            if action == "seen":
                db.execute("UPDATE agenda_alerts SET seen=1 WHERE id=?", (rid,))
                result = {"ok": True}
            else:
                if action != "add":
                    row = db.execute("SELECT * FROM agenda WHERE id=? AND state='active'",
                                     (rid,)).fetchone()
                    if not row:
                        raise ValueError("Aktif hatırlatıcı bulunamadı.")
                    if type(d.get("revision")) is not int or d["revision"] != row["revision"]:
                        raise ValueError("Kayıt değişti. Listeyi yenileyin.")
                    r = public(row)
                if action in ("add", "edit"):
                    title, rhythm = d.get("title"), d.get("rhythm", "once")
                    items = d.get("checklist", [])
                    if not isinstance(title, str) or not 1 <= len(title.strip()) <= 200:
                        raise ValueError("1–200 karakterlik bir başlık yazın.")
                    if not isinstance(rhythm, str) or rhythm not in RHYTHMS:
                        raise ValueError("Tekrar seçimini kontrol edin.")
                    if not isinstance(items, list) or len(items) > 30 or not all(
                            isinstance(i, str) and 0 < len(i.strip()) <= 120 for i in items):
                        raise ValueError("En fazla 30 madde, her biri 1–120 karakter olmalı.")
                    when = parse_time(d.get("when"))
                    if rhythm == "weekdays" and when.weekday() > 4:
                        when += timedelta(days=7 - when.weekday())
                    if when <= now:
                        raise ValueError("Geçmiş bir zaman seçildi. İleri bir saat belirtin.")
                    args = (title.strip(), stamp(when), rhythm, stamp(when),
                            json.dumps([i.strip() for i in items]))
                    if action == "add":
                        rid = db.execute("INSERT INTO agenda(title,anchor,rhythm,due,checklist) "
                                         "VALUES (?,?,?,?,?)", args).lastrowid
                    else:
                        db.execute("UPDATE agenda SET title=?,anchor=?,rhythm=?,due=?,checklist=?,"
                                   "checked='[]',pending=NULL,revision=revision+1 WHERE id=?",
                                   (*args, rid))
                elif action == "check":
                    checked = d.get("checked")
                    if not isinstance(checked, list) or not all(
                            type(i) is int and 0 <= i < len(r["checklist"]) for i in checked):
                        raise ValueError("Liste seçimi geçersiz.")
                    db.execute("UPDATE agenda SET checked=?,revision=revision+1 WHERE id=?",
                               (json.dumps(sorted(set(checked))), rid))
                elif action == "snooze":
                    mins = d.get("minutes", 10)
                    if type(mins) is not int or not 1 <= mins <= 43200:
                        raise ValueError("1–43200 dakika seçin.")
                    start = now if r["pending"] else max(now, parse_time(r["due"]))
                    db.execute("UPDATE agenda SET due=?,pending=NULL,revision=revision+1 WHERE id=?",
                               (stamp(start + timedelta(minutes=mins)), rid))
                elif action in ("done", "cancel"):
                    state, due = ("done" if action == "done" else "cancelled"), None
                    if action == "done" and r["rhythm"] != "once":
                        start = now if r["pending"] else max(now, parse_time(r["due"]))
                        due = stamp(following(parse_time(r["anchor"]), r["rhythm"], start))
                        state = "active"
                    db.execute("UPDATE agenda SET state=?,due=?,pending=NULL,checked='[]',"
                               "revision=revision+1 WHERE id=?", (state, due, rid))
                else:
                    raise ValueError("Geçersiz işlem.")
                if action != "check":
                    db.execute("UPDATE agenda_alerts SET seen=1 WHERE rid=?", (rid,))
                result = public(db.execute("SELECT * FROM agenda WHERE id=?", (rid,)).fetchone())
        self.storage.audit("user", "agenda:" + action, {"id": rid}, "ok")
        self.app.bus.publish("agenda_changed", {}, source="agenda")
        return result

    def tick(self):
        now = self.now()
        ready = []
        if not self.storage.query("SELECT 1 FROM agenda WHERE due<=? LIMIT 1", (stamp(now),)):
            return
        with self.storage.transaction() as db:
            for r in db.execute("SELECT * FROM agenda WHERE due<=? ORDER BY due",
                                (stamp(now),)).fetchall():
                due = parse_time(r["due"])
                nxt = following(parse_time(r["anchor"]), r["rhythm"], now)
                late = (now - due).total_seconds() >= 60
                label = "Geciken hatırlatıcı" if late else "Hatırlatıcı"
                text = f"{r['title']} · {due:%d.%m %H:%M}"
                if late and nxt:
                    text += " · Geciken tekrarlar birleştirildi"
                db.execute("UPDATE agenda_alerts SET seen=1 WHERE rid=?", (r["id"],))
                db.execute("UPDATE agenda SET due=?,pending=?,revision=revision+1,"
                           "checked=CASE WHEN pending IS NULL THEN checked ELSE '[]' END "
                           "WHERE id=?", (stamp(nxt) if nxt else None, r["due"], r["id"]))
                ready.append(alert(db, now, label, text, r["id"]))
        self.announce(ready)

    def announce(self, ready):
        if not ready:
            return
        for a in ready:
            self.app.bus.publish("agenda_alert", {"text": a["label"] + " · " + a["detail"]},
                                 source="agenda", feed=True)
            if self.app.cfg.get("notify.enabled") and self.app.bulletin.options()["mobile"]:
                self.outbox.put_nowait(a)
        if self.desktop:
            self.desktop(ready)

    async def deliver(self, a):
        grant = self.app.policy.evaluate("bildirim_gonder", Risk.SENSITIVE, "network",
                                         "user", {})
        if (not grant.allowed or grant.needs_confirmation or
                not self.app.cfg.get("notify.enabled") or not self.app.bulletin.options()["mobile"]
                or not self.storage.query("SELECT 1 FROM agenda_alerts WHERE id=? AND seen=0",
                                          (a["id"],))):
            return
        # Kişisel başlık, şehir, görev ve belge metni ntfy sunucusuna gitmez.
        kind = ("Hatırlatıcı" if a["rid"] else "Günlük özet" if a["label"] == "Günlük özet"
                else "Bölgesel bildirim")
        await self.app.notifier.send("JARVIS · " + kind, "Ayrıntılar için JARVIS’i açın.",
                                     dedupe_key=f"agenda:{a['id']}")

    async def worker(self):
        while True:
            item = await self.outbox.get()
            try:
                await self.deliver(item)
            except Exception:
                log.warning("Ajanda telefon bildirimi iletilemedi")
            finally:
                self.outbox.task_done()

    async def loop(self):
        while True:
            try:
                self.tick()
            except Exception:
                log.exception("Ajanda denetimi başarısız")
            await asyncio.sleep(2)
