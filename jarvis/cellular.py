"""Hücresel modül sürücüsü (3GPP AT komutları) ve gönderim kuralları.

Desteklenen: modül bilgisi, SIM durumu, sinyal, şebeke kaydı, operatör, Türkçe karakterli
SMS (UCS2), dikkat çekme araması (çaldır ve kapat), gelen SMS'i olay olarak gösterme.

Sınırlar (bilerek):
- Gelen SMS ve arayan numara KOMUT OLARAK KABUL EDİLMEZ (numara taklit edilebilir).
- Yalnızca Kurulum > Kişiler'de "SMS izinli"/"Arama izinli" işaretli kişilere gönderilir.
- JARVIS'in sesini aramaya aktarmak modülün ses yoluna bağlıdır; bu sürüm aramayı yalnızca
  dikkat çekmek için yapar, özeti SMS ve bildirimle gönderir.
- 112 veya başka acil numara ASLA aranmaz.
"""
from __future__ import annotations

import asyncio
import datetime as dt
import re
import threading
import time
from collections import deque

from .notify import in_quiet_hours
from .serial_link import PySerialTransport, SerialUnavailable, Transport

EMERGENCY = {"112", "110", "155", "156", "911", "999", "+90112"}


class ModemError(RuntimeError):
    pass


def ucs2_hex(text: str) -> str:
    return text.encode("utf-16-be").hex().upper()


def needs_ucs2(text: str) -> bool:
    return any(ord(c) > 127 for c in text)


def csq_to_dbm(rssi: int) -> int | None:
    if rssi == 99 or rssi < 0 or rssi > 31:
        return None
    return -113 + 2 * rssi


class AtModem:
    def __init__(self, transport: Transport):
        self.tr = transport
        self.lock = threading.Lock()
        self.urcs: deque[str] = deque(maxlen=50)

    def command(self, cmd: str, timeout: float = 5.0, expect_prompt: bool = False) -> list[str]:
        with self.lock:
            self.tr.write((cmd + "\r").encode())
            return self._read_until(timeout, expect_prompt, cmd)

    def _read_until(self, timeout: float, expect_prompt: bool, cmd: str) -> list[str]:
        lines: list[str] = []
        end = time.time() + timeout
        while time.time() < end:
            raw = self.tr.readline()
            if not raw:
                continue
            line = raw.decode("utf-8", "replace").strip()
            if not line or line == cmd:      # boş veya yankı
                continue
            if expect_prompt and line.startswith(">"):
                return lines
            if line == "OK":
                return lines
            if line == "ERROR" or line.startswith(("+CME ERROR", "+CMS ERROR")):
                raise ModemError(f"{cmd} -> {line}")
            if line in ("RING", "NO CARRIER", "BUSY", "NO ANSWER") or line.startswith(
                    ("+CMTI", "+CLIP", "+CRING")):
                self.urcs.append(line)
                if line in ("NO CARRIER", "BUSY", "NO ANSWER"):
                    lines.append(line)
                continue
            lines.append(line)
        raise ModemError(f"{cmd}: zaman aşımı")

    def send_raw_and_wait(self, payload: bytes, timeout: float = 30) -> list[str]:
        with self.lock:
            self.tr.write(payload)
            return self._read_until(timeout, False, "")

    # --- sorgular
    def probe(self) -> dict:
        self.command("AT")
        for c in ("ATE0", "AT+CMEE=2"):
            try:
                self.command(c)
            except ModemError:
                pass
        info = {}
        for key, c in (("manufacturer", "AT+CGMI"), ("model", "AT+CGMM"),
                       ("revision", "AT+CGMR")):
            try:
                info[key] = " ".join(self.command(c))[:60]
            except ModemError:
                info[key] = "?"
        return info

    def sim_status(self) -> str:
        try:
            r = " ".join(self.command("AT+CPIN?"))
        except ModemError as e:
            return f"SIM yok/okunamadı ({e})"
        return "hazır" if "READY" in r else r.replace("+CPIN:", "").strip()

    def signal_dbm(self) -> int | None:
        r = " ".join(self.command("AT+CSQ"))
        m = re.search(r"\+CSQ:\s*(\d+)", r)
        return csq_to_dbm(int(m.group(1))) if m else None

    def registration(self) -> str:
        states = {"0": "kayıtlı değil", "1": "kayıtlı (ev)", "2": "aranıyor",
                  "3": "reddedildi", "5": "kayıtlı (dolaşım)"}
        for c in ("AT+CEREG?", "AT+CREG?"):
            try:
                r = " ".join(self.command(c))
            except ModemError:
                continue
            m = re.search(r"\+C[E]?REG:\s*\d+,(\d+)", r)
            if m:
                return states.get(m.group(1), f"durum {m.group(1)}")
        return "bilinmiyor"

    def operator(self) -> str:
        try:
            r = " ".join(self.command("AT+COPS?"))
        except ModemError:
            return "?"
        m = re.search(r'"([^"]+)"', r)
        return m.group(1) if m else "?"

    # --- işlemler
    def send_sms(self, number: str, text: str) -> None:
        self.command("AT+CMGF=1")
        if needs_ucs2(text):
            self.command('AT+CSCS="UCS2"')
            self.command("AT+CSMP=17,167,0,8")
            num, body = ucs2_hex(number), ucs2_hex(text[:70])
        else:
            self.command('AT+CSCS="GSM"')
            self.command("AT+CSMP=17,167,0,0")
            num, body = number, text[:160]
        self.command(f'AT+CMGS="{num}"', timeout=10, expect_prompt=True)
        self.send_raw_and_wait(body.encode() + b"\x1a", timeout=60)

    def ring(self, number: str, seconds: float) -> str:
        self.command(f"ATD{number};", timeout=15)
        end = time.time() + seconds
        result = "çaldırıldı"
        while time.time() < end:
            if any(u in ("NO CARRIER", "BUSY", "NO ANSWER") for u in self.urcs):
                result = "meşgul/cevapsız"
                break
            time.sleep(0.5)
            try:
                for line in self.command("AT+CLCC", timeout=3):
                    m = re.search(r"\+CLCC:\s*\d+,\d+,(\d+)", line)
                    if m and m.group(1) == "0":
                        result = "cevaplandı"
                        end = 0
            except ModemError:
                pass
        try:
            self.command("ATH", timeout=5)
        except ModemError:
            pass
        self.urcs.clear()
        return result


