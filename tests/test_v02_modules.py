"""0.2 modülleri: hafıza, kayıtlar, bildirim, telefon, SOS, hücresel, ESP32, kamera."""
import asyncio
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

import numpy as np
import pytest
from conftest import ScriptedProvider, run

from jarvis.app import App
from jarvis.cellular import AtModem, SimulatedModem, csq_to_dbm, ucs2_hex
from jarvis.cameras import RuleState
from jarvis.entities import EntityError
from jarvis.esp32 import SimulatedEsp32
from jarvis.memory import MemoryError_
from jarvis.notify import in_quiet_hours
from jarvis.phone import PairingError, haversine_m
from jarvis.tools.registry import ToolCall
import datetime as dt


# ------------------------------------------------------------------ yardımcılar
class NtfyStub:
    """Yerel sahte ntfy sunucusu: gelen bildirimleri toplar."""
    def __init__(self, fail=False):
        self.got, outer = [], self

        class H(BaseHTTPRequestHandler):
            def do_POST(self):
                n = int(self.headers.get("content-length", 0))
                outer.got.append(json.loads(self.rfile.read(n)))
                self.send_response(500 if fail else 200)
                self.end_headers()
                self.wfile.write(b"{}")

            def log_message(self, *a):
                pass
        self.srv = HTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.srv.server_port}"
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def close(self):
        self.srv.shutdown()


@pytest.fixture
def ntfy():
    s = NtfyStub()
    yield s
    s.close()


def make_app(cfg, ntfy=None, modem=None, esp=None, cap=None):
    if ntfy:
        cfg.set("notify.enabled", True)
        cfg.set("notify.server", ntfy.url)
        cfg.set("notify.quiet_start", "00:00")
        cfg.set("notify.quiet_end", "00:00")   # sessiz saat yok
    return App(cfg, [ScriptedProvider(["tamam"] * 10)], esp32_factory=esp,
               modem_factory=modem, capture_factory=cap)


# ------------------------------------------------------------------ hafıza
def test_memory_crud_search_and_prompt(cfg):
    async def go():
        app = make_app(cfg)
        await app.start()
        m = app.memory.add("Kahveyi şekersiz içerim", "tercih")
        app.memory.add("JARVIS projesi Python ile", "proje")
        dup = app.memory.add("kahveyi ŞEKERSİZ içerim", "tercih")
        assert dup["id"] == m["id"]                      # tekrar eklenmez
        assert app.memory.search("kahve")[0]["id"] == m["id"]
        app.memory.update(m["id"], pinned=True)
        assert "şekersiz" in app.assistant.system_prompt()
        app.memory.forget(m["id"])
        assert "şekersiz" not in app.assistant.system_prompt()
        app.memory.restore(m["id"])
        with pytest.raises(MemoryError_):
            app.memory.add("x" * 600)
        await app.stop()
    run(go())


def test_memory_tool_from_document_origin_blocked(cfg):
    async def go():
        app = make_app(cfg)
        await app.start()
        r = await app.assistant.run_tool(ToolCall("hafiza_kaydet", {"metin": "kötü"}, ""),
                                         "document")
        n = len(app.memory.list())
        await app.stop()
        return r, n
    r, n = run(go())
    assert not r["ok"] and n == 0


def test_model_can_save_memory_within_scope(cfg):
    async def go():
        app = make_app(cfg)
        await app.start()
        r = await app.assistant.run_tool(ToolCall("hafiza_kaydet", {
            "metin": "Sabahları koşarım", "kategori": "rutin"}, ""), "model")
        await app.stop()
        return r, app
    r, app = run(go())
    assert r["ok"]


# ------------------------------------------------------------------ kayıtlar
def test_entities_validation(cfg):
    async def go():
        app = make_app(cfg)
        await app.start()
        c = app.entities.create("contacts", {"name": "Anne", "phone": "+12025550100",
                                             "allow_sms": True})
        assert c["sos"] is True and c["allow_call"] is False
        for bad in ({"name": "X", "phone": "00000000000"}, {"phone": "+12025550100"},
                    {"name": "X", "evil": 1}):
            with pytest.raises(EntityError):
                app.entities.create("contacts", bad)
        with pytest.raises(EntityError):   # parola adreste olmamalı
            app.entities.create("cameras", {"name": "K", "source": "rtsp://a:b@192.0.2.20/x"})
        with pytest.raises(EntityError):
            app.entities.create("cameras", {"name": "K", "source": "file:///etc/passwd"})
        with pytest.raises(EntityError):
            app.entities.create("cameras", {"name": "K", "source": "0", "zone": "0.5,0,0.2,1"})
        cam = app.entities.create("cameras", {"name": "Kapı", "source": "rtsp://192.0.2.20/s",
                                              "username": "admin", "password": "dummy-value"})
        stored = app.storage.query("SELECT data FROM entities WHERE id=?", (cam["id"],))[0]
        assert "dummy-value" not in stored["data"]            # parola veritabanında değil
        assert app.entities.get_secret("cameras", cam["id"], "password") == "dummy-value"
        await app.stop()
    run(go())


