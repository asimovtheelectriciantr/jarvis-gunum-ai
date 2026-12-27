"""Seri port soyutlaması. Gerçek port pyserial ile açılır; testler ve simülatörler aynı
arayüzü uygular."""
from __future__ import annotations


class SerialUnavailable(RuntimeError):
    pass


class Transport:
    def write(self, data: bytes) -> None: ...
    def readline(self) -> bytes: ...        # zaman aşımında b"" döner
    def close(self) -> None: ...
    simulated = False


class PySerialTransport(Transport):
    def __init__(self, port: str, baud: int = 115200, timeout: float = 0.5):
        try:
            import serial
        except ImportError:
            raise SerialUnavailable("pyserial kurulu değil (pip install pyserial)") from None
        try:
            self._s = serial.Serial(port, baud, timeout=timeout)
        except Exception as e:
            raise SerialUnavailable(f"{port} açılamadı: {e}") from None

    def write(self, data: bytes) -> None:
        self._s.write(data)
        self._s.flush()

    def readline(self) -> bytes:
        return self._s.readline()

    def close(self) -> None:
        try:
            self._s.close()
        except Exception:
            pass


def list_ports() -> list[dict]:
    try:
        from serial.tools import list_ports as lp
    except ImportError:
        return []
    return [{"device": p.device, "description": p.description, "vid": p.vid, "pid": p.pid}
            for p in lp.comports()]


ESPRESSIF_VID = 0x303A


def find_esp32_port() -> str | None:
    for p in list_ports():
        if p["vid"] == ESPRESSIF_VID:
            return p["device"]
    return None
