import asyncio
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from jarvis.config import Config  # noqa: E402
from jarvis.llm.base import Health, LLMError, LLMProvider  # noqa: E402


class ScriptedProvider(LLMProvider):
    """Önceden yazılmış cevapları sırayla akıtan sahte model."""
    name, label, local = "fake", "Sahte model", True

    def __init__(self, replies, fail=False, name="fake"):
        self.replies = list(replies)
        self.calls = []
        self.fail = fail
        self.name = name

    async def health(self):
        return Health(not self.fail, "test", True)

    async def stream(self, system, messages, cancel):
        self.calls.append((system, list(messages)))
        if self.fail:
            raise LLMError("bağlantı kurulamadı")
        text = self.replies.pop(0) if self.replies else "tamam"
        for i in range(0, len(text), 7):
            if cancel.is_set():
                return
            await asyncio.sleep(0)
            yield text[i:i + 7]


@pytest.fixture(autouse=True)
def isolated(monkeypatch):
    # Testler gerçek kasa, mikrofon veya dış bildirim kullanmamalı.
    from jarvis import secrets
    from jarvis import notify
    from jarvis.voice.audio import PushToTalkRecorder
    monkeypatch.setitem(sys.modules, "keyring", None)
    monkeypatch.setattr(secrets, "get_secret", lambda name: None)
    monkeypatch.setattr(notify, "get_secret", lambda name: None)
    import socket
    connect = socket.socket.connect
    def local_only(sock, address):
        if isinstance(address, tuple) and address[0] not in ("127.0.0.1", "::1"):
            pytest.fail("Dış ağ testte kapalı")
        return connect(sock, address)
    monkeypatch.setattr(socket.socket, "connect", local_only)
    monkeypatch.setattr(PushToTalkRecorder, "available", staticmethod(lambda: (False, "test")))


@pytest.fixture
def cfg(tmp_path):
    c = Config(source=tmp_path / "test.toml")
    c.set("paths.data_dir", str(tmp_path / "data"))
    c.set("voice.speak_replies", False)
    return c


def run(coro):
    return asyncio.run(coro)