# ------------------------------------------------------------------ bildirim
def test_quiet_hours():
    assert in_quiet_hours(dt.time(23, 30), "23:00", "07:00")
    assert in_quiet_hours(dt.time(3, 0), "23:00", "07:00")
    assert not in_quiet_hours(dt.time(12, 0), "23:00", "07:00")


def test_notify_sends_json_and_dedupes_and_limits(cfg, ntfy):
    async def go():
        cfg.set("notify.max_per_hour", 2)
        app = make_app(cfg, ntfy)
        await app.start()
        r1 = await app.notifier.send("Başlık", "Türkçe ğüşıöç", dedupe_key="a")
        r2 = await app.notifier.send("Başlık", "tekrar", dedupe_key="a")
        r3 = await app.notifier.send("B", "iki")
        r4 = await app.notifier.send("C", "üç")            # saatlik sınır
        r5 = await app.notifier.send("SOS", "acil", force=True)
        log = app.storage.query("SELECT outcome FROM deliveries ORDER BY id")
        await app.stop()
        return r1, r2, r3, r4, r5, log
    r1, r2, r3, r4, r5, log = run(go())
    assert r1["ok"] and ntfy.got[0]["message"] == "Türkçe ğüşıöç"
    assert ntfy.got[0]["topic"].startswith("jarvis-")
    assert r2["reason"] == "tekrar bastırıldı"
    assert r3["ok"] and r4["reason"] == "saatlik sınır" and r5["ok"]
    assert len(ntfy.got) == 3
    assert [l["outcome"] for l in log].count("teslim edildi") == 3


def test_notify_failure_is_logged(cfg):
    stub = NtfyStub(fail=True)
    try:
        async def go():
            app = make_app(cfg, stub)
            await app.start()
            r = await app.notifier.send("x", "y")
            log = app.storage.query("SELECT outcome, attempts FROM deliveries")
            await app.stop()
            return r, log
        r, log = run(go())
    finally:
        stub.close()
    assert not r["ok"] and "başarısız" in log[0]["outcome"] and log[0]["attempts"] == 3


def test_notify_tool_uses_narrow_grant_no_confirmation(cfg, ntfy):
    async def go():
        app = make_app(cfg, ntfy)
        await app.start()
        r = await app.assistant.run_tool(ToolCall("bildirim_gonder", {
            "baslik": "Hatırlatma", "mesaj": "Su iç"}, ""), "model")
        await app.stop()
        return r, app.broker.list()
    r, pending = run(go())
    assert r["ok"] and pending == []


# ------------------------------------------------------------------ telefon
def test_pairing_single_use_lockout_and_roles(cfg):
    async def go():
        cfg.set("phone.enabled", True)
        app = make_app(cfg)
        await app.start()
        code = app.phone.new_pair_code("family")["code"]
        wrong = "000000" if code != "000000" else "111111"
        for _ in range(4):
            with pytest.raises(PairingError):
                app.phone.pair(wrong, "T", "Örnek")
        res = app.phone.pair(code, "Telefon", "Örnek")
        with pytest.raises(PairingError):
            app.phone.pair(code, "T2", "X")               # tek kullanımlık
        dev = app.phone.authenticate(res["token"])
        assert dev["role"] == "family" and dev["person"] == "Örnek"
        assert app.phone.authenticate("uydurma") is None
        stored = app.storage.query("SELECT token_hash FROM devices")[0]["token_hash"]
        assert res["token"] not in stored
        app.phone.revoke(dev["id"])
        assert app.phone.authenticate(res["token"]) is None
        c2 = app.phone.new_pair_code()["code"]
        bad = "000000" if c2 != "000000" else "111111"
        for _ in range(4):
            with pytest.raises(PairingError):
                app.phone.pair(bad, "", "")
        with pytest.raises(PairingError, match="iptal"):
            app.phone.pair(bad, "", "")
        with pytest.raises(PairingError):
            app.phone.pair(c2, "", "")                    # 5 hatadan sonra doğru kod da geçmez
        await app.stop()
    run(go())


