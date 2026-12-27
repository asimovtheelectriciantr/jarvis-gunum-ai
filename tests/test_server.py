"""Canlı sunucu testi: gerçek uvicorn sürecinde yetki, host kontrolü ve sohbet akışı."""
import json
import socket
import threading
import time
import urllib.error
import urllib.request

import pytest
import uvicorn
from conftest import ScriptedProvider

from jarvis.app import App
from jarvis.server import create_app

TOKEN = "fake-local"


@pytest.fixture
def server(cfg):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    core = App(cfg, [ScriptedProvider(["Merhaba, ben test modeliyim."] * 5)])
    srv = uvicorn.Server(uvicorn.Config(create_app(core, TOKEN), host="127.0.0.1", port=port,
                                        log_level="error"))
    th = threading.Thread(target=srv.run, daemon=True)
    th.start()
    for _ in range(100):
        if srv.started:
            break
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}", core
    srv.should_exit = True
    th.join(timeout=5)


def req(url, method="GET", body=None, token=TOKEN, host=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["X-Jarvis-Token"] = token
    if host:
        headers["Host"] = host
    r = urllib.request.Request(url, data=json.dumps(body).encode() if body is not None else None,
                               headers=headers, method=method)
    try:
        with urllib.request.urlopen(r, timeout=5) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def test_api_requires_token(server):
    base, _ = server
    assert req(base + "/api/status", token=None)[0] == 401
    assert req(base + "/api/status", token="yanlis")[0] == 401
    code, body = req(base + "/api/status")
    assert code == 200 and json.loads(body)["modules"]["phone"]["state"] == "disabled"


def test_dns_rebinding_host_rejected(server):
    base, _ = server
    assert req(base + "/api/status", host="evil.example.com")[0] == 401
    assert req(base + "/", token=None, host="evil.example.com")[0] == 400


def test_index_embeds_token_and_csp(server):
    base, _ = server
    with urllib.request.urlopen(base + "/") as r:
        html = r.read().decode()
        assert TOKEN in html and "__JARVIS_TOKEN__" not in html
        assert "frame-ancestors 'none'" in r.headers["Content-Security-Policy"]


def test_chat_roundtrip_and_history(server):
    base, _ = server
    assert req(base + "/api/chat", "POST", {"text": "selam"})[0] == 200
    for _ in range(50):
        code, body = req(base + "/api/history")
        hist = json.loads(body)
        if any(m["role"] == "assistant" for m in hist):
            break
        time.sleep(0.05)
    assert hist[-1]["content"] == "Merhaba, ben test modeliyim."
    assert req(base + "/api/chat", "POST", {"text": "   "})[0] == 400


def test_wipe_endpoint_only_creates_confirmation(server):
    base, core = server
    core.storage.add_message("main", "user", "kalsın")
    code, body = req(base + "/api/data/wipe", "POST", {"scope": "all"})
    assert code == 200 and "onay" in json.loads(body)["durum"]
    assert core.storage.recent_messages("main")
    assert req(base + "/api/confirm", "POST", {"id": "uydurma", "approve": True})[0] == 409


def test_settings_cannot_open_network_bind(server):
    base, core = server
    code, _ = req(base + "/api/settings", "POST", {"changes": {"server.host": "0.0.0.0"}})
    assert code == 400 and core.cfg.get("server.host") == "127.0.0.1"


def test_sse_stream_sends_hello(server):
    base, _ = server
    r = urllib.request.urlopen(f"{base}/api/events?token={TOKEN}", timeout=5)
    first = b""
    while b"event: hello" not in first:
        first += r.readline()
    r.close()
    assert b"event: hello" in first


def test_privacy_toggle(server):
    base, core = server
    code, body = req(base + "/api/privacy", "POST", {"mic": False})
    assert code == 200 and json.loads(body)["mic"] is False
    assert core.recorder.enabled is False
    assert req(base + "/api/privacy", "POST", {"mic": "evet"})[0] == 400


def test_sse_history_is_marked_replay_and_pending_comes_from_status(server):
    base, core = server
    req(base + "/api/data/wipe", "POST", {"scope": "history"})
    pid = core.broker.list()[0].id
    req(base + "/api/confirm", "POST", {"id": pid, "approve": False})
    r = urllib.request.urlopen(f"{base}/api/events?token={TOKEN}", timeout=5)
    seen = b""
    while b"confirm_resolved" not in seen:
        seen += r.readline()
    r.close()
    replayed = [json.loads(l[6:]) for l in seen.split(b"\n") if l.startswith(b"data: {\"id\"")]
    assert replayed and all(e.get("replay") for e in replayed)
    assert json.loads(req(base + "/api/status")[1])["pending_confirmations"] == []


def mreq(base, path, body=None, token=None, host=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["X-Device-Token"] = token
    if host:
        headers["Host"] = host
    r = urllib.request.Request(base + path, data=json.dumps(body).encode() if body is not None
                               else None, headers=headers, method="POST" if body is not None
                               else "GET")
    try:
        with urllib.request.urlopen(r, timeout=5) as resp:
            return resp.status, json.loads(resp.read() or b"{}")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


def test_mobile_endpoints_security(server):
    base, core = server
    assert mreq(base, "/api/m/me")[0] == 403                     # telefon kapalı
    core.cfg.set("phone.enabled", True)
    core.cfg.set("phone.public_host", "pc.example.com")
    TS = "pc.example.com"
    # masaüstü sayfası ve API'si Tailscale adından ERİŞİLEMEZ
    assert req(base + "/api/status", host=TS)[0] == 401
    assert req(base + "/", token=None, host=TS)[0] == 400
    # mobil sayfa erişilebilir
    with urllib.request.urlopen(urllib.request.Request(base + "/m", headers={"Host": TS})) as r:
        assert "Telefonu eşleştir" in r.read().decode()
    assert mreq(base, "/api/m/me", host="evil.com")[0] == 401
    assert mreq(base, "/api/m/me", host=TS)[0] == 401           # anahtarsız
    code = core.phone.new_pair_code("family")["code"]
    s, r = mreq(base, "/api/m/pair", {"code": code, "name": "T", "person": "Örnek"}, host=TS)
    assert s == 200
    tok = r["token"]
    s, me = mreq(base, "/api/m/me", token=tok, host=TS)
    assert s == 200 and me["role"] == "family"
    assert mreq(base, "/api/m/feed", token=tok, host=TS)[0] == 403   # aile olayları göremez
    assert mreq(base, "/api/m/chat", {"text": "x"}, token=tok, host=TS)[0] == 403
    s, r = mreq(base, "/api/m/checkin", {"minutes": 30}, token=tok, host=TS)
    assert s == 200 and r["deadline"] > time.time()
    s, r = mreq(base, "/api/m/location", {"lat": 41, "lon": 29}, token=tok, host=TS)
    assert s == 200 and r["ok"] is False                           # konum anahtarı kapalı
    s, r = mreq(base, "/api/m/location", {"lat": "x", "lon": 29}, token=tok, host=TS)
    assert s == 400


def test_desktop_rejects_proxied_requests_even_with_loopback_host(server):
    """Tailscale serve Host'u 127.0.0.1 yapsa bile masaüstü uçları açılmamalı."""
    base, core = server
    for hdr in ({"X-Forwarded-For": "192.0.2.1"}, {"Tailscale-User-Login": "test"}):
        r = urllib.request.Request(base + "/api/status", headers={"X-Jarvis-Token": TOKEN,
                                                                   **hdr})
        with pytest.raises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(r, timeout=5)
        assert e.value.code == 401
        r = urllib.request.Request(base + "/", headers=hdr)
        with pytest.raises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(r, timeout=5)
        assert e.value.code == 400
    # telefon uçları vekil üzerinden çalışır
    core.cfg.set("phone.enabled", True)
    code = core.phone.new_pair_code()["code"]
    r = urllib.request.Request(base + "/api/m/pair", data=json.dumps(
        {"code": code, "name": "t", "person": "p"}).encode(), headers={
        "Content-Type": "application/json", "X-Forwarded-For": "192.0.2.1"}, method="POST")
    with urllib.request.urlopen(r, timeout=5) as resp:
        assert resp.status == 200
