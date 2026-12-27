"""Dağıtılan uygulamanın bağımsız ve çevrimdışı kabul denetimi.

Kişisel profil, sistem kasası, donanım, dinleme portu ve ağ istemcisi kullanılmaz.
"""
import asyncio
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path
import socket
import tempfile
import threading
from unittest.mock import AsyncMock, patch

from .app import App
from .config import Config
from .permissions import Risk
from .server import create_app
from .sources import read_source, download
from .agenda import stamp


def expect(value, name):
    if not value:
        raise RuntimeError("FAIL " + name)
    print("PASS " + name, flush=True)


def together(f, g):
    ready = threading.Barrier(2)

    def worker(fn):
        ready.wait(5)
        try:
            return fn()
        except ValueError:
            return None

    with ThreadPoolExecutor(2) as pool:
        return list(pool.map(worker, (f, g)))


async def response(app, path, host, token="", method="GET"):
    # ASGI çağrısı bellekte kalır. HTTP isteği gönderilmez.
    messages = []
    async def send(message):
        messages.append(message)

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    await app({"type": "http", "asgi": {"version": "3.0", "spec_version": "2.4"},
               "scheme": "https", "path": path, "query_string": b"", "http_version": "1.1",
               "method": method, "headers": [(b"host", host.encode()),
                                             (b"origin", ("https://" + host).encode()),
                                             (b"content-type", b"application/json"),
                                             (b"x-device-token", token.encode())]}, receive, send)
    return messages[0]["status"]


async def verify(a, b):
    t = datetime(2030, 1, 1, 9, 0)
    a.agenda.now = b.agenda.now = lambda: t
    title = "Örnek O'Connor • Türkçe ığüş"
    row = a.agenda.change(dict(action="add", title=title, when=stamp(t + timedelta(minutes=1))))
    expect(b.agenda.entries()[0]["title"] == title, "unicode-parameters")
    args = dict(id=row["id"], action="snooze", minutes=1, revision=1)
    edited = together(lambda: a.agenda.change(args), lambda: b.agenda.change(args))
    expect(sum(bool(r) for r in edited) == 1, "sqlite-version")
    t += timedelta(hours=2)
    sent = []
    a.agenda.desktop = b.agenda.desktop = sent.extend
    together(a.agenda.tick, b.agenda.tick)
    a.agenda.tick()
    expect(len(sent) == 1 and len(b.agenda.unread()) == 1, "single-alert")
    a.notifier.send = AsyncMock()
    await a.agenda.deliver(sent[0])
    expect(not a.notifier.send.called, "opt-in-only")
    code = a.phone.new_pair_code("owner")["code"]

    def pair():
        return a.phone.pair(code, "Test", "Test")
    devices = [d for d in together(pair, pair) if d]
    expect(len(devices) == 1, "one-use-pair")
    pa = a.broker.create("test", {}, "test", Risk.CRITICAL)
    take = lambda: a.broker.take(pa.id)
    expect(together(take, take).count(pa) == 1, "one-use-approval")
    host = "test.example.com"
    web = create_app(a)
    public = web.state.mobile
    expect(await response(public, "/m", host) == 403, "gateway-default-closed")
    a.cfg.set("phone.enabled", True)
    a.cfg.set("phone.public_host", host)
    for path in ("/", "/api/settings", "/api/agenda", "/api/history", "/static/app.js"):
        expect(await response(public, path, host, devices[0]["token"]) == 404,
               "no-desktop " + path)
    path = "/api/m/agenda"
    expect(await response(public, path, host) == 401, "mobile-auth")
    family = a.phone.pair(a.phone.new_pair_code("family")["code"], "Test", "Test")
    expect(await response(public, path, host, family["token"]) == 403, "role-isolation")
    expect(await response(public, path, host, devices[0]["token"]) == 200, "owner-read")
    a.phone.revoke(devices[0]["device_id"])
    expect(await response(public, path, host, devices[0]["token"]) == 401, "revocation")
    for value in ("file:///example", "https://example.invalid/"):
        try:
            download(value)
        except ValueError:
            continue
        raise RuntimeError("FAIL unknown-url")
    expect(True, "allowlist")
    feed = b"<rss><item><title>Test</title><link>https://example.invalid/</link></item></rss>"
    expect("invalid" not in read_source("tr", "", lambda _: feed)[0]["url"], "feed-link")
    a.bulletin.configure({"version": 0, "enabled": ["tr", "world"], "daily": True})

    def fake(key, city):
        if key == "world":
            raise TimeoutError()
        return read_source("tr", "", lambda _: feed)
    a.bulletin.reader = fake
    await asyncio.gather(a.bulletin.tick(), a.bulletin.tick())
    view = a.bulletin.view()
    expect(bool(view["sections"][0]["items"] and view["sections"][1]["note"])
           and len(a.agenda.unread()) == 2, "partial-daily-once")


async def isolated():
    with tempfile.TemporaryDirectory(prefix="jarvis-verify-") as folder, \
            patch.object(socket.socket, "connect", side_effect=RuntimeError("offline")), \
            patch("socket.getaddrinfo", side_effect=RuntimeError("offline")):
        cfg = Config(source=Path(folder) / "test.toml")
        cfg.set("paths.data_dir", folder)
        cfg.set("voice.speak_replies", False)
        a, b = App(cfg, []), App(cfg, [])
        try:
            await verify(a, b)
        finally:
            a.storage.close()
            b.storage.close()


def main():
    asyncio.run(isolated())
    print("JARVIS OFFLINE OK", flush=True)
    return 0
