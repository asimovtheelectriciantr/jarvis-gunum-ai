"""ESP32-C3 yardımcı denetleyici köprüsü (USB seri, JSON satır protokolü).

Cihaz -> PC:  {"t":"hello","fw":"1.0.0","chip":"esp32c3"}
              {"t":"hb","up":12345,"temp":38.5}
              {"t":"btn","kind":"short"} | {"t":"btn","kind":"sos"}  (SOS = 2 sn basılı tut)
PC -> Cihaz:  {"cmd":"led","mode":"off|ok|busy|alert|sos|nopc"}
              {"cmd":"ping"}

Firmware: firmware/esp32c3_jarvis/esp32c3_jarvis.ino
"""
from __future__ import annotations

import asyncio
import json
import queue
import threading
import time

from .serial_link import (PySerialTransport, SerialUnavailable, Transport,
                          find_esp32_port)

LED_MODES = ("off", "ok", "busy", "alert", "sos", "nopc")


class SimulatedEsp32(Transport):
    """SİMÜLASYON: kalp atışı gönderen sahte kart. Asla kendiliğinden SOS üretmez."""
    simulated = True

    def __init__(self):
        self._out: queue.Queue = queue.Queue()
        self._t0 = time.time()
        self._last_hb = 0.0
        self.led = "off"
        self._out.put(b'{"t":"hello","fw":"SIM","chip":"esp32c3-sim"}\n')

    def write(self, data: bytes) -> None:
        try:
            msg = json.loads(data.decode())
        except ValueError:
            return
        if msg.get("cmd") == "led":
            self.led = msg.get("mode", "off")

    def readline(self) -> bytes:
        now = time.time()
        if now - self._last_hb > 2:
            self._last_hb = now
            up = int((now - self._t0) * 1000)
            self._out.put(f'{{"t":"hb","up":{up},"temp":36.{up % 10}}}\n'.encode())
        try:
            return self._out.get(timeout=0.3)
        except queue.Empty:
            return b""

    def press(self, kind: str) -> None:  # testler için
        self._out.put(json.dumps({"t": "btn", "kind": kind}).encode() + b"\n")

    def close(self) -> None:
        pass


class Esp32Bridge:
    def __init__(self, app, transport_factory=None):
        self.app = app
        self._factory = transport_factory
        self._tr: Transport | None = None
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.info: dict = {}
        self.last_seen = 0.0
        self.last_temp: float | None = None
        self.error = ""
        self.led_mode = "off"
        self._loop: asyncio.AbstractEventLoop | None = None

    @property
    def cfg(self):
        return self.app.cfg

    def _open(self) -> Transport:
        if self._factory:
            return self._factory()
        if self.cfg.get("esp32.simulate"):
            return SimulatedEsp32()
        port = self.cfg.get("esp32.port") or find_esp32_port()
        if not port:
            raise SerialUnavailable("ESP32-C3 bulunamadı (USB kablosu/sürücü?)")
        return PySerialTransport(port, 115200, timeout=0.5)

    def start(self) -> None:
        if not self.cfg.get("esp32.enabled") or self._thread:
            return
        self._loop = asyncio.get_running_loop()
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, daemon=True, name="esp32")
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=3)
        self._thread = None
        if self._tr:
            self._tr.close()
            self._tr = None

    def restart(self) -> None:
        self.stop()
        self.info, self.error, self.last_seen = {}, "", 0.0
        self.start()

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                self._tr = self._open()
                self.error = ""
                self._send({"cmd": "led", "mode": self.led_mode or "ok"})
                last_ping = 0.0
                while not self._stop.is_set():
                    line = self._tr.readline()
                    if line:
                        self._handle(line)
                    if time.time() - last_ping > 3:
                        self._send({"cmd": "ping"})
                        last_ping = time.time()
            except SerialUnavailable as e:
                self.error = str(e)
            except Exception as e:  # kablo çekildi vb.
                self.error = f"bağlantı koptu: {e}"
            if self._tr:
                self._tr.close()
                self._tr = None
            self._stop.wait(3)

    def _send(self, msg: dict) -> None:
        tr = self._tr
        if tr is None:
            return
        try:
            tr.write(json.dumps(msg, separators=(",", ":")).encode() + b"\n")
        except Exception as e:
            self.error = f"yazılamadı: {e}"

    def _publish(self, *a, **kw):
        self.app.bus.publish(*a, **kw)

    def _handle(self, raw: bytes) -> None:
        try:
            msg = json.loads(raw.decode("utf-8", "replace").strip())
        except ValueError:
            return  # açılış günlükleri vb. JSON olmayan satırlar
        if not isinstance(msg, dict):
            return
        self.last_seen = time.time()
        kind = "simulation" if self._tr and self._tr.simulated else "real"
        t = msg.get("t")
        if t == "hello":
            self.info = {"fw": str(msg.get("fw", "?"))[:20], "chip": str(msg.get("chip"))[:20]}
            self._publish("esp32", {"text": f"ESP32 bağlandı (fw {self.info['fw']})"},
                          source="esp32", kind=kind, feed=True)
        elif t == "hb":
            temp = msg.get("temp")
            self.last_temp = float(temp) if isinstance(temp, (int, float)) else None
        elif t == "btn":
            if msg.get("kind") == "sos":
                self._publish("esp32", {"text": "ESP32 SOS düğmesine 2 sn basıldı"},
                              source="esp32", kind=kind, feed=True)
                if kind == "real" and self._loop:
                    asyncio.run_coroutine_threadsafe(
                        self.app.phone.trigger_sos("esp32-düğme"), self._loop)
                elif kind == "simulation":
                    self._publish("esp32", {"text": "SİMÜLASYON: SOS gerçek olarak "
                                            "tetiklenmedi"}, source="esp32",
                                  kind="simulation", feed=True)
            else:
                self._publish("esp32", {"text": "ESP32 düğmesine kısa basıldı"},
                              source="esp32", kind=kind, feed=True)
                if self._loop:
                    self._loop.call_soon_threadsafe(
                        lambda: self.app.assistant.interrupt("ESP32 düğmesi"))

    def set_led(self, mode: str) -> None:
        if mode not in LED_MODES:
            raise ValueError(mode)
        self.led_mode = mode
        self._send({"cmd": "led", "mode": mode})

    def connected(self) -> bool:
        return bool(self._tr) and time.time() - self.last_seen < self.cfg.get(
            "esp32.heartbeat_timeout", 10)

    def status(self) -> dict:
        if not self.cfg.get("esp32.enabled"):
            return {"state": "disabled", "detail": "kapalı (Kurulum > ESP32)"}
        sim = bool(self._tr and self._tr.simulated) or self.cfg.get("esp32.simulate")
        if self.connected():
            t = f", {self.last_temp:.1f} °C (çip içi)" if self.last_temp is not None else ""
            return {"state": "simulation" if sim else "ok",
                    "detail": f"bağlı, fw {self.info.get('fw', '?')}{t}"}
        return {"state": "error", "detail": self.error or "kalp atışı yok"}