class SimulatedModem(Transport):
    """SİMÜLASYON: AT komutlarına cevap veren sahte modül. Hiçbir şey göndermez."""
    simulated = True

    def __init__(self):
        self._q: deque[bytes] = deque()
        self.sent_sms: list[tuple[str, str]] = []
        self.calls: list[str] = []
        self._pending_sms: str | None = None
        self.charset = "GSM"

    def _r(self, *lines):
        for ln in lines:
            self._q.append(ln.encode() + b"\r\n")

    def write(self, data: bytes) -> None:
        if self._pending_sms is not None:
            body = data.rstrip(b"\x1a").decode()
            if self.charset == "UCS2":
                body = bytes.fromhex(body).decode("utf-16-be")
                num = bytes.fromhex(self._pending_sms).decode("utf-16-be")
            else:
                num = self._pending_sms
            self.sent_sms.append((num, body))
            self._pending_sms = None
            self._r("+CMGS: 7", "OK")
            return
        cmd = data.decode().strip()
        table = {"AT": [], "ATE0": [], "AT+CMEE=2": [], "AT+CGMI": ["SIMULASYON"],
                 "AT+CGMM": ["SIM-LTE"], "AT+CGMR": ["0.0"], "AT+CPIN?": ["+CPIN: READY"],
                 "AT+CSQ": ["+CSQ: 21,99"], "AT+CEREG?": ["+CEREG: 0,1"],
                 "AT+COPS?": ['+COPS: 0,0,"SIMULASYON",7'], "AT+CMGF=1": [],
                 "AT+CSMP=17,167,0,8": [], "AT+CSMP=17,167,0,0": [], "ATH": [],
                 "AT+CLCC": []}
        if cmd.startswith("AT+CSCS="):
            self.charset = cmd.split('"')[1]
            self._r("OK")
        elif cmd.startswith("AT+CMGS="):
            self._pending_sms = cmd.split('"')[1]
            self._r("> ")
        elif cmd.startswith("ATD"):
            self.calls.append(cmd[3:].rstrip(";"))
            self._r("OK")
        elif cmd in table:
            self._r(*table[cmd], "OK")
        else:
            self._r("ERROR")

    def readline(self) -> bytes:
        if self._q:
            return self._q.popleft()
        time.sleep(0.01)
        return b""

    def close(self) -> None:
        pass