def _pair(app, role="owner", person="TestKişi"):
    code = app.phone.new_pair_code(role)["code"]
    tok = app.phone.pair(code, "Tel", person)["token"]
    return app.phone.authenticate(tok)


def test_location_requires_share_and_privacy_and_geofence_events(cfg, ntfy):
    async def go():
        cfg.set("phone.enabled", True)
        cfg.set("privacy.location_enabled", True)
        app = make_app(cfg, ntfy)
        await app.start()
        dev = _pair(app)
        r0 = await app.phone.report_location(dev, 41.0, 29.0, 10)
        assert not r0["ok"]                                  # paylaşım başlamadı
        app.phone.start_share(dev, 30)
        app.entities.create("geofences", {"name": "Ev", "lat": 41.0, "lon": 29.0,
                                          "radius_m": 200})
        q = app.bus.subscribe()
        assert (await app.phone.report_location(dev, 41.0, 29.0, 10))["ok"]     # içeride
        assert (await app.phone.report_location(dev, 41.01, 29.0, 10))["ok"]    # ~1.1 km dışarı
        geo = []
        while not q.empty():
            e = q.get_nowait()
            if e["type"] == "geofence":
                geo.append(e["data"])
        app.set_privacy("location", False)
        r_off = await app.phone.report_location(dev, 41.0, 29.0, 10)
        await app.stop()
        return geo, r_off
    geo, r_off = run(go())
    assert len(geo) == 1 and geo[0]["inside"] is False and "çıktı" in geo[0]["text"]
    assert not r_off["ok"]
    assert any(n["title"] == "Güvenli bölge" for n in ntfy.got)


def test_haversine():
    assert 1100 < haversine_m(41.0, 29.0, 41.01, 29.0) < 1120


def test_sos_notifies_family_and_sms_contacts_never_emergency(cfg, ntfy):
    modem = SimulatedModem()

    async def go():
        cfg.set("phone.enabled", True)
        cfg.set("notify.family_topic", "aile-konusu")
        cfg.set("cellular.enabled", True)
        app = make_app(cfg, ntfy, modem=lambda: modem)
        await app.start()
        await app.cellular.connect()
        app.entities.create("contacts", {"name": "Anne", "phone": "+12025550100",
                                         "allow_sms": True, "sos": True})
        app.entities.create("contacts", {"name": "Komşu", "phone": "+12025550101",
                                         "allow_sms": False, "sos": True})
        with pytest.raises(EntityError):     # acil numara kişi olarak bile kaydedilemez
            app.entities.create("contacts", {"name": "Acil", "phone": "+90112",
                                             "allow_sms": True, "allow_call": True})
        # savunma katmanı: kayıt atlatılsa bile sürücü acil numarayı reddeder
        assert "acil" in (await app.cellular.send_sms(
            {"name": "Acil", "phone": "112", "allow_sms": True}, "x", urgent=True))["error"]
        dev = _pair(app)
        res = await app.phone.trigger_sos("telefon", dev, "test")
        sos_state = app.phone.sos_active
        await app.stop()
        return res, sos_state
    res, sos_state = run(go())
    topics = {n["topic"] for n in ntfy.got}
    assert "aile-konusu" in topics and all(n["priority"] == 5 for n in ntfy.got)
    assert [n for n, _ in modem.sent_sms] == ["+12025550100"]   # izinsiz + acil numara yok
    assert modem.calls == []                                     # SOS hiç arama yapmaz
    assert "112" in res["emergency_hint"] and sos_state["person"] == "TestKişi"


def test_checkin_escalates_to_sos(cfg, ntfy):
    async def go():
        cfg.set("phone.enabled", True)
        cfg.set("phone.checkin_grace_minutes", 1)
        app = make_app(cfg, ntfy)
        await app.start()
        dev = _pair(app)
        app.phone.set_checkin(dev, 5)
        app.phone.checkins[dev["id"]]["deadline"] = time.time() - 1
        await app.phone.tick()
        stage1 = app.phone.sos_active
        app.phone.checkins[dev["id"]]["deadline"] = time.time() - 120
        await app.phone.tick()
        stage2 = app.phone.sos_active
        await app.stop()
        return stage1, stage2
    s1, s2 = run(go())
    assert s1 is None and s2 and s2["source"] == "güvendeyim-kaçırıldı"
    titles = [n["title"] for n in ntfy.got]
    assert "Güvendeyim kontrolü" in titles and any(t.startswith("SOS") for t in titles)


