"""Arayüzden düzenlenen kayıtlar: kişiler, güvenli bölgeler, kameralar.

Her alan şemayla doğrulanır. Kamera parolası veritabanına değil, Windows Kimlik Bilgisi
Yöneticisi'ne (keyring) yazılır; yoksa yalnızca bellekte tutulur ve uyarı verilir.
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass

from .storage import Storage

PHONE_RE = re.compile(r"^\+[1-9][0-9]{7,14}$")


class EntityError(ValueError):
    pass


@dataclass
class Field:
    type: str               # str | float | int | bool | enum
    label: str
    required: bool = False
    max_len: int = 120
    minimum: float | None = None
    maximum: float | None = None
    choices: tuple = ()
    pattern: re.Pattern | None = None
    secret: bool = False    # veritabanına yazılmaz
    default: object = None


SCHEMAS: dict[str, dict[str, Field]] = {
    "contacts": {
        "name": Field("str", "Ad", True, 40),
        "phone": Field("str", "Telefon (+90…)", False, 16, pattern=PHONE_RE),
        "sos": Field("bool", "SOS'ta haber ver", default=True),
        "allow_sms": Field("bool", "SMS izinli", default=False),
        "allow_call": Field("bool", "Arama izinli", default=False),
    },
    "geofences": {
        "name": Field("str", "Ad", True, 40),
        "lat": Field("float", "Enlem", True, minimum=-90, maximum=90),
        "lon": Field("float", "Boylam", True, minimum=-180, maximum=180),
        "radius_m": Field("int", "Yarıçap (m)", True, minimum=20, maximum=50000, default=150),
        "notify": Field("bool", "Giriş/çıkışta bildir", default=True),
    },
    "cameras": {
        "name": Field("str", "Ad", True, 40),
        "source": Field("str", "Kaynak (0, 1 … veya rtsp://ip/yol)", True, 300),
        "username": Field("str", "Kullanıcı adı", False, 60),
        "password": Field("str", "Parola", False, 120, secret=True),
        "detect": Field("enum", "Algılama", choices=("motion", "person"), default="person"),
        "guard": Field("bool", "Güvenlik modu: insan görülünce telefonu ısrarla uyar", default=False),
        "zone": Field("str", "Bölge x1,y1,x2,y2 (0-1)", False, 40),
        "lat": Field("float", "Enlem", minimum=-90, maximum=90),
        "lon": Field("float", "Boylam", minimum=-180, maximum=180),
        "enabled": Field("bool", "Etkin", default=True),
    },
}


def _validate_source(v: str) -> None:
    if v.isdigit():
        return
    if not re.match(r"^(rtsp|rtsps|http|https)://[^\s]+$", v):
        raise EntityError("Kaynak: kamera numarası (0, 1…) veya rtsp:// / http:// adresi")
    if re.match(r"^[a-z]+://[^/@]+:[^/@]+@", v, re.I):
        raise EntityError("Parolayı adrese yazmayın; Kullanıcı adı / Parola alanlarını kullanın")


def _validate_zone(v: str) -> None:
    try:
        x1, y1, x2, y2 = (float(p) for p in v.split(","))
    except ValueError:
        raise EntityError("Bölge biçimi: x1,y1,x2,y2 (ör. 0.2,0.3,0.8,1)") from None
    if not (0 <= x1 < x2 <= 1 and 0 <= y1 < y2 <= 1):
        raise EntityError("Bölge değerleri 0-1 arası ve x1<x2, y1<y2 olmalı")


def validate(kind: str, data: dict, partial: bool = False) -> tuple[dict, dict]:
    """(saklanacak, gizli) döndürür."""
    if kind not in SCHEMAS:
        raise EntityError(f"bilinmeyen tür: {kind}")
    schema = SCHEMAS[kind]
    unknown = set(data) - set(schema)
    if unknown:
        raise EntityError(f"bilinmeyen alan: {', '.join(sorted(unknown))}")
    clean, secret = {}, {}
    for name, f in schema.items():
        if name not in data or data[name] in (None, ""):
            if f.required and not partial:
                raise EntityError(f"{f.label} gerekli")
            if not partial and f.default is not None:
                clean[name] = f.default
            continue
        v = data[name]
        try:
            if f.type == "str" or f.type == "enum":
                v = str(v).strip()
                if len(v) > f.max_len:
                    raise EntityError(f"{f.label}: en fazla {f.max_len} karakter")
            elif f.type == "float":
                v = float(v)
            elif f.type == "int":
                v = int(v)
            elif f.type == "bool":
                v = v if isinstance(v, bool) else str(v).lower() in ("1", "true", "evet", "on")
        except (TypeError, ValueError):
            raise EntityError(f"{f.label}: geçersiz değer") from None
        if f.minimum is not None and v < f.minimum or f.maximum is not None and v > f.maximum:
            raise EntityError(f"{f.label}: {f.minimum}…{f.maximum} arası olmalı")
        if f.choices and v not in f.choices:
            raise EntityError(f"{f.label}: {f.choices}")
        if f.pattern and not f.pattern.match(v):
            raise EntityError(f"{f.label}: geçersiz biçim (ülke koduyla, + ve rakamlar)")
        (secret if f.secret else clean)[name] = v
    if kind == "cameras":
        if "source" in clean:
            _validate_source(clean["source"])
        if clean.get("zone"):
            _validate_zone(clean["zone"])
    return clean, secret


class EntityStore:
    def __init__(self, storage: Storage):
        self.db = storage
        self._mem_secrets: dict[str, str] = {}

    def _secret_key(self, kind: str, eid: int, field: str) -> str:
        return f"{kind}:{eid}:{field}"

    def _put_secret(self, key: str, value: str) -> bool:
        try:
            import keyring
            keyring.set_password("jarvis-asistan", key, value)
            return True
        except Exception:
            self._mem_secrets[key] = value
            return False

    def get_secret(self, kind: str, eid: int, field: str) -> str | None:
        key = self._secret_key(kind, eid, field)
        if key in self._mem_secrets:
            return self._mem_secrets[key]
        try:
            import keyring
            return keyring.get_password("jarvis-asistan", key)
        except Exception:
            return None

    def create(self, kind: str, data: dict) -> dict:
        clean, secret = validate(kind, data)
        now = time.time()
        eid = self.db.execute("INSERT INTO entities(kind,data,created,updated) VALUES (?,?,?,?)",
                              (kind, json.dumps(clean, ensure_ascii=False), now, now))
        for k, v in secret.items():
            self._put_secret(self._secret_key(kind, eid, k), v)
        return self.get(kind, eid)

    def update(self, kind: str, eid: int, data: dict) -> dict:
        cur = self.get(kind, eid)
        if not cur:
            raise EntityError("kayıt bulunamadı")
        clean, secret = validate(kind, data, partial=True)
        merged = {k: v for k, v in cur.items() if k not in ("id", "has_secret")}
        merged.update(clean)
        validate(kind, merged)  # bütünü yeniden doğrula
        self.db.execute("UPDATE entities SET data=?, updated=? WHERE id=? AND kind=?",
                        (json.dumps(merged, ensure_ascii=False), time.time(), eid, kind))
        for k, v in secret.items():
            self._put_secret(self._secret_key(kind, eid, k), v)
        return self.get(kind, eid)

    def delete(self, kind: str, eid: int) -> bool:
        return self.db.execute("DELETE FROM entities WHERE id=? AND kind=?", (eid, kind)) > 0

    def get(self, kind: str, eid: int) -> dict | None:
        r = self.db.query("SELECT id, data FROM entities WHERE id=? AND kind=?", (eid, kind))
        if not r:
            return None
        return {"id": r[0]["id"], **json.loads(r[0]["data"])}

    def list(self, kind: str) -> list[dict]:
        rows = self.db.query("SELECT id, data FROM entities WHERE kind=? ORDER BY id", (kind,))
        return [{"id": r["id"], **json.loads(r["data"])} for r in rows]

    def find_contact(self, name: str) -> dict | None:
        n = name.strip().lower()
        for c in self.list("contacts"):
            if c["name"].lower() == n:
                return c
        return None
