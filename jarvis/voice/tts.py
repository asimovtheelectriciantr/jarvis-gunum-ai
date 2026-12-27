"""Metni sese çevirme.

  browser  WebView2/Edge'in Web Speech API'si (kurulum gerektirmez; Windows'ta Türkçe
           ses paketinin yüklü olması gerekir)
  piper    Piper yerel nöral TTS (ücretsiz, çevrimdışı; piper.exe + Türkçe .onnx ses)
  sapi     Windows SAPI5, pyttsx3 ile (çevrimdışı)
  none     sesli cevap yok

Cevap cümle cümle seslendirilir; böylece model yazmayı bitirmeden konuşma başlar ve
kullanıcı konuşmaya başlayınca kuyruk anında temizlenir (kesme).
"""
from __future__ import annotations

import asyncio
import re
import shutil
import subprocess
import uuid
from pathlib import Path


class TTSUnavailable(RuntimeError):
    pass


_SENT_END = re.compile(r"([.!?…]+[\"')\]]?)(\s+|$)")


class SentenceSplitter:
    """Akan metni seslendirilebilir cümlelere böler."""

    def __init__(self, min_len: int = 12, max_len: int = 240):
        self.buf = ""
        self.min_len, self.max_len = min_len, max_len

    def feed(self, text: str) -> list[str]:
        self.buf += text
        out = []
        while True:
            m = None
            for cand in _SENT_END.finditer(self.buf):
                if cand.end() >= self.min_len and cand.group(2):
                    m = cand
                    break
            if m:
                out.append(self.buf[:m.end()].strip())
                self.buf = self.buf[m.end():]
                continue
            if len(self.buf) > self.max_len:
                cut = self.buf.rfind(" ", 0, self.max_len)
                cut = cut if cut > self.min_len else self.max_len
                out.append(self.buf[:cut].strip())
                self.buf = self.buf[cut:]
                continue
            break
        return [s for s in out if s]

    def flush(self) -> list[str]:
        rest, self.buf = self.buf.strip(), ""
        return [rest] if rest else []


def clean_for_speech(text: str) -> str:
    text = re.sub(r"```.*?```", " kod bloğu ", text, flags=re.S)
    text = re.sub(r"`([^`]*)`", r"\1", text)
    text = re.sub(r"[*_#>|]+", " ", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    return re.sub(r"\s+", " ", text).strip()


class TTSEngine:
    def __init__(self, cfg, cache_dir: Path):
        self.cfg = cfg
        self.cache = cache_dir
        self.cache.mkdir(parents=True, exist_ok=True)
        self._sapi_lock = asyncio.Lock()

    @property
    def mode(self) -> str:
        return self.cfg.get("voice.tts", "browser")

    def status(self) -> tuple[bool, str]:
        m = self.mode
        if m == "none":
            return False, "sesli cevap kapalı"
        if m == "browser":
            return True, "tarayıcı sesi (Türkçe ses paketi gerekir)"
        if m == "piper":
            exe = self.cfg.get("voice.piper_exe") or shutil.which("piper") or ""
            model = self.cfg.get("voice.piper_model") or ""
            if not exe or not Path(exe).exists():
                return False, "piper bulunamadı (pip install piper-tts veya voice.piper_exe)"
            if not model or not Path(model).exists():
                return False, "Piper ses modeli bulunamadı (voice.piper_model)"
            return True, f"Piper: {Path(model).stem}"
        if m == "sapi":
            try:
                import pyttsx3  # noqa: F401
                return True, "Windows SAPI"
            except Exception:
                return False, "pyttsx3 kurulu değil"
        return False, f"bilinmeyen TTS: {m}"

    async def synthesize(self, text: str) -> str | None:
        """Ses dosyası üretir, dosya adını döndürür. browser modunda None döner
        (seslendirmeyi arayüz yapar)."""
        text = clean_for_speech(text)
        if not text or self.mode in ("browser", "none"):
            return None
        ok, why = self.status()
        if not ok:
            raise TTSUnavailable(why)
        name = f"{uuid.uuid4().hex}.wav"
        out = self.cache / name
        if self.mode == "piper":
            await asyncio.to_thread(self._piper, text, out)
        else:
            async with self._sapi_lock:
                await asyncio.to_thread(self._sapi, text, out)
        if not out.exists() or out.stat().st_size < 100:
            raise TTSUnavailable("ses dosyası üretilemedi")
        self._prune()
        return name

    def _piper(self, text: str, out: Path) -> None:
        exe = self.cfg.get("voice.piper_exe") or shutil.which("piper")
        model = self.cfg.get("voice.piper_model")
        # Metin stdin ile verilir; kabuk kullanılmaz (komut enjeksiyonu yok).
        subprocess.run([exe, "--model", model, "--output_file", str(out)],
                       input=text.encode("utf-8"), capture_output=True, timeout=60,
                       check=True)

    def _sapi(self, text: str, out: Path) -> None:
        import pyttsx3
        eng = pyttsx3.init()
        want = (self.cfg.get("voice.sapi_voice") or "").lower()
        for v in eng.getProperty("voices"):
            vid = f"{v.id} {v.name}".lower()
            if (want and want in vid) or (not want and ("turkish" in vid or "tr-tr" in vid
                                                        or "tolga" in vid)):
                eng.setProperty("voice", v.id)
                break
        eng.save_to_file(text, str(out))
        eng.runAndWait()

    def path_for(self, name: str) -> Path | None:
        if not re.fullmatch(r"[0-9a-f]{32}\.wav", name):
            return None
        p = self.cache / name
        return p if p.exists() else None

    def _prune(self, keep: int = 60) -> None:
        files = sorted(self.cache.glob("*.wav"), key=lambda p: p.stat().st_mtime)
        for p in files[:-keep]:
            try:
                p.unlink()
            except OSError:
                pass