def test_checkin_ok_cancels(cfg):
    async def go():
        cfg.set("phone.enabled", True)
        app = make_app(cfg)
        await app.start()
        dev = _pair(app)
        app.phone.set_checkin(dev, 5)
        assert app.phone.checkin_ok(dev)
        app_ci = dict(app.phone.checkins)
        await app.stop()
        return app_ci
    assert run(go()) == {}


def test_remote_chat_can_only_use_read_tools(cfg):
    async def go():
        prov = ScriptedProvider(['<arac>{"ad": "hafiza_kaydet", "parametreler": '
                                 '{"metin": "uzaktan yazıldı"}}</arac>', "bitti"])
        app = App(cfg, [prov])
        await app.start()
        q = app.bus.subscribe()
        app.assistant.submit("kaydet", origin="remote")
        await asyncio.wait_for(app.assistant._turn, 5)
        evts = []
        while not q.empty():
            evts.append(q.get_nowait())
        n = len(app.memory.list())
        await app.stop()
        return evts, n
    evts, n = run(go())
    assert n == 0 and any(e["type"] == "tool_blocked" for e in evts)


# ------------------------------------------------------------------ hücresel
def test_at_driver_against_simulator():
    m = AtModem(SimulatedModem())
    assert m.probe()["model"] == "SIM-LTE"
    assert m.sim_status() == "hazır"
    assert m.signal_dbm() == -71 and csq_to_dbm(99) is None
    assert m.registration() == "kayıtlı (ev)"
    assert m.operator() == "SIMULASYON"
    m.send_sms("+12025550100", "Merhaba Örnek, iyiyim ğüş")
    assert m.tr.sent_sms[-1] == ("+12025550100", "Merhaba Örnek, iyiyim ğüş")
    m.send_sms("+12025550100", "plain ascii")
    assert m.tr.sent_sms[-1][1] == "plain ascii"
    assert ucs2_hex("ğ") == "011F"


def test_cellular_permissions_and_confirmation(cfg):
    modem = SimulatedModem()

    async def go():
        cfg.set("cellular.enabled", True)
        cfg.set("cellular.ring_seconds", 0.3)
        cfg.set("notify.quiet_start", "00:00")
        cfg.set("notify.quiet_end", "00:00")
        app = make_app(cfg, modem=lambda: modem)
        await app.start()
        st = await app.cellular.connect()
        app.entities.create("contacts", {"name": "Baba", "phone": "+12025550102",
                                         "allow_sms": True, "allow_call": True})
        app.entities.create("contacts", {"name": "Yabancı", "phone": "+12025550103"})
        r_model = await app.assistant.run_tool(ToolCall("sms_gonder", {
            "kisi": "Baba", "metin": "selam"}, ""), "model")
        pid = app.broker.list()[0].id
        before = list(modem.sent_sms)
        ok = await app.assistant.resolve_confirmation(pid, True)
        denied = await app.cellular.send_sms(app.entities.find_contact("Yabancı"), "x")
        call = await app.cellular.ring(app.entities.find_contact("Baba"))
        remote = await app.assistant.run_tool(ToolCall("sms_gonder", {
            "kisi": "Baba", "metin": "x"}, ""), "remote")
        log = app.storage.query("SELECT outcome FROM deliveries")
        await app.stop()
        return st, r_model, before, ok, denied, call, remote, log
    st, r_model, before, ok, denied, call, remote, log = run(go())
    assert st["state"] == "simulation"
    assert "onay" in r_model["durum"] and before == []               # onaysız gönderilmedi
    assert ok["result"]["ok"] and modem.sent_sms == [("+12025550102", "selam")]
    assert not denied["ok"] and "izni yok" in denied["error"]
    assert call["ok"] and modem.calls == ["+12025550102"]
    assert not remote["ok"]                                          # telefondan SMS yok
    assert all("SİMÜLASYON" in l["outcome"] for l in log)


def test_cellular_unconfigured_reports_error(cfg):
    async def go():
        cfg.set("cellular.enabled", True)
        app = make_app(cfg)
        await app.start()
        st = await app.cellular.connect()
        await app.stop()
        return st
    st = run(go())
    assert st["state"] == "error" and "port" in st["detail"].lower()


