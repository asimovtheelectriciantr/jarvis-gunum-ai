"""Somut sağlayıcılar: Ollama (yerel), Anthropic API (ücretli), OpenAI uyumlu uç nokta,
ve açıkça işaretli SİMÜLASYON sağlayıcısı."""
from __future__ import annotations

import asyncio
import json
import random
from typing import AsyncIterator

from ..secrets import get_secret
from .base import Health, LLMError, LLMProvider, Message, http_json, iter_sse_data, stream_lines


class OllamaProvider(LLMProvider):
    name, label, local = "ollama", "Ollama (yerel)", True

    def __init__(self, base_url: str, model: str, timeout: float = 120):
        self.base = base_url.rstrip("/")
        self.model = model
        self.timeout = timeout

    async def health(self) -> Health:
        try:
            data = await asyncio.to_thread(http_json, f"{self.base}/api/tags", None, 4)
        except LLMError as e:
            return Health(False, f"Ollama çalışmıyor ({e})", True)
        names = {m.get("name", "") for m in data.get("models", [])}
        bare = {n.split(":")[0] for n in names}
        if self.model in names or (":" not in self.model and self.model in bare):
            return Health(True, f"{self.model} hazır", True)
        return Health(False, f"'{self.model}' indirilmemiş. Komut: ollama pull {self.model}", True)

    async def stream(self, system, messages, cancel) -> AsyncIterator[str]:
        body = {"model": self.model, "stream": True,
                "messages": [{"role": "system", "content": system}]
                + [{"role": m.role, "content": m.content} for m in messages]}
        async for line in stream_lines(f"{self.base}/api/chat", {}, body, self.timeout, cancel):
            line = line.strip()
            if not line:
                continue
            obj = json.loads(line)
            if obj.get("error"):
                raise LLMError(obj["error"])
            piece = obj.get("message", {}).get("content", "")
            if piece:
                yield piece
            if obj.get("done"):
                return


class AnthropicProvider(LLMProvider):
    name, label, local = "anthropic", "Anthropic API (ücretli)", False
    URL = "https://api.anthropic.com/v1"

    def __init__(self, model: str, max_tokens: int = 1024, timeout: float = 120):
        self.model, self.max_tokens, self.timeout = model, max_tokens, timeout

    def _headers(self) -> dict:
        key = get_secret("anthropic")
        if not key:
            raise LLMError("ANTHROPIC_API_KEY tanımlı değil")
        return {"x-api-key": key, "anthropic-version": "2023-06-01"}

    async def health(self) -> Health:
        try:
            h = self._headers()
            await asyncio.to_thread(http_json, f"{self.URL}/models", h, 6)
            return Health(True, f"{self.model} (anahtar geçerli)", False)
        except LLMError as e:
            return Health(False, str(e), False)

    async def stream(self, system, messages, cancel) -> AsyncIterator[str]:
        body = {"model": self.model, "max_tokens": self.max_tokens, "system": system,
                "stream": True,
                "messages": [{"role": m.role, "content": m.content} for m in messages]}
        async for line in stream_lines(f"{self.URL}/messages", self._headers(), body,
                                       self.timeout, cancel):
            data = iter_sse_data(line)
            if not data:
                continue
            obj = json.loads(data)
            t = obj.get("type")
            if t == "content_block_delta" and obj["delta"].get("type") == "text_delta":
                yield obj["delta"]["text"]
            elif t == "error":
                raise LLMError(obj.get("error", {}).get("message", "API hatası"))
            elif t == "message_stop":
                return


class OpenAICompatProvider(LLMProvider):
    """LM Studio, llama.cpp sunucusu, OpenRouter vb. OpenAI uyumlu uç noktalar."""
    name, label = "openai_compat", "OpenAI uyumlu uç nokta"

    def __init__(self, base_url: str, model: str, timeout: float = 120):
        self.base = base_url.rstrip("/")
        self.model, self.timeout = model, timeout
        self.local = self.base.startswith(("http://127.", "http://localhost"))

    def _headers(self) -> dict:
        key = get_secret("openai_compat")
        return {"Authorization": f"Bearer {key}"} if key else {}

    async def health(self) -> Health:
        if not self.base or not self.model:
            return Health(False, "base_url/model ayarlanmadı", self.local)
        try:
            await asyncio.to_thread(http_json, f"{self.base}/models", self._headers(), 5)
            return Health(True, f"{self.model} erişilebilir", self.local)
        except LLMError as e:
            return Health(False, str(e), self.local)

    async def stream(self, system, messages, cancel) -> AsyncIterator[str]:
        body = {"model": self.model, "stream": True,
                "messages": [{"role": "system", "content": system}]
                + [{"role": m.role, "content": m.content} for m in messages]}
        async for line in stream_lines(f"{self.base}/chat/completions", self._headers(), body,
                                       self.timeout, cancel):
            data = iter_sse_data(line)
            if not data:
                continue
            if data == "[DONE]":
                return
            obj = json.loads(data)
            for ch in obj.get("choices", []):
                piece = (ch.get("delta") or {}).get("content")
                if piece:
                    yield piece


class SimulationProvider(LLMProvider):
    """Model yokken arayüzü denemek için. Yanıtları GERÇEK DEĞİLDİR ve öyle işaretlenir."""
    name, label, local, kind = "simulation", "SİMÜLASYON modeli", True, "simulation"

    CANNED = [
        "Simülasyon modundayım; gerçek bir dil modeline bağlı değilim. "
        "Arayüzü, sesi ve olay akışını deneyebilirsin.",
        "Bu bir örnek yanıttır. Gerçek cevaplar için Ayarlar'dan Ollama veya bir API seç.",
        "Anlaşıldı. (SİMÜLASYON) Gerçek modele bağlandığımda bu isteği işleyebilirim.",
    ]

    async def health(self) -> Health:
        return Health(True, "SİMÜLASYON — gerçek model değil", True)

    async def stream(self, system, messages, cancel) -> AsyncIterator[str]:
        last = messages[-1].content if messages else ""
        if last.startswith("[ARAÇ SONUCU]"):
            text = "Araç gerçekten çalıştı; sonucu olay akışında. (SİMÜLASYON yanıtı)"
        elif "saat" in last.lower():
            text = 'Saate bakıyorum. <arac>{"ad": "saat_tarih", "parametreler": {}}</arac>'
        else:
            text = random.choice(self.CANNED)
        for word in text.split(" "):
            if cancel.is_set():
                return
            await asyncio.sleep(0.03)
            yield word + " "


def build_provider(name: str, cfg) -> LLMProvider:
    c = cfg.get(f"llm.{name}", {}) or {}
    if name == "ollama":
        return OllamaProvider(c.get("base_url", "http://127.0.0.1:11434"), c.get("model", ""),
                              c.get("timeout", 120))
    if name == "anthropic":
        return AnthropicProvider(c.get("model", ""), c.get("max_tokens", 1024),
                                 c.get("timeout", 120))
    if name == "openai_compat":
        return OpenAICompatProvider(c.get("base_url", ""), c.get("model", ""),
                                    c.get("timeout", 120))
    if name == "simulation":
        return SimulationProvider()
    raise ValueError(f"bilinmeyen sağlayıcı: {name}")
