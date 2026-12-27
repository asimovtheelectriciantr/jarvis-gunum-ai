"""Telefona mobil bildirim (ntfy).

Telefonda ücretsiz "ntfy" uygulaması kurulur ve JARVIS'in ürettiği gizli konuya abone
olunur. Bildirimler JSON olarak yayımlanır (Türkçe karakter sorunsuz).

Kurallar: tekrar bastırma (aynı anahtar kısa sürede tekrar gelmez), saatlik sınır,
sessiz saatler (yalnızca acil/SOS geçer), 3 denemeli gönderim ve teslim kaydı.
"""
from __future__ import annotations

import asyncio
import datetime as dt
import json
import secrets as _secrets
import time
import urllib.error
import urllib.request
from .safe_http import request_open
from collections import deque
from pathlib import Path

from .secrets import get_secret

PRIO = {"min": 1, "low": 2, "default": 3, "high": 4, "urgent": 5}


def in_quiet_hours(now: dt.time, start: str, end: str) -> bool:
    try:
        s = dt.time.fromisoformat(start)
        e = dt.time.fromisoformat(end)
    except ValueError:
        return False
    if s == e:
        return False
    return (s <= now < e) if s < e else (now >= s or now < e)


class Notifier:
    def __init__(self, app):
        self.app = app
        self._sent: deque[float] = deque()
        self._dedupe: dict[str, float] = {}

    # --- ayarlar
    @property
    def cfg(self):
        return self.app.cfg

    def topic(self) -> str:
        t = self.cfg.get("notify.topic") or ""
        if t:
            return t
        f: Path = self.cfg.data_dir / "bildirim_konusu.txt"
        if f.exists():
            return f.read_text("utf-8").strip()
        t = "jarvis-" + _secrets.token_urlsafe(18).replace("_", "").replace("-", "")[:22].lower()
        f.write_text(t, encoding="utf-8")
        return t

    def status(self) -> dict:
        if not self.cfg.get("notify.enabled"):
            return {"state": "disabled", "detail": "kapalı (Kurulum > Bildirim)"}
        last = self.app.storage.query(
            "SELECT outcome, ts FROM deliveries WHERE channel='ntfy' ORDER BY id DESC LIMIT 1")
        detail = f"konu: {self.topic()[:12]}…"
        if last and last[0]["outcome"] != "teslim edildi":
            return {"state": "error", "detail": f"son gönderim: {last[0]['outcome']}"}
        return {"state": "ok", "detail": detail}

    # --- gönderim
    def _http_publish(self, payload: dict) -> None:
        server = self.cfg.get("notify.server", "https://ntfy.sh").rstrip("/")
        headers = {"Content-Type": "application/json"}
        token = get_secret("ntfy")
        if token:
            headers["Authorization"] = f"Bearer {token}"
        req = urllib.request.Request(server, data=json.dumps(payload).encode("utf-8"),
                                     headers=headers, method="POST")
        with request_open(req, timeout=10) as r:
            if r.status >= 300:
                raise RuntimeError(f"HTTP {r.status}")

    def _gate(self, priority: int, dedupe_key: str | None, force: bool) -> str | None:
        now = time.time()
        if dedupe_key and not force:
            last = self._dedupe.get(dedupe_key)
            if last and now - last < self.cfg.get("notify.dedupe_seconds", 120):
                return "tekrar bastırıldı"
        if not force and priority < 5 and in_quiet_hours(
                dt.datetime.now().time(), self.cfg.get("notify.quiet_start", "23:00"),
                self.cfg.get("notify.quiet_end", "07:00")):
            return "sessiz saat"
        while self._sent and now - self._sent[0] > 3600:
            self._sent.popleft()
        if not force and len(self._sent) >= self.cfg.get("notify.max_per_hour", 20):
            return "saatlik sınır"
        return None

    async def send(self, title: str, message: str, *, priority: str = "default",
                   tags: list[str] | None = None, dedupe_key: str | None = None,
                   family: bool = False, force: bool = False, click: str | None = None,
                   actions: list[dict] | None = None) -> dict:
        """force=True: SOS gibi kullanıcı başlattığı acil durumlar (sınırlar uygulanmaz)."""
        if not self.cfg.get("notify.enabled"):
            return {"ok": False, "reason": "bildirim kapalı"}
        p = PRIO.get(priority, 3)
        blocked = self._gate(p, dedupe_key, force)
        topics = [self.topic()]
        if family and self.cfg.get("notify.family_topic"):
            topics.append(self.cfg.get("notify.family_topic"))
        if blocked:
            self._log(",".join(t[:10] for t in topics), title, blocked, 0)
            return {"ok": False, "reason": blocked}
        results = []
        for topic in topics:
            payload = {"topic": topic, "title": title[:120], "message": message[:3500],
                       "priority": p, "tags": tags or []}
            if click:
                payload["click"] = click
            if actions:
                payload["actions"] = actions[:3]
            err = ""
            for attempt in range(1, 4):
                try:
                    await asyncio.to_thread(self._http_publish, payload)
                    err = ""
                    break
                except (urllib.error.URLError, OSError, RuntimeError) as e:
                    err = str(getattr(e, "reason", e))[:120]
                    await asyncio.sleep(0.5 * attempt)
            outcome = "teslim edildi" if not err else f"başarısız: {err}"
            self._log(topic[:10] + "…", title, outcome, attempt)
            results.append(not err)
            if err:
                self.app.bus.publish("delivery_failed", {"channel": "bildirim",
                                                         "error": err}, source="notify",
                                     feed=True)
        now = time.time()
        self._sent.append(now)
        if dedupe_key:
            self._dedupe[dedupe_key] = now
        return {"ok": all(results), "sent": sum(results), "total": len(results)}

    def _log(self, target: str, summary: str, outcome: str, attempts: int) -> None:
        self.app.storage.execute(
            "INSERT INTO deliveries(ts,channel,target,summary,outcome,attempts) "
            "VALUES (?,?,?,?,?,?)", (time.time(), "ntfy", target, summary[:200], outcome,
                                     attempts))