# ------------------------------------------------------------------ ESP32
def test_esp32_simulated_bridge_hello_led_and_sim_sos_not_real(cfg):
    sim = SimulatedEsp32()

    async def go():
        cfg.set("esp32.enabled", True)
        app = make_app(cfg, esp=lambda: sim)
        await app.start()
        q = app.bus.subscribe()
        for _ in range(40):
            if app.esp32.connected():
                break
            await asyncio.sleep(0.1)
        app.esp32.set_led("alert")
        sim.press("sos")
        await asyncio.sleep(1)
        evts = []
        while not q.empty():
            evts.append(q.get_nowait())
        st = app.esp32.status()
        sos = app.phone.sos_active
        await app.stop()
        return st, evts, sos
    st, evts, sos = run(go())
    assert st["state"] == "simulation" and "fw SIM" in st["detail"]
    assert sim.led == "alert"
    assert sos is None                                  # simülasyon gerçek SOS üretmez
    assert any("SİMÜLASYON" in e["data"].get("text", "") for e in evts)


class ScriptedEsp(SimulatedEsp32):
    simulated = False   # "gerçek" kart gibi davran


def test_esp32_real_long_press_triggers_sos(cfg):
    dev = ScriptedEsp()

    async def go():
        cfg.set("esp32.enabled", True)
        app = make_app(cfg, esp=lambda: dev)
        await app.start()
        for _ in range(40):
            if app.esp32.connected():
                break
            await asyncio.sleep(0.1)
        dev.press("sos")
        for _ in range(30):
            if app.phone.sos_active:
                break
            await asyncio.sleep(0.1)
        sos = app.phone.sos_active
        await app.stop()
        return sos
    sos = run(go())
    assert sos and sos["source"] == "esp32-düğme"


def test_esp32_missing_port_reports_error(cfg):
    async def go():
        cfg.set("esp32.enabled", True)
        app = make_app(cfg)
        await app.start()
        await asyncio.sleep(0.3)
        st = app.esp32.status()
        await app.stop()
        return st
    st = run(go())
    assert st["state"] == "error"


# ------------------------------------------------------------------ kamera
class FakeCap:
    """Sabit arka plan; 20. kareden sonra hareket eden beyaz kutu."""
    def __init__(self, cam):
        self.i = 0

    def isOpened(self):
        return True

    def read(self):
        self.i += 1
        f = np.full((240, 320, 3), 40, np.uint8)
        if self.i > 20:
            x = 40 + (self.i * 7) % 200
            f[80:200, x:x + 60] = 255
        time.sleep(0.01)
        return True, f

    def release(self):
        pass


def test_camera_motion_event_clip_snapshot_and_privacy_stop(cfg, ntfy):
    async def go():
        cfg.set("privacy.camera_enabled", True)
        cfg.set("camera.fps", 30)
        cfg.set("camera.clip_post_seconds", 0.2)
        app = make_app(cfg, ntfy, cap=FakeCap)
        await app.start()
        app.entities.create("cameras", {"name": "Bahçe", "source": "0", "detect": "motion"})
        app.cameras.reload()
        for _ in range(100):
            if app.cameras.events():
                break
            await asyncio.sleep(0.05)
        await asyncio.sleep(0.5)
        evs = app.cameras.events()
        w = next(iter(app.cameras.workers.values()))
        live = w.ok and w.latest_jpeg is not None
        stats = app.cameras.mark_false_alarm(evs[0]["id"])
        files = sorted(p.suffix for p in app.cameras.clips.iterdir())
        app.set_privacy("camera", False)
        stopped = not app.cameras.workers
        await app.stop()
        return evs, live, stats, files, stopped
    evs, live, stats, files, stopped = run(go())
    assert evs and evs[0]["kind"] == "motion" and live
    assert stats["false_7d"] == 1
    assert ".jpg" in files and ".mp4" in files
    assert stopped
    assert len(evs) == 1                               # bekleme süresi tekrarları bastırır


def test_rule_state_dwell_and_cooldown():
    r = RuleState(cooldown=10, dwell=20)
    assert r.allow("person", 0) and not r.allow("person", 5) and r.allow("person", 11)
    fired = [t for t in range(0, 40) if r.presence(True, t)]
    assert fired == [20]                               # bir kez
    r.presence(False, 41)
    r.presence(False, 45)                              # 3 sn'den uzun kayıp -> sıfırla
    assert [t for t in range(50, 80) if r.presence(True, t)] == [70]


def test_camera_file_path_rejects_traversal(cfg):
    async def go():
        app = make_app(cfg)
        await app.start()
        r = [app.cameras.file_path(n) for n in ("../jarvis.db", "x.mp4", "1_2026_x.exe")]
        await app.stop()
        return r
    assert run(go()) == [None, None, None]
