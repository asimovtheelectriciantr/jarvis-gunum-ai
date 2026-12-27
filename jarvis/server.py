"""Yerel HTTP sunucusu (Starlette): REST + SSE olay akışı + arayüz dosyaları.

Güvenlik:
- Yalnızca 127.0.0.1'e bağlanır (config doğrular).
- Her açılışta rastgele oturum anahtarı üretilir; /api uçları bu anahtarı ister.
  Böylece tarayıcıda açık başka bir web sitesi yerel API'yi çağıramaz.
- Host başlığı kontrol edilir (DNS rebinding koruması).
"""
from __future__ import annotations

import asyncio
import hmac
import json
import logging
import secrets
import sys
from contextlib import asynccontextmanager
from pathlib import Path

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import (FileResponse, HTMLResponse, JSONResponse, Response,
                                 StreamingResponse)
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from .app import App
from .library import kiwix_allowed
from .config import PROJECT_ROOT
from .documents import DocumentError
from .settings_store import SettingsError, save, snapshot, validate_update
from .entities import SCHEMAS, EntityError
from .memory import MemoryError_
from .phone import PairingError
import urllib.parse
from .tools.registry import ToolCall

log = logging.getLogger("jarvis.server")
WEB = Path(__file__).parent / "web"
MAX_UPLOAD = 50 * 1024 * 1024
ALLOWED_HOSTS = {"127.0.0.1", "localhost"}

# Resmî, herkese açık şehir kamerası SAYFALARI. Yayınlar çekilip gömülmez (kullanım izni
# yok); yalnızca resmî sayfa kullanıcının tarayıcısında açılır. Algılama/kayıt yapılmaz.
PUBLIC_CAMERA_PAGES = [
    {"name": "Kahramanmaraş Büyükşehir Belediyesi — şehir kameraları (31)",
     "url": "https://kamera.kahramanmaras.bel.tr/"},
]
# Resmî, herkese açık trafik ve yol durumu sayfaları (KGM). Veri çekilmez; resmî sayfa açılır.
ROAD_NOTICE_PAGES = [
    {"name": "KGM — Kapalı yollar", "url": "https://yol.kgm.gov.tr/kapaliyollar"},
    {"name": "KGM — Trafik ve ulaşım bilgileri",
     "url": "https://www.kgm.gov.tr/Sayfalar/KGM/SiteTr/Trafik/TrafikveUlasimBilgileri.aspx"},
]


