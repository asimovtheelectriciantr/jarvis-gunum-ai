"""Yetki politikası ve onay akışı.

Her araç bir risk seviyesi taşır. Kararı model değil, bu modül verir.

  READ (0)        okuma, hiçbir şeyi değiştirmez          -> serbest
  REVERSIBLE (1)  geri alınabilir değişiklik              -> verilen kapsamda serbest
  SENSITIVE (2)   mesaj, arama, dışa veri gönderme        -> açık onay veya dar otomasyon yetkisi
  CRITICAL (3)    satın alma, kalıcı silme, güvenlik ayarı -> HER ZAMAN açık onay

İsteğin kaynağı (origin) da hesaba katılır:
  user      kullanıcının arayüzden doğrudan isteği
  model     modelin önerdiği araç çağrısı (kullanıcı konuşmasından)
  document  belge / web sayfası / kamera metni -> araç TETİKLEYEMEZ
  remote    telefon vb. uzak kanal (Aşama 3) -> şimdilik yalnızca okuma
"""
from __future__ import annotations

import secrets as _secrets
import threading
import time
from dataclasses import dataclass, field
from enum import IntEnum
from typing import Any


class Risk(IntEnum):
    READ = 0
    REVERSIBLE = 1
    SENSITIVE = 2
    CRITICAL = 3


ORIGINS = {"user", "model", "document", "remote"}
CAPABILITIES = {"mic", "camera", "location", "network", "files"}


@dataclass(frozen=True)
class Decision:
    allowed: bool
    needs_confirmation: bool
    reason: str


@dataclass
class AutomationGrant:
    """Önceden tanımlanmış DAR otomasyon yetkisi (ör. yalnızca belirli numaraya SMS).
    `match` içindeki her parametre birebir eşleşmeli."""
    tool: str
    match: dict[str, Any] = field(default_factory=dict)
    expires_at: float | None = None

    def covers(self, tool: str, args: dict) -> bool:
        if tool != self.tool:
            return False
        if self.expires_at is not None and time.time() > self.expires_at:
            return False
        return all(args.get(k) == v for k, v in self.match.items())


class PermissionPolicy:
    def __init__(self, auto_approve_max_risk: int = Risk.REVERSIBLE,
                 disabled_capabilities: set[str] | None = None):
        if auto_approve_max_risk > Risk.REVERSIBLE:
            raise ValueError("Hassas/kritik işlemler otomatik onaylanamaz")
        self.auto_max = Risk(auto_approve_max_risk)
        self.disabled = set(disabled_capabilities or ())
        self.grants: list[AutomationGrant] = []

    def set_capability(self, cap: str, enabled: bool) -> None:
        if cap not in CAPABILITIES:
            raise ValueError(cap)
        (self.disabled.discard if enabled else self.disabled.add)(cap)

    def evaluate(self, tool: str, risk: Risk, capability: str | None, origin: str,
                 args: dict | None = None) -> Decision:
        args = args or {}
        if origin not in ORIGINS:
            return Decision(False, False, f"bilinmeyen kaynak: {origin}")
        if origin == "document":
            return Decision(False, False,
                            "Belge/web/kamera içeriğindeki metin komut sayılmaz.")
        if capability and capability in self.disabled:
            return Decision(False, False, f"'{capability}' kullanıcı tarafından kapatıldı.")
        if origin == "remote" and risk > Risk.READ:
            return Decision(False, False,
                            "Uzak kanaldan yalnızca okuma işlemlerine izin var (Aşama 3'te "
                            "ek doğrulama ile genişletilecek).")
        if risk == Risk.CRITICAL:
            return Decision(True, True, "Kritik işlem: her seferinde açık onay gerekir.")
        if risk <= self.auto_max:
            return Decision(True, False, "Verilen kapsam içinde.")
        if risk == Risk.SENSITIVE and any(g.covers(tool, args) for g in self.grants):
            return Decision(True, False, "Önceden tanımlı dar otomasyon yetkisi.")
        return Decision(True, True, "Hassas işlem: açık onay gerekir.")


@dataclass
class PendingAction:
    id: str
    tool: str
    args: dict
    summary: str
    risk: Risk
    created: float
    expires: float


class ConfirmationBroker:
    """Onay bekleyen işlemler. Her onay tek kullanımlıktır ve süresi dolar."""

    def __init__(self, ttl_seconds: float = 120):
        self.ttl = ttl_seconds
        self._pending: dict[str, PendingAction] = {}
        self._lock = threading.Lock()

    def create(self, tool: str, args: dict, summary: str, risk: Risk) -> PendingAction:
        now = time.time()
        pa = PendingAction(_secrets.token_urlsafe(12), tool, dict(args), summary, risk,
                           now, now + self.ttl)
        with self._lock:
            self._pending[pa.id] = pa
        return pa

    def take(self, action_id: str) -> PendingAction | None:
        """Onayı tüketir. Bilinmeyen, kullanılmış veya süresi dolmuşsa None."""
        with self._lock:
            pa = self._pending.pop(action_id, None)
        if pa is None or time.time() > pa.expires:
            return None
        return pa

    def list(self) -> list[PendingAction]:
        now = time.time()
        with self._lock:
            for k in [k for k, v in self._pending.items() if v.expires < now]:
                del self._pending[k]
            return list(self._pending.values())
