"""Telefon bağlantısı ve kişisel güvenlik: eşleştirme, konum, güvenli bölgeler, SOS,
"güvendeyim" kontrolü.

Güvenlik:
- Telefon, masaüstünde gösterilen 6 haneli, 5 dakikalık, tek kullanımlık kodla eşleşir.
  5 hatalı denemede kod iptal olur. Cihaza rastgele anahtar verilir; yalnızca özeti saklanır.
- Rol: "owner" (sen) veya "family" (açık rızayla katılan aile üyesi). Aile cihazları yalnızca
  kendi konumunu paylaşır, SOS ve güvendeyim kullanır; olayları ve sohbeti göremez.
- Telefondan gelen sohbet "remote" kaynaklıdır: yalnızca OKUMA araçları çalışabilir.
- JARVIS hiçbir zaman kendiliğinden 112'yi aramaz. SOS'ta telefonda "112'yi ara" düğmesi
  çıkar; aramayı kullanıcı kendi telefonunun çeviricisiyle başlatır.
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import math
import secrets as _secrets
import time
import threading
import uuid

ROLES = ("owner", "family")


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def haversine_m(lat1, lon1, lat2, lon2) -> float:
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def osm_link(lat: float, lon: float) -> str:
    return f"https://www.openstreetmap.org/?mlat={lat:.5f}&mlon={lon:.5f}#map=17/{lat:.5f}/{lon:.5f}"


class PairingError(ValueError):
    pass


class PhoneService:
    def __init__(self, app):
        self.app = app
        self._lock = threading.Lock()
        self._code: dict | None = None
        self._inside: dict[tuple[str, int], bool] = {}   # (device, geofence) -> içeride mi
        self.sos_active: dict | None = None
        self.checkins: dict[str, dict] = {}               # device_id -> {deadline, stage}
        self.shares: dict[str, float] = {}                # device_id -> share_until
        self.always: set[str] = set()                     # device_id -> süresiz paylaşım
        self.ack_tokens: dict[str, tuple[str, float]] = {}  # tek kullanımlık bildirim onayı

    # ------------------------------------------------------------- eşleştirme
    def new_pair_code(self, role: str = "owner") -> dict:
        with self._lock:
            return self._issue(role)

    def _issue(self, role):
        if role not in ROLES:
            raise PairingError("rol owner veya family olmalı")
        code = f"{_secrets.randbelow(1_000_000):06d}"
        self._code = {"code": code, "role": role, "expires": time.time() + 300, "tries": 0}
        self.app.storage.audit("user", "phone_pair_code", {"role": role}, "üretildi")
        return {"code": code, "role": role, "expires": self._code["expires"]}

    def pair(self, code: str, device_name: str, person: str) -> dict:
        with self._lock:
            return self._consume(code, device_name, person)

    def _consume(self, code, device_name, person):
        c = self._code
        if not c or time.time() > c["expires"]:
            self._code = None
            raise PairingError("Kod yok veya süresi doldu. Bilgisayarda yeni kod üretin.")
        if not hmac.compare_digest(str(code).strip().encode(), c["code"].encode()):
            c["tries"] += 1
            if c["tries"] >= 5:
                self._code = None
                self.app.bus.publish("phone_pair_locked", {}, source="phone", feed=True)
                raise PairingError("Çok fazla hatalı deneme; kod iptal edildi.")
            raise PairingError("Kod yanlış.")
        self._code = None
        name = (device_name or "Telefon").strip()[:40]
        person = (person or "Ben").strip()[:40]
        token = _secrets.token_urlsafe(32)
        dev_id = uuid.uuid4().hex[:12]
        self.app.storage.execute(
            "INSERT INTO devices(id,name,person,role,token_hash,created) VALUES (?,?,?,?,?,?)",
            (dev_id, name, person, c["role"], _hash(token), time.time()))
        self.app.storage.audit("phone", "pair", {"device": name, "person": person,
                                                 "role": c["role"]}, "eşleşti")
        self.app.bus.publish("phone_paired", {"name": name, "person": person,
                                              "role": c["role"]}, source="phone", feed=True)
        return {"token": token, "device_id": dev_id, "role": c["role"], "person": person}

    def authenticate(self, token: str | None) -> dict | None:
        if not token or len(token) > 100:
            return None
        with self.app.storage.transaction() as db:
            row = db.execute("UPDATE devices SET last_seen=? WHERE token_hash=? AND revoked=0 "
                             "RETURNING id,name,person,role,created,last_seen",
                             (time.time(), _hash(token))).fetchone()
            return dict(row) if row else None

    def revoke(self, dev_id: str) -> bool:
        ok = self.app.storage.execute("UPDATE devices SET revoked=1 WHERE id=?", (dev_id,)) > 0
        self.shares.pop(dev_id, None)
        self.always.discard(dev_id)
        self.checkins.pop(dev_id, None)
        self.app.storage.audit("user", "phone_revoke", {"device": dev_id}, str(ok))
        return ok

    def devices(self) -> list[dict]:
        rows = self.app.storage.query(
            "SELECT id,name,person,role,created,last_seen FROM devices WHERE revoked=0")
        for r in rows:
            r["sharing_until"] = self.shares.get(r["id"])
            r["sharing_always"] = r["id"] in self.always
            ci = self.checkins.get(r["id"])
            r["checkin_deadline"] = ci["deadline"] if ci else None
        return rows

    # ------------------------------------------------------------- konum
    def start_share(self, dev: dict, minutes: int) -> float:
        minutes = max(5, min(int(minutes), 24 * 60))
        until = time.time() + minutes * 60
        self.shares[dev["id"]] = until
        self.app.storage.audit("phone", "location_share", {"person": dev["person"],
                                                           "minutes": minutes}, "başladı")
        self.app.bus.publish("location_share", {"person": dev["person"], "until": until},
                             source="phone", feed=True)
        return until

    def start_always(self, dev: dict) -> None:
        self.always.add(dev["id"])
        self.shares.pop(dev["id"], None)
        self.app.storage.audit("phone", "location_share", {"person": dev["person"]},
                               "süresiz başladı")
        self.app.bus.publish("location_share", {"person": dev["person"], "until": None,
                                                "always": True}, source="phone", feed=True)

    def stop_share(self, dev: dict) -> None:
        self.shares.pop(dev["id"], None)
        self.always.discard(dev["id"])
        self.app.bus.publish("location_share", {"person": dev["person"], "until": None,
                                                "always": False}, source="phone", feed=True)

    def sharing(self, dev_id: str) -> bool:
        if dev_id in self.always:
            return True
        until = self.shares.get(dev_id)
        if until and until < time.time():
            self.shares.pop(dev_id, None)
            return False
        return bool(until)

    async def report_location(self, dev: dict, lat: float, lon: float,
                              accuracy: float | None) -> dict:
        if not self.app.privacy()["location"]:
            return {"ok": False, "error": "Konum bilgisayarda kapalı (gizlilik anahtarı)."}
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            raise ValueError("geçersiz koordinat")
        sos = self.sos_active and self.sos_active.get("device_id") == dev["id"]
        if not self.sharing(dev["id"]) and not sos:
            return {"ok": False, "error": "Paylaşım süresi bitmiş veya başlatılmamış."}
        now = time.time()
        if accuracy is not None and not math.isfinite(accuracy):
            raise ValueError("Geçersiz doğruluk.")
        acc = None if accuracy is None else float(min(max(accuracy, 0), 100000))
        self.app.storage.execute(
            "INSERT INTO locations(device_id,person,lat,lon,accuracy,ts) VALUES (?,?,?,?,?,?)",
            (dev["id"], dev["person"], lat, lon, acc, now))
        keep = self.app.cfg.get("phone.location_history_days", 7) * 86400
        self.app.storage.execute("DELETE FROM locations WHERE ts < ?", (now - keep,))
        self.app.bus.publish("location", {"device_id": dev["id"], "name": dev["person"],
                                          "lat": lat, "lon": lon, "accuracy_m": acc,
                                          "ts": now}, source="phone", kind="real")
        await self._check_geofences(dev, lat, lon, acc)
        return {"ok": True}

    def latest_locations(self) -> list[dict]:
        return self.app.storage.query(
            "SELECT l.device_id, l.person AS name, l.lat, l.lon, l.accuracy AS accuracy_m, "
            "l.ts FROM locations l JOIN (SELECT device_id, MAX(ts) m FROM locations "
            "GROUP BY device_id) x ON l.device_id=x.device_id AND l.ts=x.m")

    def trail(self, dev_id: str, hours: float = 2) -> list[dict]:
        return self.app.storage.query(
            "SELECT lat, lon, ts FROM locations WHERE device_id=? AND ts>? ORDER BY ts",
            (dev_id, time.time() - hours * 3600))

    async def _check_geofences(self, dev, lat, lon, acc) -> None:
        for g in self.app.entities.list("geofences"):
            d = haversine_m(lat, lon, g["lat"], g["lon"])
            # doğruluk belirsizliği: sınırda kararsız kalınca durum değiştirme
            margin = min(acc or 0, g["radius_m"])
            if d <= g["radius_m"] - margin / 2:
                inside = True
            elif d >= g["radius_m"] + margin / 2:
                inside = False
            else:
                continue
            key = (dev["id"], g["id"])
            prev = self._inside.get(key)
            self._inside[key] = inside
            if prev is None or prev == inside:
                continue
            verb = "girdi" if inside else "çıktı"
            text = f"{dev['person']} '{g['name']}' bölgesine {verb}"
            self.app.bus.publish("geofence", {"text": text, "person": dev["person"],
                                              "zone": g["name"], "inside": inside},
                                 source="phone", kind="real", feed=True)
            if g.get("notify", True):
                await self.app.notifier.send("Güvenli bölge", text, tags=["round_pushpin"],
                                             dedupe_key=f"geo:{key}:{inside}")

    # ------------------------------------------------------------- SOS
    async def trigger_sos(self, source: str, dev: dict | None = None, note: str = "") -> dict:
        """Kullanıcının elle başlattığı SOS. Otomatik tetikleyici YOKTUR."""
        now = time.time()
        person = dev["person"] if dev else "Bilgisayar sahibi"
        loc = None
        if dev and self.app.privacy()["location"]:
            rows = self.app.storage.query(
                "SELECT lat, lon, accuracy, ts FROM locations WHERE device_id=? "
                "ORDER BY ts DESC LIMIT 1", (dev["id"],))
            loc = rows[0] if rows and now - rows[0]["ts"] < 1800 else None
        self.sos_active = {"ts": now, "source": source, "person": person,
                           "device_id": dev["id"] if dev else None, "note": note[:200]}
        loc_txt = (f"\nSon konum (±{int(loc['accuracy'] or 0)} m, "
                   f"{int((now - loc['ts']) / 60)} dk önce): {osm_link(loc['lat'], loc['lon'])}"
                   if loc else "\nKonum bilgisi yok.")
        msg = f"{person} SOS başlattı ({source}).{(' Not: ' + note) if note else ''}{loc_txt}"
        self.app.storage.audit(source, "sos", {"person": person}, "başlatıldı")
        self.app.bus.publish("sos", {**self.sos_active, "text": msg}, source=source,
                             kind="real", feed=True)
        results = {"notify": await self.app.notifier.send(
            "SOS — " + person, msg, priority="urgent", tags=["rotating_light"], family=True,
            force=True)}
        # Önceden "SOS'ta haber ver" + "SMS izinli" işaretli kişilere SMS (dar yetki)
        sms = []
        if self.app.cellular.available():
            for c in self.app.entities.list("contacts"):
                if c.get("sos") and c.get("allow_sms") and c.get("phone"):
                    sms.append(await self.app.cellular.send_sms(c, msg[:300], urgent=True))
        results["sms"] = sms
        self.app.esp32.set_led("sos")
        return {"ok": True, "message": msg, "results": results,
                "emergency_hint": "Acil yardım gerekiyorsa telefonunuzdan 112'yi arayın."}

    def resolve_sos(self, actor: str) -> bool:
        if not self.sos_active:
            return False
        self.app.storage.audit(actor, "sos", self.sos_active, "çözüldü")
        self.sos_active = None
        self.app.bus.publish("sos_resolved", {"by": actor}, source="phone", feed=True)
        self.app.esp32.set_led("ok")
        return True

    # ------------------------------------------------------------- güvendeyim
    def set_checkin(self, dev: dict, minutes: int) -> float:
        minutes = max(5, min(int(minutes), 24 * 60))
        deadline = time.time() + minutes * 60
        self.checkins[dev["id"]] = {"deadline": deadline, "stage": 0, "person": dev["person"],
                                    "device": dev}
        self.app.bus.publish("checkin_set", {"person": dev["person"], "deadline": deadline},
                             source="phone", feed=True)
        return deadline

    def checkin_ok(self, dev: dict) -> bool:
        had = self.checkins.pop(dev["id"], None) is not None
        self.app.bus.publish("checkin_ok", {"person": dev["person"]}, source="phone",
                             feed=True)
        return had

    async def tick(self) -> None:
        """Her 15 sn: kaçırılan güvendeyim kontrollerini yükselt."""
        now = time.time()
        grace = self.app.cfg.get("phone.checkin_grace_minutes", 10) * 60
        for dev_id, ci in list(self.checkins.items()):
            if ci["stage"] == 0 and now > ci["deadline"]:
                ci["stage"] = 1
                self.app.bus.publish("checkin_missed", {"person": ci["person"], "stage": 1},
                                     source="phone", feed=True)
                await self.app.notifier.send(
                    "Güvendeyim kontrolü", f"{ci['person']}: kontrol saati geçti. İyiysen "
                    "uygulamada 'Güvendeyim'e dokun.", priority="urgent", force=True,
                    dedupe_key=f"ci1:{dev_id}")
            elif ci["stage"] == 1 and now > ci["deadline"] + grace:
                ci["stage"] = 2
                self.app.bus.publish("checkin_missed", {"person": ci["person"], "stage": 2},
                                     source="phone", feed=True)
                await self.trigger_sos("güvendeyim-kaçırıldı", ci["device"],
                                       "Güvendeyim kontrolüne yanıt verilmedi")
                self.checkins.pop(dev_id, None)

    async def loop(self) -> None:
        while True:
            await asyncio.sleep(15)
            try:
                await self.tick()
            except Exception as e:
                self.app.bus.publish("module_error", {"module": "phone", "error": str(e)},
                                     source="phone", feed=True)

    # ------------------------------------------------------------- bildirim onayı
    def make_ack_token(self, event_key: str) -> str:
        tok = _secrets.token_urlsafe(16)
        with self._lock:
            self.ack_tokens[tok] = (event_key, time.time() + 86400)
        return tok

    def use_ack_token(self, tok: str) -> str | None:
        with self._lock:
            v = self.ack_tokens.pop(tok, None)
        if not v or v[1] < time.time():
            return None
        return v[0]

    def status(self) -> dict:
        if not self.app.cfg.get("phone.enabled"):
            return {"state": "disabled", "detail": "kapalı (Kurulum > Telefon)"}
        devs = self.devices()
        if not devs:
            return {"state": "warn", "detail": "eşleşmiş telefon yok"}
        seen = max((d["last_seen"] or 0) for d in devs)
        ago = int((time.time() - seen) / 60) if seen else None
        return {"state": "ok", "detail": f"{len(devs)} cihaz"
                + (f", son görülme {ago} dk önce" if ago is not None else "")}