class CellularService:
    def __init__(self, app, transport_factory=None):
        self.app = app
        self._factory = transport_factory
        self.modem: AtModem | None = None
        self.state: dict = {}
        self.error = ""
        self._sms_times: deque[float] = deque()
        self._call_times: deque[float] = deque()
        self._lock = asyncio.Lock()

    @property
    def cfg(self):
        return self.app.cfg

    def _open(self) -> Transport:
        if self._factory:
            return self._factory()
        if self.cfg.get("cellular.simulate"):
            return SimulatedModem()
        port = self.cfg.get("cellular.port")
        if not port:
            raise SerialUnavailable("Modül portu ayarlanmadı (Kurulum > Hücresel)")
        return PySerialTransport(port, self.cfg.get("cellular.baud", 115200), timeout=0.3)

    @property
    def simulated(self) -> bool:
        return bool(self.modem and self.modem.tr.simulated)

    async def connect(self) -> dict:
        if not self.cfg.get("cellular.enabled"):
            self.error = "kapalı"
            return self.status()
        try:
            if self.modem:
                self.modem.tr.close()
            self.modem = AtModem(await asyncio.to_thread(self._open))
            info = await asyncio.to_thread(self.modem.probe)
            self.state = {**info, **await asyncio.to_thread(self._snapshot)}
            self.error = ""
        except (SerialUnavailable, ModemError) as e:
            self.modem, self.error = None, str(e)
        self.app.bus.publish("cellular_status", self.status(), source="cellular",
                             kind="simulation" if self.simulated else "real")
        return self.status()

    def _snapshot(self) -> dict:
        return {"sim": self.modem.sim_status(), "signal_dbm": self.modem.signal_dbm(),
                "registration": self.modem.registration(), "operator": self.modem.operator(),
                "checked": time.time()}

    async def refresh(self) -> dict:
        if not self.modem:
            return await self.connect()
        try:
            self.state.update(await asyncio.to_thread(self._snapshot))
            self.error = ""
        except ModemError as e:
            self.error = str(e)
        return self.status()

    def available(self) -> bool:
        return self.modem is not None and "kayıtlı (" in str(self.state.get("registration"))

    def status(self) -> dict:
        if not self.cfg.get("cellular.enabled"):
            return {"state": "disabled", "detail": "kapalı (Kurulum > Hücresel)"}
        if not self.modem:
            return {"state": "error", "detail": self.error or "bağlı değil"}
        s = self.state
        sig = f"{s.get('signal_dbm')} dBm" if s.get("signal_dbm") is not None else "sinyal yok"
        return {"state": "simulation" if self.simulated else ("ok" if self.available()
                                                              else "warn"),
                "detail": f"{s.get('model', '?')} · SIM {s.get('sim')} · {sig} · "
                          f"{s.get('registration')} · {s.get('operator')}", **s}

    # --- kurallar
    def _check(self, contact: dict, kind: str, urgent: bool) -> str | None:
        num = (contact.get("phone") or "").strip()
        if not num:
            return "kişinin numarası yok"
        if num in EMERGENCY or num.lstrip("+").lstrip("0") in {"112", "110", "155", "156"}:
            return "acil numaralar otomatik aranamaz/mesajlanamaz"
        if kind == "sms" and not contact.get("allow_sms"):
            return f"{contact['name']} için SMS izni yok"
        if kind == "call" and not contact.get("allow_call"):
            return f"{contact['name']} için arama izni yok"
        if not self.available():
            return "modül hazır değil: " + (self.error or str(self.state.get("registration")))
        times = self._sms_times if kind == "sms" else self._call_times
        limit = self.cfg.get(f"cellular.max_{'sms' if kind == 'sms' else 'calls'}_per_hour", 5)
        now = time.time()
        while times and now - times[0] > 3600:
            times.popleft()
        if not urgent and len(times) >= limit:
            return "saatlik sınır"
        if not urgent and in_quiet_hours(dt.datetime.now().time(),
                                         self.cfg.get("notify.quiet_start", "23:00"),
                                         self.cfg.get("notify.quiet_end", "07:00")):
            return "sessiz saat"
        return None

    def _log(self, channel, contact, summary, outcome, attempts):
        tag = " [SİMÜLASYON]" if self.simulated else ""
        self.app.storage.execute(
            "INSERT INTO deliveries(ts,channel,target,summary,outcome,attempts) "
            "VALUES (?,?,?,?,?,?)", (time.time(), channel, contact["name"], summary[:200],
                                     outcome + tag, attempts))

    async def send_sms(self, contact: dict, text: str, urgent: bool = False) -> dict:
        why = self._check(contact, "sms", urgent)
        if why:
            self._log("sms", contact, text, f"gönderilmedi: {why}", 0)
            return {"ok": False, "error": why}
        async with self._lock:
            err = ""
            for attempt in range(1, 3):
                try:
                    await asyncio.to_thread(self.modem.send_sms, contact["phone"], text)
                    err = ""
                    break
                except ModemError as e:
                    err = str(e)
                    await asyncio.sleep(2)
            self._sms_times.append(time.time())
            self._log("sms", contact, text, "gönderildi" if not err else f"başarısız: {err}",
                      attempt)
        kind = "simulation" if self.simulated else "real"
        self.app.bus.publish("cellular_event", {
            "text": f"SMS → {contact['name']}: " + ("gönderildi" if not err else err)},
            source="cellular", kind=kind, feed=True)
        return {"ok": not err, "error": err or None, "simulated": self.simulated}

    async def ring(self, contact: dict, urgent: bool = False) -> dict:
        why = self._check(contact, "call", urgent)
        if why:
            self._log("arama", contact, "dikkat araması", f"yapılmadı: {why}", 0)
            return {"ok": False, "error": why}
        async with self._lock:
            try:
                res = await asyncio.to_thread(self.modem.ring, contact["phone"],
                                              self.cfg.get("cellular.ring_seconds", 25))
                err = ""
            except ModemError as e:
                res, err = "", str(e)
            self._call_times.append(time.time())
            self._log("arama", contact, "dikkat araması", res or f"başarısız: {err}", 1)
        self.app.bus.publish("cellular_event", {
            "text": f"Arama → {contact['name']}: {res or err}"}, source="cellular",
            kind="simulation" if self.simulated else "real", feed=True)
        return {"ok": not err, "result": res, "error": err or None}

    def close(self) -> None:
        if self.modem:
            self.modem.tr.close()
            self.modem = None
