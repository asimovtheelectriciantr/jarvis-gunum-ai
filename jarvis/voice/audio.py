"""Bas-konuş mikrofon kaydı (arka uçta, `sounddevice` ile).

Kayıt tarayıcıda değil arka uçta yapılır; böylece mikrofon kapatma anahtarı kaynağında
uygulanır: kapalıyken mikrofon akışı hiç açılmaz.
"""
from __future__ import annotations

import threading
import time
from typing import Callable

SAMPLE_RATE = 16000


class MicUnavailable(RuntimeError):
    pass


class PushToTalkRecorder:
    def __init__(self, on_level: Callable[[float], None] | None = None,
                 max_seconds: float = 60):
        self.on_level = on_level
        self.max_seconds = max_seconds
        self._stream = None
        self._chunks: list = []
        self._lock = threading.Lock()
        self._started = 0.0
        self._last_level = 0.0
        self.enabled = True

    @staticmethod
    def available() -> tuple[bool, str]:
        try:
            import sounddevice as sd  # noqa: F401
            import numpy  # noqa: F401
        except Exception:
            return False, "sounddevice/numpy kurulu değil (requirements-voice.txt)"
        try:
            import sounddevice as sd
            dev = sd.query_devices(kind="input")
            return True, dev.get("name", "mikrofon")
        except Exception as e:
            return False, f"mikrofon bulunamadı: {e}"

    @property
    def recording(self) -> bool:
        return self._stream is not None

    def start(self) -> None:
        if not self.enabled:
            raise MicUnavailable("Mikrofon kapalı (gizlilik anahtarı).")
        if self._stream is not None:
            return
        try:
            import numpy as np
            import sounddevice as sd
        except Exception:
            raise MicUnavailable("sounddevice kurulu değil") from None

        self._chunks = []
        self._started = time.time()

        def cb(indata, frames, t, status):
            with self._lock:
                self._chunks.append(indata.copy())
            now = time.time()
            if self.on_level and now - self._last_level > 0.05:
                self._last_level = now
                self.on_level(float(np.sqrt(np.mean(indata.astype("float32") ** 2))))
            if now - self._started > self.max_seconds:
                raise sd.CallbackStop

        try:
            self._stream = sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="float32",
                                          callback=cb, blocksize=800)
            self._stream.start()
        except Exception as e:
            self._stream = None
            raise MicUnavailable(f"mikrofon açılamadı: {e}") from None

    def stop(self):
        """Kaydı bitirir ve float32 mono 16 kHz dizi döndürür (veya None)."""
        s, self._stream = self._stream, None
        if s is None:
            return None
        try:
            s.stop()
            s.close()
        except Exception:
            pass
        import numpy as np
        with self._lock:
            chunks, self._chunks = self._chunks, []
        if not chunks:
            return None
        return np.concatenate(chunks)[:, 0]

    def abort(self) -> None:
        self.stop()
