"""Konuşmayı metne çevirme: yerel faster-whisper (ücretsiz, çevrimdışı çalışır).

İlk kullanımda model Hugging Face'ten indirilir (small ≈ 500 MB). Sonrasında internet
gerekmez.
"""
from __future__ import annotations

import asyncio
import threading


class STTUnavailable(RuntimeError):
    pass


class WhisperSTT:
    def __init__(self, model_size: str = "small", device: str = "cpu"):
        self.model_size, self.device = model_size, device
        self._model = None
        self._lock = threading.Lock()

    @staticmethod
    def available() -> tuple[bool, str]:
        try:
            import faster_whisper  # noqa: F401
            return True, "faster-whisper kurulu"
        except Exception:
            return False, "faster-whisper kurulu değil (requirements-voice.txt)"

    def _load(self):
        with self._lock:
            if self._model is None:
                try:
                    from faster_whisper import WhisperModel
                except Exception:
                    raise STTUnavailable("faster-whisper kurulu değil") from None
                compute = "int8" if self.device == "cpu" else "float16"
                self._model = WhisperModel(self.model_size, device=self.device,
                                           compute_type=compute)
        return self._model

    def _transcribe(self, audio) -> str:
        model = self._load()
        segments, _info = model.transcribe(audio, language="tr", beam_size=5,
                                           vad_filter=True)
        return " ".join(s.text.strip() for s in segments).strip()

    async def transcribe(self, audio) -> str:
        return await asyncio.to_thread(self._transcribe, audio)

    async def warmup(self) -> None:
        await asyncio.to_thread(self._load)