def create_app(core: App, token: str | None = None) -> Starlette:
    token = token or secrets.token_urlsafe(24)

    def host_of(request: Request) -> str:
        return (request.headers.get("host") or "").rsplit(":", 1)[0].strip("[]").lower()

    def proxied(request: Request) -> bool:
        """Tailscale serve vb. vekil sunucudan gelen istek mi? (Host yeniden yazılsa bile)"""
        h = request.headers
        return any(k in h for k in ("x-forwarded-for", "x-forwarded-host", "forwarded",
                                    "x-forwarded-proto", "tailscale-user-login", "cf-ray",
                                    "cf-connecting-ip", "cf-access-jwt-assertion"))

    def authorized(request: Request) -> bool:
        host = host_of(request)
        if host not in ALLOWED_HOSTS or proxied(request):
            return False
        given = request.headers.get("x-jarvis-token") or request.query_params.get("token", "")
        return hmac.compare_digest(given.encode(), token.encode())

    def guard(handler):
        async def wrapped(request: Request):
            if not authorized(request):
                return JSONResponse({"error": "yetkisiz"}, status_code=401)
            try:
                return await handler(request)
            except (ValueError, json.JSONDecodeError) as e:
                return JSONResponse({"error": str(e)}, status_code=400)
        return wrapped

    async def body(request: Request) -> dict:
        raw = bytearray()
        async for part in request.stream():
            if len(raw) + len(part) > 200_000:
                raise ValueError("istek çok büyük")
            raw.extend(part)
        data = json.loads(raw or b"{}")
        if not isinstance(data, dict):
            raise ValueError("JSON nesnesi bekleniyordu")
        return data

    def frame_origins() -> list[str]:
        from urllib.parse import urlparse
        out = []
        for p in PUBLIC_CAMERA_PAGES + ROAD_NOTICE_PAGES:
            u = urlparse(p["url"])
            out.append(f"{u.scheme}://{u.netloc}")
        return out or ["'none'"]

    def tile_origin() -> str:
        from urllib.parse import urlparse
        u = urlparse(core.cfg.get("gods_eye.tile_url", ""))
        return f"{u.scheme}://{u.netloc}" if u.scheme == "https" and u.netloc else ""

    # --- sayfa
    async def index(request: Request):
        host = (request.headers.get("host") or "").rsplit(":", 1)[0]
        if host not in ALLOWED_HOSTS or proxied(request):
            return Response("yetkisiz host", status_code=400)
        html = (WEB / "index.html").read_text("utf-8").replace("__JARVIS_TOKEN__", token)
        return HTMLResponse(html, headers={
            "Cache-Control": "no-store",
            "Referrer-Policy": "no-referrer",
            "Content-Security-Policy": f"default-src 'self'; img-src 'self' data: {tile_origin()}; "
            f"frame-src {' '.join(frame_origins())}; "
            "media-src 'self' blob:; style-src 'self' 'unsafe-inline'; script-src 'self'; "
            "connect-src 'self'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'"})

    # --- olay akışı
    async def events(request: Request):
        q = core.bus.subscribe()

        async def gen():
            try:
                yield "retry: 2000\n\n"
                yield f"event: hello\ndata: {json.dumps(core.status(), default=str)}\n\n"
                for evt in core.bus.history()[-60:]:
                    # Geçmiş olaylar yalnızca akışta gösterilir, yeniden işlenmez.
                    old = {**evt, "replay": True}
                    yield f"data: {json.dumps(old, default=str, ensure_ascii=False)}\n\n"
                while True:
                    try:
                        evt = await asyncio.wait_for(q.get(), timeout=15)
                        yield f"data: {json.dumps(evt, default=str, ensure_ascii=False)}\n\n"
                    except asyncio.TimeoutError:
                        yield ": ping\n\n"
                    if await request.is_disconnected():
                        break
            finally:
                core.bus.unsubscribe(q)

        return StreamingResponse(gen(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache",
                                          "X-Accel-Buffering": "no"})

    async def agenda(request):
        if request.method == "POST":
            d = await body(request)
            if d.get("action") == "settings":
                core.bulletin.configure(d)
            elif d.get("action") == "refresh":
                await core.bulletin.refresh()
            elif d.get("action") != "search":
                core.agenda.change(d)
            query = d.get("query", "")
        else:
            query = ""
        return JSONResponse(core.bulletin.view(query), headers={"Cache-Control": "no-store"})

    async def m_agenda(request, dev):
        return JSONResponse(core.bulletin.view(mobile=True), headers={"Cache-Control": "no-store"})

    async def status(request):
        return JSONResponse(core.status())

    async def system_info(request):
        if core.cfg.get("test.isolated"):
            return JSONResponse(dict(host="Test", os="Test", cpu=0, mem=0, disks=[], uptime_h=0))
        import platform
        import time as _t
        import psutil
        vm = psutil.virtual_memory()
        info = {"host": platform.node(), "os": platform.platform(terse=True),
                "cpu": psutil.cpu_percent(interval=0.2), "cores": psutil.cpu_count(),
                "mem": vm.percent, "mem_free_gb": round(vm.available / 1e9, 1),
                "mem_total_gb": round(vm.total / 1e9, 1),
                "uptime_h": round((_t.time() - psutil.boot_time()) / 3600, 1)}
        disks = []
        for part in psutil.disk_partitions(all=False):
            if "cdrom" in part.opts or part.fstype == "":
                continue
            try:
                u = psutil.disk_usage(part.mountpoint)
            except OSError:
                continue
            disks.append({"mount": part.mountpoint, "pct": u.percent,
                          "free_gb": round(u.free / 1e9, 1)})
        info["disks"] = disks[:8]
        try:
            b = psutil.sensors_battery()
            if b:
                info["battery"] = round(b.percent)
                info["charging"] = bool(b.power_plugged)
        except Exception:
            pass
        info["net_up"] = any(st.isup for st in psutil.net_if_stats().values())
        # Windows Defender durumu (yalnızca Windows; en iyi çaba, hata yutulur)
        info["defender"] = None
        if sys.platform == "win32":
            try:
                import json as _j
                import subprocess
                out = await asyncio.to_thread(subprocess.run, [
                    "powershell", "-NoProfile", "-Command",
                    "Get-MpComputerStatus | Select-Object AntivirusEnabled,"
                    "RealTimeProtectionEnabled,AntivirusSignatureAge | ConvertTo-Json"],
                    capture_output=True, text=True, timeout=8)
                if out.returncode == 0 and out.stdout.strip():
                    d = _j.loads(out.stdout)
                    info["defender"] = {
                        "antivirus": bool(d.get("AntivirusEnabled")),
                        "realtime": bool(d.get("RealTimeProtectionEnabled")),
                        "signature_age_days": d.get("AntivirusSignatureAge")}
            except Exception:
                info["defender"] = {"error": "durum okunamadı"}
        return JSONResponse(info)

    async def chat(request):
        d = await body(request)
        text = str(d.get("text", "")).strip()
        if not text:
            raise ValueError("boş mesaj")
        if len(text) > 8000:
            raise ValueError("mesaj 8000 karakteri aşamaz")
        return JSONResponse({"turn": core.assistant.submit(text, origin="user")})

    async def stop(request):
        return JSONResponse(core.emergency_stop())

    async def interrupt(request):
        return JSONResponse({"interrupted": core.assistant.interrupt("kullanıcı kesti")})

    async def ptt_start(request):
        return JSONResponse(await core.ptt_start())

    async def ptt_stop(request):
        return JSONResponse(await core.ptt_stop())

    async def privacy(request):
        d = await body(request)
        for cap in ("mic", "camera", "location"):
            if cap in d:
                if not isinstance(d[cap], bool):
                    raise ValueError(f"{cap}: true/false")
                core.set_privacy(cap, d[cap])
        return JSONResponse(core.privacy())

    async def settings_get(request):
        if core.cfg.get("test.isolated"):
            return JSONResponse({"settings": snapshot(core.cfg), "secrets": {}})
        return JSONResponse({"settings": snapshot(core.cfg),
                             "secrets": {"anthropic": _has("anthropic"),
                                         "openai_compat": _has("openai_compat")}})

    async def settings_post(request):
        d = await body(request)
        changes = d.get("changes", {})
        if not isinstance(changes, dict):
            raise ValueError("changes bir nesne olmalı")
        try:
            clean = {k: validate_update(k, v) for k, v in changes.items()}
        except SettingsError as e:
            return JSONResponse({"error": str(e)}, status_code=400)
        for k, v in clean.items():
            core.cfg.set(k, v)
        if any(k.startswith("llm.") for k in clean):
            core.llm.reload()
            asyncio.create_task(core.llm.check())
        if any(k.startswith("voice.whisper") for k in clean):
            from .voice.stt import WhisperSTT
            core.stt = WhisperSTT(core.cfg.get("voice.whisper_model"),
                                  core.cfg.get("voice.whisper_device", "cpu"))
        if any(k.startswith("esp32.") for k in clean):
            core.esp32.restart()
        if any(k.startswith("cellular.") for k in clean):
            asyncio.create_task(core.cellular.connect())
        if any(k.startswith("camera.") for k in clean):
            core.cameras.reload()
        path = core.cfg.source or (PROJECT_ROOT / "config.toml")
        save(core.cfg, path)
        core.storage.audit("user", "settings", list(clean), "ok")
        core.bus.publish("settings_changed", {"keys": list(clean)}, source="settings",
                         feed=True)
        return JSONResponse({"ok": True, "settings": snapshot(core.cfg)})

    async def upload(request):
        if int(request.headers.get("content-length") or 0) > MAX_UPLOAD + 10_000:
            raise ValueError("dosya 50 MB sınırını aşıyor")
        form = await request.form(max_files=1, max_fields=5)
        f = form.get("file")
        if f is None or not hasattr(f, "read"):
            raise ValueError("dosya yok")
        data = await f.read()
        if len(data) > MAX_UPLOAD:
            raise ValueError("dosya 50 MB sınırını aşıyor")
        try:
            info = await asyncio.to_thread(core.ingest_document, f.filename or "belge", data)
        except DocumentError as e:
            return JSONResponse({"error": str(e)}, status_code=422)
        return JSONResponse(info)

    async def summarize(request):
        doc_id = request.path_params["doc_id"]
        d = await body(request)
        call = ToolCall("belge_ozetle", {"belge_id": doc_id,
                                         "odak": str(d.get("focus", ""))[:200]}, "")
        try:
            res = await core.assistant.run_tool(call, origin="user")
        except DocumentError as e:
            return JSONResponse({"error": str(e)}, status_code=404)
        return JSONResponse(res, status_code=200 if res.get("ok") else 400)

    async def documents(request):
        return JSONResponse(core.storage.list_documents())

    async def tasks(request):
        return JSONResponse(core.tasks.list())

    async def task_cancel(request):
        return JSONResponse({"ok": core.tasks.cancel(request.path_params["task_id"])})

    async def confirm(request):
        d = await body(request)
        res = await core.assistant.resolve_confirmation(str(d.get("id", "")),
                                                        bool(d.get("approve") is True))
        return JSONResponse(res, status_code=200 if res.get("ok") else 409)

    async def wipe(request):
        """Veri silme isteği doğrudan silmez: onay kartı oluşturur."""
        d = await body(request)
        call = ToolCall("veri_sil", {"kapsam": d.get("scope", "")}, "")
        return JSONResponse(await core.assistant.run_tool(call, origin="user"))

    async def audit(request):
        return JSONResponse(core.storage.list_audit(200))

    async def history(request):
        return JSONResponse(core.storage.recent_messages(core.assistant.conv_id, 60))

    async def simulation(request):
        d = await body(request)
        core.set_simulation(bool(d.get("enabled") is True))
        return JSONResponse({"enabled": core.cfg.get("simulation.enabled")})

    async def recheck(request):
        return JSONResponse(await core.llm.check())

    async def tts_file(request):
        p = core.tts.path_for(request.path_params["name"])
        if not p:
            return Response(status_code=404)
        return FileResponse(p, media_type="audio/wav")

    # ================================================================ v0.2 masaüstü
    async def memory_list(request):
        return JSONResponse(core.memory.list(include_deleted=True))

    async def memory_add(request):
        d = await body(request)
        try:
            m = core.memory.add(d.get("text", ""), d.get("category", "genel"), "user",
                                bool(d.get("pinned")))
        except MemoryError_ as e:
            return JSONResponse({"error": str(e)}, status_code=400)
        core.storage.audit("user", "memory_add", {"id": m["id"]}, "ok")
        return JSONResponse(m)

    async def memory_edit(request):
        mid = int(request.path_params["mid"])
        d = await body(request)
        action = d.get("action", "update")
        try:
            if action == "forget":
                ok = core.memory.forget(mid)
            elif action == "restore":
                ok = core.memory.restore(mid)
            elif action == "purge":
                ok = core.memory.purge(mid)
            else:
                return JSONResponse(core.memory.update(mid, d.get("text"), d.get("category"),
                                                       d.get("pinned")))
        except MemoryError_ as e:
            return JSONResponse({"error": str(e)}, status_code=400)
        core.storage.audit("user", f"memory_{action}", {"id": mid}, str(ok))
        return JSONResponse({"ok": ok})

    async def entity_schema(request):
        return JSONResponse({k: {n: {"type": f.type, "label": f.label, "required": f.required,
                                     "choices": list(f.choices), "secret": f.secret,
                                     "default": f.default}
                                 for n, f in v.items()} for k, v in SCHEMAS.items()})

    async def entity_list(request):
        kind = request.path_params["kind"]
        if kind not in SCHEMAS:
            return JSONResponse({"error": "bilinmeyen tür"}, status_code=404)
        return JSONResponse(core.entities.list(kind))

    async def entity_create(request):
        kind = request.path_params["kind"]
        d = await body(request)
        try:
            e = core.entities.create(kind, d)
        except EntityError as ex:
            return JSONResponse({"error": str(ex)}, status_code=400)
        core.storage.audit("user", f"{kind}_create", {"id": e["id"]}, "ok")
        if kind == "cameras":
            core.cameras.reload()
        return JSONResponse(e)

    async def entity_edit(request):
        kind, eid = request.path_params["kind"], int(request.path_params["eid"])
        d = await body(request)
        try:
            if d.pop("_delete", False):
                ok = core.entities.delete(kind, eid)
                res = {"ok": ok}
            else:
                res = core.entities.update(kind, eid, d)
        except EntityError as ex:
            return JSONResponse({"error": str(ex)}, status_code=400)
        core.storage.audit("user", f"{kind}_edit", {"id": eid}, "ok")
        if kind == "cameras":
            core.cameras.reload()
        return JSONResponse(res)

    async def notify_info(request):
        server = core.cfg.get("notify.server", "https://ntfy.sh").rstrip("/")
        topic = core.notifier.topic()
        return JSONResponse({"server": server, "topic": topic,
                             "subscribe_url": f"{server}/{topic}",
                             "status": core.notifier.status()})

    async def notify_test(request):
        res = await core.notifier.send("JARVIS test", "Bu bir deneme bildirimidir. Görüyorsan "
                                       "bildirimler çalışıyor.", tags=["white_check_mark"],
                                       force=True)
        return JSONResponse(res, status_code=200 if res.get("ok") else 502)

    async def deliveries(request):
        return JSONResponse(core.storage.query(
            "SELECT * FROM deliveries ORDER BY id DESC LIMIT 100"))

    async def phone_pair_code(request):
        d = await body(request)
        if not core.cfg.get("phone.enabled"):
            return JSONResponse({"error": "Önce Kurulum > Telefon'dan etkinleştirin."},
                                status_code=400)
        try:
            return JSONResponse(core.phone.new_pair_code(d.get("role", "owner")))
        except PairingError as e:
            return JSONResponse({"error": str(e)}, status_code=400)

    async def phone_info(request):
        host = core.cfg.get("phone.public_host") or ""
        return JSONResponse({"enabled": core.cfg.get("phone.enabled"),
                             "url": f"https://{host}/m" if host else None,
                             "local_url": f"http://127.0.0.1:{request.url.port}/m",
                             "devices": core.phone.devices()})

    async def phone_revoke(request):
        return JSONResponse({"ok": core.phone.revoke(request.path_params["dev"])})

    async def sos_desktop(request):
        d = await body(request)
        return JSONResponse(await core.phone.trigger_sos("bilgisayar", None,
                                                         str(d.get("note", ""))[:200]))

    async def sos_resolve(request):
        return JSONResponse({"ok": core.phone.resolve_sos("user")})

    async def map_data(request):
        loc_on = core.privacy()["location"]
        locs = core.phone.latest_locations() if loc_on else []
        for l in locs:
            l["trail"] = core.phone.trail(l["device_id"], 2)
        cams = [{"id": c["id"], "name": c["name"], "lat": c.get("lat"), "lon": c.get("lon")}
                for c in core.entities.list("cameras") if c.get("lat") is not None]
        return JSONResponse({"locations": locs, "geofences": core.entities.list("geofences"),
                             "cameras": cams, "tile_url": core.cfg.get("gods_eye.tile_url"),
                             "center": core.cfg.get("gods_eye.center"),
                             "zoom": core.cfg.get("gods_eye.zoom"),
                             "location_enabled": loc_on,
                             "public_cameras": PUBLIC_CAMERA_PAGES,
                             "road_notices": {"configured": True,
                                              "pages": ROAD_NOTICE_PAGES,
                                              "detail": "KGM resmî yol/trafik duyuruları"}})

    async def cam_events(request):
        return JSONResponse(core.cameras.events(60))

    async def cam_false(request):
        d = await body(request)
        return JSONResponse(core.cameras.mark_false_alarm(int(request.path_params["eid"]),
                                                          d.get("value", True) is True))

    async def cam_file(request):
        p = core.cameras.file_path(request.path_params["name"])
        if not p:
            return Response(status_code=404)
        return FileResponse(p)

    async def cam_mjpeg(request):
        cid = int(request.path_params["cid"])

        async def gen():
            last = None
            while not await request.is_disconnected():
                w = core.cameras.workers.get(cid)
                if not w or not core.privacy()["camera"]:
                    break
                if w.latest_jpeg and w.latest_jpeg is not last:
                    last = w.latest_jpeg
                    yield (b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: "
                           + str(len(last)).encode() + b"\r\n\r\n" + last + b"\r\n")
                await asyncio.sleep(0.2)

        return StreamingResponse(gen(), media_type="multipart/x-mixed-replace; boundary=frame",
                                 headers={"Cache-Control": "no-store"})

    async def open_public_camera(request):
        d = await body(request)
        i = d.get("index", 0)
        if not isinstance(i, int) or not 0 <= i < len(PUBLIC_CAMERA_PAGES):
            raise ValueError("geçersiz kamera sayfası")
        page = PUBLIC_CAMERA_PAGES[i]
        import webbrowser
        await asyncio.to_thread(webbrowser.open, page["url"])
        core.storage.audit("user", "open_public_camera_page", {"name": page["name"]}, "ok")
        return JSONResponse({"ok": True, "url": page["url"]})

    async def open_road_notice(request):
        d = await body(request)
        i = d.get("index", 0)
        if not isinstance(i, int) or not 0 <= i < len(ROAD_NOTICE_PAGES):
            raise ValueError("geçersiz yol duyurusu sayfası")
        page = ROAD_NOTICE_PAGES[i]
        import webbrowser
        await asyncio.to_thread(webbrowser.open, page["url"])
        core.storage.audit("user", "open_road_notice", {"name": page["name"]}, "ok")
        return JSONResponse({"ok": True, "url": page["url"]})

    async def library_info(request):
        return JSONResponse({"stats": core.library.stats(), "sources": core.library.sources()})

    async def library_add_folder(request):
        d = await body(request)
        try:
            src = core.library.add_folder(str(d.get("path", "")), str(d.get("label", "")))
        except ValueError as e:
            return JSONResponse({"error": str(e)}, status_code=400)
        task = core.start_library_reindex(src["id"])
        core.storage.audit("user", "library_add_folder", {"path": src["location"]}, "ok")
        return JSONResponse({"source": src, "task": task.id})

    async def library_add_kiwix(request):
        d = await body(request)
        try:
            src = core.library.add_kiwix(str(d.get("url", "")), str(d.get("label", "")))
        except ValueError as e:
            return JSONResponse({"error": str(e)}, status_code=400)
        return JSONResponse({"source": src})

    async def library_reindex(request):
        sid = int(request.path_params["sid"])
        try:
            task = core.start_library_reindex(sid)
        except DocumentError as e:
            return JSONResponse({"error": str(e)}, status_code=404)
        return JSONResponse({"task": task.id})

    async def library_remove(request):
        return JSONResponse({"ok": core.library.remove(int(request.path_params["sid"]))})

    async def library_search(request):
        q = (request.query_params.get("q") or "").strip()
        if not q:
            return JSONResponse({"results": [], "kiwix": []})
        return JSONResponse(core.library.search(q, limit=20))

    async def library_kiwix_open(request):
        d = await body(request)
        sid = int(d.get("sid", 0))
        src = core.library.get(sid)
        if not src or src["kind"] != "kiwix" or not kiwix_allowed(src["location"]):
            return JSONResponse({"error": "kiwix kaynağı değil"}, status_code=404)
        term = urllib.parse.quote(str(d.get("term", "")))
        url = f"{src['location']}/search?pattern={term}" if term else src["location"]
        import webbrowser
        await asyncio.to_thread(webbrowser.open, url)
        return JSONResponse({"ok": True, "url": url})

    async def esp32_led(request):
        d = await body(request)
        core.esp32.set_led(str(d.get("mode", "ok")))
        return JSONResponse({"ok": True, "status": core.esp32.status()})

    async def serial_ports(request):
        from .serial_link import list_ports
        return JSONResponse(list_ports())

    async def cellular_refresh(request):
        return JSONResponse(await core.cellular.connect())

    async def cellular_test(request):
        d = await body(request)
        c = core.entities.get("contacts", int(d.get("contact_id", 0)))
        if not c:
            return JSONResponse({"error": "kişi bulunamadı"}, status_code=404)
        tool = "arama_yap" if d.get("kind") == "call" else "sms_gonder"
        args = {"kisi": c["name"]} if tool == "arama_yap" else {
            "kisi": c["name"], "metin": "JARVIS deneme mesajı."}
        return JSONResponse(await core.assistant.run_tool(ToolCall(tool, args, ""), "user"))

    # ================================================================ v0.2 telefon
    def mobile_host_ok(request) -> bool:
        allowed = set(ALLOWED_HOSTS)
        if core.cfg.get("phone.public_host"):
            allowed.add(core.cfg.get("phone.public_host").lower())
        return host_of(request) in allowed

    def mobile(handler, owner_only=False, auth=True):
        async def wrapped(request: Request):
            if not core.cfg.get("phone.enabled"):
                return JSONResponse({"error": "Telefon bağlantısı kapalı"}, status_code=403)
            if not mobile_host_ok(request):
                return JSONResponse({"error": "yetkisiz host"}, status_code=401)
            dev = None
            if auth:
                dev = core.phone.authenticate(request.headers.get("x-device-token"))
                if not dev:
                    return JSONResponse({"error": "cihaz eşleşmemiş"}, status_code=401)
                if owner_only and dev["role"] != "owner":
                    return JSONResponse({"error": "bu işlem yalnızca sahibin telefonunda"},
                                        status_code=403)
            try:
                return await handler(request, dev)
            except (ValueError, json.JSONDecodeError) as e:
                return JSONResponse({"error": str(e)}, status_code=400)
        return wrapped

    async def m_page(request):
        if not mobile_host_ok(request):
            return Response("yetkisiz host", status_code=400)
        return HTMLResponse((WEB / "m.html").read_text("utf-8"), headers={
            "Cache-Control": "no-store",
            "Content-Security-Policy": "default-src 'self'; img-src 'self' data:; "
            "style-src 'self' 'unsafe-inline'; script-src 'self'; connect-src 'self'; "
            "base-uri 'none'; form-action 'self'; frame-ancestors 'none'"})

    async def m_pair(request, _dev):
        d = await body(request)
        try:
            return JSONResponse(core.phone.pair(str(d.get("code", "")), str(d.get("name", "")),
                                                str(d.get("person", ""))))
        except PairingError as e:
            return JSONResponse({"error": str(e)}, status_code=403)

    async def m_me(request, dev):
        sos = core.phone.sos_active
        if sos and dev["role"] != "owner" and sos.get("device_id") != dev["id"]:
            sos = None
        return JSONResponse({"person": dev["person"], "role": dev["role"], "name": dev["name"],
                             "sharing_until": core.phone.shares.get(dev["id"]),
                             "sharing_always": dev["id"] in core.phone.always,
                             "checkin": (core.phone.checkins.get(dev["id"]) or {}).get(
                                 "deadline"),
                             "sos": sos,
                             "location_enabled": core.privacy()["location"]})

    async def m_feed(request, dev):
        evts = [e for e in core.bus.history()[-40:]][::-1]
        return JSONResponse({"events": evts, "status": {
            k: v for k, v in core.status()["modules"].items()}})

    async def m_sos(request, dev):
        d = await body(request)
        return JSONResponse(await core.phone.trigger_sos("telefon", dev,
                                                         str(d.get("note", ""))[:200]))

    async def m_sos_resolve(request, dev):
        active = core.phone.sos_active
        if active and dev["role"] != "owner" and active.get("device_id") != dev["id"]:
            return JSONResponse({"error": "Başka cihazın uyarısı."}, 403)
        return JSONResponse({"ok": core.phone.resolve_sos(f"telefon:{dev['person']}")})

    async def m_checkin(request, dev):
        d = await body(request)
        if d.get("ok"):
            return JSONResponse({"ok": core.phone.checkin_ok(dev)})
        return JSONResponse({"deadline": core.phone.set_checkin(dev, int(d.get("minutes",
                                                                                60)))})

    async def m_share(request, dev):
        d = await body(request)
        if not d.get("stop") and not core.privacy()["location"]:
            raise ValueError("Konum bilgisayarda kapalı.")
        if d.get("stop"):
            core.phone.stop_share(dev)
            return JSONResponse({"ok": True})
        if d.get("always"):
            core.phone.start_always(dev)
            return JSONResponse({"always": True})
        return JSONResponse({"until": core.phone.start_share(dev, int(d.get("minutes", 60)))})

    async def m_location(request, dev):
        d = await body(request)
        acc = d.get("accuracy")
        return JSONResponse(await core.phone.report_location(
            dev, float(d["lat"]), float(d["lon"]), float(acc) if acc is not None else None))

    async def m_chat(request, dev):
        d = await body(request)
        text = str(d.get("text", "")).strip()[:2000]
        if not text:
            raise ValueError("boş mesaj")
        # Uzak istemciye başka bir sohbetin son mesajını döndürme.
        from .commands import intent, reply
        cmd = intent(text)
        if cmd:
            return JSONResponse({"reply": await reply(core, text, cmd, "remote")})
        core.assistant.submit(text, origin="remote")
        turn = core.assistant._turn
        try:
            await asyncio.wait_for(asyncio.shield(turn), timeout=120)
        except (asyncio.TimeoutError, asyncio.CancelledError):
            return JSONResponse({"reply": "İstek kesildi."})
        if turn is not core.assistant._turn:
            return JSONResponse({"reply": "Yeni istek alındı."})
        msgs = core.storage.recent_messages(core.assistant.conv_id, 2)
        reply = msgs[-1]["content"] if msgs and msgs[-1]["role"] == "assistant" else \
            "(cevap alınamadı — bilgisayardaki model durumuna bakın)"
        return JSONResponse({"reply": reply})

    async def m_ack(request, dev):
        acked = core.ack_camera_alerts()
        core.bus.publish("phone_ack", {"text": f"{dev['person']} bildirimleri gördü"},
                         source="phone", feed=True)
        return JSONResponse({"ok": True, "camera_alerts_stopped": acked})

    @asynccontextmanager
    async def lifespan(_app):
        await core.start()
        asyncio.create_task(core.llm.check())
        yield
        await core.stop()

    G = guard
    routes = [
        Route("/", index),
        Route("/api/events", G(events)),
        Route("/api/status", G(status)),
        Route("/api/agenda", G(agenda), methods=["GET", "POST"]),
        Route("/api/system", G(system_info)),
        Route("/api/chat", G(chat), methods=["POST"]),
        Route("/api/stop", G(stop), methods=["POST"]),
        Route("/api/interrupt", G(interrupt), methods=["POST"]),
        Route("/api/ptt/start", G(ptt_start), methods=["POST"]),
        Route("/api/ptt/stop", G(ptt_stop), methods=["POST"]),
        Route("/api/privacy", G(privacy), methods=["POST"]),
        Route("/api/settings", G(settings_get), methods=["GET"]),
        Route("/api/settings", G(settings_post), methods=["POST"]),
        Route("/api/documents", G(documents), methods=["GET"]),
        Route("/api/documents", G(upload), methods=["POST"]),
        Route("/api/documents/{doc_id}/summarize", G(summarize), methods=["POST"]),
        Route("/api/tasks", G(tasks)),
        Route("/api/tasks/{task_id}/cancel", G(task_cancel), methods=["POST"]),
        Route("/api/confirm", G(confirm), methods=["POST"]),
        Route("/api/data/wipe", G(wipe), methods=["POST"]),
        Route("/api/audit", G(audit)),
        Route("/api/history", G(history)),
        Route("/api/simulation", G(simulation), methods=["POST"]),
        Route("/api/llm/check", G(recheck), methods=["POST"]),
        Route("/api/tts/{name}", G(tts_file)),
        Route("/api/memory", G(memory_list)),
        Route("/api/memory", G(memory_add), methods=["POST"]),
        Route("/api/memory/{mid:int}", G(memory_edit), methods=["POST"]),
        Route("/api/entity-schema", G(entity_schema)),
        Route("/api/entities/{kind}", G(entity_list)),
        Route("/api/entities/{kind}", G(entity_create), methods=["POST"]),
        Route("/api/entities/{kind}/{eid:int}", G(entity_edit), methods=["POST"]),
        Route("/api/notify/info", G(notify_info)),
        Route("/api/notify/test", G(notify_test), methods=["POST"]),
        Route("/api/deliveries", G(deliveries)),
        Route("/api/phone/pair-code", G(phone_pair_code), methods=["POST"]),
        Route("/api/phone/info", G(phone_info)),
        Route("/api/phone/devices/{dev}/revoke", G(phone_revoke), methods=["POST"]),
        Route("/api/sos", G(sos_desktop), methods=["POST"]),
        Route("/api/sos/resolve", G(sos_resolve), methods=["POST"]),
        Route("/api/map", G(map_data)),
        Route("/api/cameras/events", G(cam_events)),
        Route("/api/cameras/events/{eid:int}/false-alarm", G(cam_false), methods=["POST"]),
        Route("/api/cameras/file/{name}", G(cam_file)),
        Route("/api/cameras/{cid:int}/mjpeg", G(cam_mjpeg)),
        Route("/api/library", G(library_info)),
        Route("/api/library/folder", G(library_add_folder), methods=["POST"]),
        Route("/api/library/kiwix", G(library_add_kiwix), methods=["POST"]),
        Route("/api/library/search", G(library_search)),
        Route("/api/library/kiwix-open", G(library_kiwix_open), methods=["POST"]),
        Route("/api/library/{sid:int}/reindex", G(library_reindex), methods=["POST"]),
        Route("/api/library/{sid:int}/remove", G(library_remove), methods=["POST"]),
        Route("/api/esp32/led", G(esp32_led), methods=["POST"]),
        Route("/api/public-cameras/open", G(open_public_camera), methods=["POST"]),
        Route("/api/road-notices/open", G(open_road_notice), methods=["POST"]),
        Route("/api/serial-ports", G(serial_ports)),
        Route("/api/cellular/refresh", G(cellular_refresh), methods=["POST"]),
        Route("/api/cellular/test", G(cellular_test), methods=["POST"]),
        # telefon (Tailscale üzerinden de erişilebilir; cihaz anahtarı ister)
        Route("/m", m_page),
        Route("/api/m/pair", mobile(m_pair, auth=False), methods=["POST"]),
        Route("/api/m/me", mobile(m_me)),
        Route("/api/m/feed", mobile(m_feed, owner_only=True)),
        Route("/api/m/agenda", mobile(m_agenda, owner_only=True)),
        Route("/api/m/sos", mobile(m_sos), methods=["POST"]),
        Route("/api/m/sos/resolve", mobile(m_sos_resolve), methods=["POST"]),
        Route("/api/m/checkin", mobile(m_checkin), methods=["POST"]),
        Route("/api/m/share", mobile(m_share), methods=["POST"]),
        Route("/api/m/location", mobile(m_location), methods=["POST"]),
        Route("/api/m/chat", mobile(m_chat, owner_only=True), methods=["POST"]),
        Route("/api/m/ack", mobile(m_ack, owner_only=True), methods=["POST"]),
        Mount("/static", StaticFiles(directory=str(WEB)), name="static"),
    ]
    app = Starlette(routes=routes, lifespan=lifespan)
    app.state.mobile = mobile_only(core, routes)
    app.state.token = token
    return app


