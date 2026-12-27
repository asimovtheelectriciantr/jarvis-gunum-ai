"""Olay yolu: arka uçtaki her modül olayları buraya yayınlar, arayüz SSE ile dinler.

Her olayın bir `kind` alanı vardır:
  real       -> gerçek ölçüm / gerçek işlem sonucu
  inferred   -> çıkarım (model veya algoritma tahmini)
  simulation -> SİMÜLASYON verisi
"""
from __future__ import annotations

import asyncio
import itertools
import threading
import time
from collections import deque
from typing import Any

KINDS = {"real", "inferred", "simulation"}


class EventBus:
    def __init__(self, history: int = 300):
        self._subs: set[asyncio.Queue] = set()
        self._history: deque[dict] = deque(maxlen=history)
        self._ids = itertools.count(1)
        self._loop: asyncio.AbstractEventLoop | None = None
        self._lock = threading.Lock()

    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    def publish(self, type_: str, data: dict | None = None, *, source: str = "system",
                kind: str = "real", feed: bool = False) -> dict:
        if kind not in KINDS:
            raise ValueError(f"geçersiz olay türü: {kind}")
        with self._lock:
            evt = {"id": next(self._ids), "ts": time.time(), "type": type_,
                   "source": source, "kind": kind, "feed": feed, "data": data or {}}
        if feed:
            self._history.append(evt)
        # Asenkron döngü dışından (ör. ses kaydı iş parçacığı) çağrılabilir.
        if self._loop is not None and self._loop.is_running():
            try:
                running = asyncio.get_running_loop()
            except RuntimeError:
                running = None
            if running is self._loop:
                self._dispatch(evt)
            else:
                self._loop.call_soon_threadsafe(self._dispatch, evt)
        else:
            self._dispatch(evt)
        return evt

    def _dispatch(self, evt: dict) -> None:
        for q in list(self._subs):
            try:
                q.put_nowait(evt)
            except asyncio.QueueFull:
                pass  # yavaş istemci: olay düşürülür, sistem bloklanmaz

    def subscribe(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=2000)
        self._subs.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue) -> None:
        self._subs.discard(q)

    def history(self) -> list[dict[str, Any]]:
        return list(self._history)
