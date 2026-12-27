"""Dil modeli sağlayıcıları için ortak arayüz ve HTTP akış yardımcıları.

Ek bağımlılık gerektirmemek için standart kütüphane (urllib) kullanılır;
istekler ayrı iş parçacığında yürür, satırlar asyncio kuyruğuna aktarılır.
"""
from __future__ import annotations

import asyncio
import json
import threading
import urllib.error
import urllib.request
from ..safe_http import request_open
from dataclasses import dataclass
from typing import AsyncIterator


class LLMError(RuntimeError):
    pass


@dataclass
class Health:
    ok: bool
    detail: str
    local: bool


@dataclass
class Message:
    role: str  # "user" | "assistant"
    content: str


class LLMProvider:
    name = "base"
    label = "Temel"
    local = False
    kind = "real"  # simülasyon sağlayıcısı "simulation" döndürür

    async def stream(self, system: str, messages: list[Message],
                     cancel: asyncio.Event) -> AsyncIterator[str]:
        raise NotImplementedError
        yield ""  # pragma: no cover

    async def health(self) -> Health:
        raise NotImplementedError

    async def complete(self, system: str, messages: list[Message],
                       cancel: asyncio.Event | None = None) -> str:
        cancel = cancel or asyncio.Event()
        parts = []
        async for chunk in self.stream(system, messages, cancel):
            parts.append(chunk)
        return "".join(parts)


def _read_error(e: urllib.error.HTTPError) -> str:
    try:
        body = e.read().decode("utf-8", "replace")[:400]
    except Exception:
        body = ""
    return f"HTTP {e.code}: {body}"


def http_json(url: str, headers: dict | None = None, timeout: float = 8,
              body: dict | None = None, method: str | None = None) -> dict:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json",
                                                          **(headers or {})}, method=method)
    try:
        with request_open(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raise LLMError(_read_error(e)) from None
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise LLMError(f"bağlantı kurulamadı: {getattr(e, 'reason', e)}") from None


async def stream_lines(url: str, headers: dict, body: dict, timeout: float,
                       cancel: asyncio.Event) -> AsyncIterator[str]:
    """POST isteği gönderir ve yanıtı satır satır asenkron olarak verir."""
    loop = asyncio.get_running_loop()
    q: asyncio.Queue = asyncio.Queue()
    DONE = object()
    holder: dict = {}

    def worker():
        req = urllib.request.Request(
            url, data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json", **headers}, method="POST")
        try:
            with request_open(req, timeout=timeout) as resp:
                holder["resp"] = resp
                for raw in resp:
                    if cancel.is_set():
                        break
                    loop.call_soon_threadsafe(q.put_nowait, raw.decode("utf-8", "replace"))
        except urllib.error.HTTPError as e:
            loop.call_soon_threadsafe(q.put_nowait, LLMError(_read_error(e)))
        except Exception as e:
            if not cancel.is_set():
                loop.call_soon_threadsafe(
                    q.put_nowait, LLMError(f"bağlantı hatası: {getattr(e, 'reason', e)}"))
        finally:
            loop.call_soon_threadsafe(q.put_nowait, DONE)

    threading.Thread(target=worker, daemon=True).start()
    while True:
        get = asyncio.ensure_future(q.get())
        stop = asyncio.ensure_future(cancel.wait())
        done, _ = await asyncio.wait({get, stop}, return_when=asyncio.FIRST_COMPLETED)
        if stop in done:
            get.cancel()
            resp = holder.get("resp")
            if resp is not None:
                try:
                    resp.close()
                except Exception:
                    pass
            return
        stop.cancel()
        item = get.result()
        if item is DONE:
            return
        if isinstance(item, Exception):
            raise item
        yield item


def iter_sse_data(line: str) -> str | None:
    line = line.strip()
    if line.startswith("data:"):
        return line[5:].strip()
    return None
