"""Uygulama bağlamı: tüm modülleri bir araya getirir."""
from __future__ import annotations

import asyncio
import logging
import random
import time
import uuid
from pathlib import Path

from . import __version__
from .assistant import Assistant
from .agenda import Agenda
from .bulletin import Bulletin
from .config import Config
from .documents import DocumentError, extract_text, summarize
from .events import EventBus
from .llm.manager import LLMManager
from .permissions import ConfirmationBroker, PermissionPolicy
from .storage import Storage
from .tasks import TaskManager
from .tools.builtin import register_builtin, register_v02
from .tools.registry import ToolRegistry
from .voice.audio import MicUnavailable, PushToTalkRecorder
from .voice.stt import STTUnavailable, WhisperSTT
from .voice.tts import TTSEngine
from .memory import MemoryStore
from .entities import EntityStore
from .notify import Notifier
from .phone import PhoneService
from .esp32 import Esp32Bridge
from .cellular import CellularService
from .cameras import CameraManager
from .library import Library

log = logging.getLogger("jarvis.app")


class App:
    def __init__(self, cfg: Config, llm_providers=None, esp32_factory=None,
                 modem_factory=None, capture_factory=None):
        self.cfg = cfg
        self.bus = EventBus()
        data = cfg.data_dir
        data.mkdir(parents=True, exist_ok=True)
        self.docs_dir = data / "belgeler"
        self.docs_dir.mkdir(exist_ok=True)
        self.storage = Storage(data / "jarvis.db")
        disabled = {c for c, k in (("mic", "mic_enabled"), ("camera", "camera_enabled"),
                                   ("location", "location_enabled"))
                    if not cfg.get(f"privacy.{k}")}
        self.policy = PermissionPolicy(cfg.get("permissions.auto_approve_max_risk", 1),
                                       disabled)
        self.broker = ConfirmationBroker(cfg.get("permissions.confirmation_ttl_seconds", 120))
        self.tools = ToolRegistry()
        register_builtin(self.tools)
        register_v02(self.tools)
        self.tasks = TaskManager(self.bus)
        self.llm = LLMManager(cfg, self.bus, llm_providers)
        self.tts = TTSEngine(cfg, data / "ses_onbellek")
        self.stt = WhisperSTT(cfg.get("voice.whisper_model", "small"),
                              cfg.get("voice.whisper_device", "cpu"))
        self.recorder = PushToTalkRecorder(
            on_level=lambda lv: self.bus.publish("mic_level", {"level": lv}, source="voice"),
            max_seconds=cfg.get("voice.max_record_seconds", 60))
        self.recorder.enabled = bool(cfg.get("privacy.mic_enabled"))
        self.memory = MemoryStore(self.storage)
        self.entities = EntityStore(self.storage)
        self.notifier = Notifier(self)
        # Dar otomasyon yetkisi: kullanıcının KENDİ telefonuna bildirim onaysız gönderilebilir.
        from .permissions import AutomationGrant
        self.policy.grants.append(AutomationGrant("bildirim_gonder"))
        self.phone = PhoneService(self)
        self.esp32 = Esp32Bridge(self, esp32_factory)
        self.cellular = CellularService(self, modem_factory)
        self.cameras = CameraManager(self, capture_factory)
        self.library = Library(self)
        self.agenda = Agenda(self)
        self.bulletin = Bulletin(self)
        self.assistant = Assistant(self)
        self._bg: list[asyncio.Task] = []
        self.started = time.time()
        self._cam_alert_active: dict[str, bool] = {}

    # --- yaşam döngüsü
    async def start(self) -> None:
        self.bus.bind_loop(asyncio.get_running_loop())
        self._bg.append(asyncio.create_task(self.llm.monitor(30)))
        self._bg.append(asyncio.create_task(self._simulation_loop()))
        self._bg.append(asyncio.create_task(self.phone.loop()))
        for worker in (self.agenda.loop, self.agenda.worker, self.bulletin.loop):
            self._bg.append(asyncio.create_task(worker()))
        self._bg.append(asyncio.create_task(self.cameras.loop()))
        self._bg.append(asyncio.create_task(self._cellular_loop()))
        self.esp32.start()
        self.cameras.start()
        self.storage.audit("system", "start", {"version": __version__}, "ok")
        for w in self.cfg.warnings:
            self.bus.publish("config_warning", {"message": w}, source="config", feed=True)

    async def stop(self) -> None:
        for t in self._bg:
            t.cancel()
        await asyncio.gather(*self._bg, return_exceptions=True)
        self.esp32.stop()
        self.cameras.stop_all()
        self.cellular.close()
        self.recorder.abort()
        self.tasks.cancel_all()
        self.storage.close()

    # --- durum
    def privacy(self) -> dict:
        return {"mic": "mic" not in self.policy.disabled,
                "camera": "camera" not in self.policy.disabled,
                "location": "location" not in self.policy.disabled}

    def set_privacy(self, cap: str, enabled: bool) -> None:
        self.policy.set_capability(cap, enabled)
        if cap == "mic":
            self.recorder.enabled = enabled
            if not enabled:
                self.recorder.abort()
        if cap == "camera":
            self.cameras.reload()
        self.storage.audit("user", f"privacy:{cap}", {"enabled": enabled}, "ok")
        self.bus.publish("privacy", self.privacy(), source="privacy", feed=True)

    def status(self) -> dict:
        mic_ok, mic_detail = (PushToTalkRecorder.available() if self.recorder.enabled
                              else (False, "Mikrofon kapalı"))
        stt_ok, stt_detail = WhisperSTT.available()
        tts_ok, tts_detail = self.tts.status()
        return {
            "version": __version__, "uptime": time.time() - self.started,
            "assistant_state": self.assistant.state,
            "llm": self.llm.public(),
            "voice": {"mic": {"ok": mic_ok, "detail": mic_detail},
                      "stt": {"ok": stt_ok and self.cfg.get("voice.stt") != "none",
                              "detail": stt_detail},
                      "tts": {"ok": tts_ok, "mode": self.tts.mode, "detail": tts_detail},
                      "recording": self.recorder.recording},
            "privacy": self.privacy(),
            "simulation": bool(self.cfg.get("simulation.enabled")),
            "pending_confirmations": [
                {"id": p.id, "tool": p.tool, "summary": p.summary, "risk": p.risk.name,
                 "expires": p.expires} for p in self.broker.list()],
            "modules": {
                "memory": {"state": "ok", "detail": f"{len(self.memory.list())} kayıt"},
                "notify": self.notifier.status(),
                "phone": self.phone.status(),
                "camera": self.cameras.status(),
                "cellular": self.cellular.status(),
                "esp32": self.esp32.status(),
                "gods_eye": self.gods_eye_status(),
            },
            "sos": self.phone.sos_active,
            "warnings": self.cfg.warnings,
        }

    def gods_eye_status(self) -> dict:
        locs = self.phone.latest_locations() if self.privacy()["location"] else []
        if not self.privacy()["location"]:
            return {"state": "disabled", "detail": "konum gizlilik anahtarı kapalı"}
        return {"state": "ok", "detail": f"{len(locs)} izinli konum, "
                f"{len(self.entities.list('geofences'))} güvenli bölge, "
                "KGM il filtresi için Günüm paneline bakın"}

    def capability_summary(self) -> str:
        s = self.status()
        m = s["modules"]
        def st(k):
            return f"{m[k]['state']} ({m[k].get('detail', '')})"
        lines = [
            "- Yazılı/sesli sohbet, belge okuma ve özetleme (PDF, Word, Excel, CSV, metin).",
            "- Bilgisayar durumu, saat, kalıcı hafıza (kaydet/ara/unut).",
            f"- Telefona bildirim: {st('notify')}. Telefon bağlantısı: {st('phone')}.",
            f"- Hücresel modül (SMS/dikkat araması, yalnızca izinli kişilere): {st('cellular')}.",
            f"- Kameralar (hareket/insan, kimlik tespiti YOK): {st('camera')}.",
            f"- ESP32-C3: {st('esp32')}. Harita: {st('gods_eye')}.",
            "- Günüm paneli ve yerel komutlar: hatırlatıcılar, kaynaklı bülten, arama. "
            "Bu işlemleri yalnızca panel veya doğrudan kullanıcı komutu yapar.",
            "- YOK: dosya düzenleme, serbest web araması, tarayıcı kontrolü, takvim, "
            "yüz tanıma, polis/trafik denetim noktası verisi, otomatik acil arama.",
        ]
        if s["simulation"]:
            lines.append("- SİMÜLASYON modu açık: panelde görünen örnek olaylar gerçek değildir.")
        return "\n".join(lines)

    # --- ses
    async def ptt_start(self) -> dict:
        if self.assistant.interrupt(reason="kullanıcı konuşmaya başladı"):
            self.bus.publish("barge_in", {}, source="voice")
        if self.cfg.get("voice.stt") == "none":
            return {"ok": False, "error": "Konuşma tanıma kapalı (voice.stt)."}
        try:
            self.recorder.start()
        except MicUnavailable as e:
            self.bus.publish("voice_error", {"error": str(e)}, source="voice", feed=True)
            return {"ok": False, "error": str(e)}
        self.assistant.set_state("listening")
        return {"ok": True}

    async def ptt_stop(self) -> dict:
        audio = self.recorder.stop()
        if audio is None or len(audio) < 16000 * 0.3:
            self.assistant.set_state("idle", "kayıt çok kısa")
            return {"ok": False, "error": "Kayıt çok kısa."}
        self.assistant.set_state("transcribing")
        try:
            text = await self.stt.transcribe(audio)
        except (STTUnavailable, Exception) as e:
            self.assistant.set_state("error", str(e))
            self.bus.publish("voice_error", {"error": f"Konuşma tanınamadı: {e}"},
                             source="voice", feed=True)
            return {"ok": False, "error": str(e)}
        if not text:
            self.assistant.set_state("idle", "konuşma algılanmadı")
            return {"ok": False, "error": "Konuşma algılanmadı."}
        self.bus.publish("transcript", {"text": text}, source="voice", kind="inferred")
        self.assistant.submit(text, origin="user")
        return {"ok": True, "text": text}

    # --- belgeler
    def ingest_document(self, filename: str, data: bytes) -> dict:
        safe = "".join(c for c in Path(filename).name if c.isalnum() or c in "._- ")[:120]
        safe = safe or "belge"
        dest = self.docs_dir / f"{uuid.uuid4().hex[:8]}_{safe}"
        dest.write_bytes(data)
        try:
            text, notes = extract_text(dest)
        except DocumentError:
            dest.unlink(missing_ok=True)
            raise
        except Exception as e:
            dest.unlink(missing_ok=True)
            raise DocumentError(f"belge okunamadı: {type(e).__name__}: {e}") from None
        doc_id = self.storage.add_document(safe, str(dest), len(text))
        self.storage.audit("user", "document_upload", {"name": safe, "chars": len(text)}, "ok")
        self.bus.publish("document_added", {"id": doc_id, "name": safe, "chars": len(text),
                                            "notes": notes}, source="documents", feed=True)
        return {"id": doc_id, "name": safe, "chars": len(text), "notes": notes}

    def start_library_reindex(self, sid: int):
        src = self.library.get(sid)
        if not src:
            raise DocumentError("kaynak bulunamadı")

        async def runner(ctx):
            cancel = asyncio.Event()
            return await asyncio.to_thread(self.library.reindex, sid, ctx.progress, cancel)

        def verify(result):
            return bool(result and result.get("indexed") is not None), (
                f"{result.get('indexed', 0)} belge dizine eklendi" if result else "hata")

        return self.tasks.start(f"Kütüphane: {src['label']}", runner, verify)

    def start_summary(self, doc_id: str, focus: str = ""):
        doc = self.storage.get_document(doc_id)
        if not doc:
            raise DocumentError("belge bulunamadı")

        used = {"simulation": False}

        async def runner(ctx):
            text, _ = await asyncio.to_thread(extract_text, Path(doc["path"]))
            cancel = asyncio.Event()

            async def complete(system, messages, c):
                parts = []
                async for chunk, prov in self.llm.stream(system, messages, c):
                    used["simulation"] |= prov.kind == "simulation"
                    parts.append(chunk)
                return "".join(parts)

            return await summarize(complete, text, doc["name"], cancel, ctx.progress, focus)

        def verify(result) -> tuple[bool, str]:
            if used["simulation"]:
                return False, "SİMÜLASYON modeli: gerçek özet değil"
            ok = isinstance(result, str) and len(result.strip()) >= 40
            return ok, "özet üretildi" if ok else "model boş veya çok kısa özet döndürdü"

        task = self.tasks.start(f"Özet: {doc['name']}", runner, verify)

        async def deliver():
            t = await self.tasks.wait(task.id)
            sim = used["simulation"] and isinstance(t.result, str)
            if t.state == "succeeded" or sim:
                kind = "simulation" if sim else "inferred"
                msg = f"**{doc['name']}** özeti:\n\n{t.result}"
                self.storage.add_message(self.assistant.conv_id, "assistant", msg, kind)
                self.bus.publish("assistant_message", {"text": msg, "kind": kind,
                                                       "provider": "özet görevi"},
                                 source="documents")
                if self.cfg.get("voice.speak_replies") and self.tts.mode == "browser":
                    self.bus.publish("tts", {"text": f"{doc['name']} özeti hazır."},
                                     source="voice")
        asyncio.create_task(deliver())
        return task

    # --- simülasyon
    async def _simulation_loop(self) -> None:
        demo_devices = [("Telefon (örnek)", 41.0151, 28.9795), ("Ev (örnek)", 41.03, 29.02)]
        events = [("camera_event", "Ön kapı kamerası (örnek): hareket algılandı", "camera"),
                  ("camera_event", "Bahçe kamerası (örnek): insan algılandı — kimliği "
                   "doğrulanamadı", "camera"),
                  ("device_event", "ESP32 (örnek): sıcaklık 22.4 °C", "esp32"),
                  ("cellular_event", "Hücresel modül (örnek): sinyal -71 dBm, kayıtlı", "cellular"),
                  ("traffic_event", "Yol duyurusu (örnek): şerit kapatma", "gods_eye")]
        while True:
            await asyncio.sleep(max(2, self.cfg.get("simulation.interval_seconds", 8)))
            if not self.cfg.get("simulation.enabled"):
                continue
            typ, text, mod = random.choice(events)
            self.bus.publish(typ, {"text": text, "module": mod}, source="simulation",
                             kind="simulation", feed=True)
            for name, lat, lon in demo_devices:
                self.bus.publish("location", {
                    "name": name, "lat": lat + random.uniform(-.004, .004),
                    "lon": lon + random.uniform(-.004, .004),
                    "accuracy_m": random.choice([8, 15, 40])}, source="simulation",
                    kind="simulation")

    async def notify_camera(self, cam: dict, kind: str, text: str) -> None:
        if kind not in ("person", "dwell"):
            return
        if cam.get("guard"):
            await self.camera_alert(cam, text)
        else:
            await self.notifier.send(f"Kamera: {cam['name']}", text, priority="high",
                                     tags=["camera"], dedupe_key=f"cam:{cam['id']}:{kind}")

    async def camera_alert(self, cam: dict, text: str) -> None:
        """Güvenlik modu: insan görülünce acil, telefonda onaylanana kadar tekrarlayan uyarı."""
        key = f"cam:{cam['id']}"
        if self._cam_alert_active.get(key):
            return                      # bu kamera için zaten uyarı sürüyor
        self._cam_alert_active[key] = True
        reps = max(1, self.cfg.get("camera.alert_max_repeats", 4))
        delay = max(0, int(self.cfg.get("camera.alert_repeat_seconds", 30)))
        try:
            for i in range(reps):
                if not self._cam_alert_active.get(key):
                    return
                await self.notifier.send(
                    f"GÜVENLİK — {cam['name']}",
                    text + (f"  (hatırlatma {i + 1}/{reps})" if i else ""),
                    priority="urgent", tags=["rotating_light"], family=True, force=True)
                for _ in range(delay):
                    if not self._cam_alert_active.get(key):
                        return
                    await asyncio.sleep(1)
        finally:
            self._cam_alert_active.pop(key, None)

    def ack_camera_alerts(self) -> int:
        n = sum(1 for v in self._cam_alert_active.values() if v)
        for k in list(self._cam_alert_active):
            self._cam_alert_active[k] = False
        if n:
            self.bus.publish("camera_alert_ack", {"text": "Kamera güvenlik uyarısı "
                             "onaylandı"}, source="camera", feed=True)
        return n

    async def _cellular_loop(self) -> None:
        await self.cellular.connect()
        while True:
            await asyncio.sleep(60)
            if self.cfg.get("cellular.enabled"):
                try:
                    await self.cellular.refresh()
                except Exception:
                    pass

    def on_state(self, state: str) -> None:
        if self.phone.sos_active:
            return
        led = {"idle": "ok", "listening": "busy", "transcribing": "busy", "thinking": "busy",
               "working": "busy", "error": "alert"}.get(state, "ok")
        try:
            self.esp32.set_led(led)
        except Exception:
            pass

    def set_simulation(self, on: bool) -> None:
        self.cfg.set("simulation.enabled", bool(on))
        self.storage.audit("user", "simulation", {"enabled": on}, "ok")
        self.bus.publish("simulation", {"enabled": bool(on)}, source="simulation",
                         kind="simulation", feed=True)

    def emergency_stop(self) -> dict:
        r = {"turn": self.assistant.interrupt(reason="DURDUR"),
             "tasks": self.tasks.cancel_all()}
        self.recorder.abort()
        self.assistant.set_state("idle", "durduruldu")
        self.storage.audit("user", "stop", r, "ok")
        self.bus.publish("stopped", r, source="system", feed=True)
        return r
