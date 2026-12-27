"""Sağlayıcı seçimi, sağlık takibi ve açık bildirimli yedeğe geçiş."""
from __future__ import annotations

import asyncio
import logging
from typing import AsyncIterator

from ..events import EventBus
from .base import LLMError, LLMProvider, Message
from .providers import build_provider

log = logging.getLogger("jarvis.llm")


class LLMManager:
    def __init__(self, cfg, bus: EventBus, providers: list[LLMProvider] | None = None):
        self.cfg, self.bus = cfg, bus
        self.providers = providers if providers is not None else self._build()
        self.status: dict[str, dict] = {}
        self.active: LLMProvider | None = self.providers[0] if self.providers else None

    def _build(self) -> list[LLMProvider]:
        out = []
        for n in self.cfg.get("llm.order", ["ollama"]):
            try:
                out.append(build_provider(n, self.cfg))
            except ValueError as e:
                log.warning("%s", e)
        return out

    def reload(self) -> None:
        self.providers = self._build()
        self.active = self.providers[0] if self.providers else None

    async def check(self) -> dict:
        for p in self.providers:
            h = await p.health()
            prev = self.status.get(p.name, {}).get("ok")
            self.status[p.name] = {"ok": h.ok, "detail": h.detail, "local": h.local,
                                   "label": p.label, "kind": p.kind}
            if prev is not None and prev != h.ok:
                self.bus.publish("model_status_change",
                                 {"provider": p.label, "ok": h.ok, "detail": h.detail},
                                 source="llm", feed=True)
        self.bus.publish("model_status", self.public(), source="llm")
        return self.status

    def public(self) -> dict:
        return {"order": [p.name for p in self.providers], "status": self.status,
                "active": self.active.name if self.active else None}

    async def monitor(self, interval: float = 30) -> None:
        while True:
            try:
                await self.check()
            except Exception as e:  # izleme döngüsü ölmesin
                log.warning("sağlık kontrolü hatası: %s", e)
            await asyncio.sleep(interval)

    async def stream(self, system: str, messages: list[Message],
                     cancel: asyncio.Event) -> AsyncIterator[tuple[str, LLMProvider]]:
        """Metin parçalarını ve hangi sağlayıcıdan geldiğini verir.
        Sağlayıcı hiç çıktı üretmeden düşerse, izin varsa sıradakine geçer ve bunu bildirir."""
        if not self.providers:
            raise LLMError("Hiç model yapılandırılmadı. Ayarlar'dan bir sağlayıcı seç.")
        allow = self.cfg.get("llm.allow_fallback", True)
        errors = []
        for i, p in enumerate(self.providers):
            if i > 0 and not allow:
                break
            produced = False
            try:
                async for chunk in p.stream(system, messages, cancel):
                    produced = True
                    self.active = p
                    yield chunk, p
                return
            except LLMError as e:
                errors.append(f"{p.label}: {e}")
                self.status[p.name] = {**self.status.get(p.name, {}), "ok": False,
                                       "detail": str(e), "label": p.label, "kind": p.kind}
                self.bus.publish("model_error", {"provider": p.label, "error": str(e),
                                                 "mid_stream": produced},
                                 source="llm", feed=True)
                if produced:  # yarım cevabı başka modelle sessizce tamamlama
                    raise LLMError(f"{p.label} cevap verirken bağlantı koptu: {e}") from None
                if i + 1 < len(self.providers) and allow:
                    nxt = self.providers[i + 1]
                    self.bus.publish("model_fallback", {"from": p.label, "to": nxt.label},
                                     source="llm", feed=True)
        raise LLMError("Hiçbir model yanıt vermedi. " + " | ".join(errors))