def mobile_only(core, routes):
    """Ayrı ASGI yönlendirici. Yönetim ve masaüstü statikleri burada kayıtlı değil."""
    async def asset(request):
        name = request.path_params["name"]
        if name not in ("m.css", "m.js"):
            return Response(status_code=404)
        return FileResponse(WEB / name)
    public = Starlette(routes=[r for r in routes if r.path == "/m" or r.path.startswith("/api/m/")]
                       + [Route("/static/{name}", asset)])
    public.router.redirect_slashes = False

    from starlette.middleware.base import BaseHTTPMiddleware
    async def boundary(request, call_next):
        host = (core.cfg.get("phone.public_host") or "").lower()
        origin = request.headers.get("origin")
        if (not core.cfg.get("phone.enabled") or not host or
                request.headers.getlist("host") != [host] or
                (origin and origin != "https://" + host) or
                (request.method == "POST" and (origin != "https://" + host or
                 request.headers.get("content-type", "").split(";")[0] != "application/json"))):
            return JSONResponse({"error": "Web erişimi kapalı veya alan adı geçersiz."}, 403)
        response = await call_next(request)
        response.headers.update({"Cache-Control": "no-store", "Referrer-Policy": "no-referrer",
                                 "X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY",
                                 "Permissions-Policy": "camera=(), microphone=(), geolocation=(self)"})
        return response

    public.add_middleware(BaseHTTPMiddleware, dispatch=boundary)
    return public


def _has(name: str) -> bool:
    from .secrets import has_secret
    return has_secret(name)
