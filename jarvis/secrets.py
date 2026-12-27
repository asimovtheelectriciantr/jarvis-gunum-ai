"""Gizli bilgi erişimi ve günlük temizleme.

Sıra: 1) ortam değişkeni  2) keyring (Windows Kimlik Bilgisi Yöneticisi).
Değerler hiçbir zaman günlüğe veya arayüze yazılmaz.
"""
from __future__ import annotations

import logging
import os
import re

SERVICE = "jarvis-asistan"

ENV_NAMES = {
    "anthropic": "ANTHROPIC_API_KEY",
    "openai_compat": "JARVIS_OPENAI_COMPAT_KEY",
}


def get_secret(name: str) -> str | None:
    env = ENV_NAMES.get(name, f"JARVIS_{name.upper()}")
    val = os.environ.get(env)
    if val:
        return val.strip()
    try:
        import keyring  # isteğe bağlı
        val = keyring.get_password(SERVICE, name)
        return val.strip() if val else None
    except Exception:
        return None


def has_secret(name: str) -> bool:
    return bool(get_secret(name))


_PATTERNS = [
    re.compile(r"sk-ant-[A-Za-z0-9_\-]{8,}"),
    re.compile(r"sk-[A-Za-z0-9_\-]{16,}"),
    re.compile(r"(?i)(api[_-]?key|token|password|parola|authorization|x-api-key)"
               r"([\"']?\s*[:=]\s*[\"']?)(?:Bearer\s+)?[^\s\"',}]+"),
]


_URL_CRED = re.compile(r"(\b[a-z][a-z0-9+.-]*://)([^/\s:@]+):([^/\s@]+)@", re.I)


def redact(text: str) -> str:
    if not text:
        return text
    out = _URL_CRED.sub(r"\1\2:[GİZLİ]@", text)
    out = _PATTERNS[0].sub("[GİZLİ]", out)
    out = _PATTERNS[1].sub("[GİZLİ]", out)
    out = _PATTERNS[2].sub(lambda m: f"{m.group(1)}{m.group(2)}[GİZLİ]", out)
    return out


class RedactingFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        try:
            msg = record.getMessage()
        except Exception:
            return True
        record.msg = redact(msg)
        record.args = ()
        return True


def setup_logging(log_dir, level=logging.INFO) -> None:
    from logging.handlers import RotatingFileHandler
    log_dir.mkdir(parents=True, exist_ok=True)
    root = logging.getLogger()
    root.setLevel(level)
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    fh = RotatingFileHandler(log_dir / "jarvis.log", maxBytes=2_000_000, backupCount=3,
                             encoding="utf-8")
    sh = logging.StreamHandler()
    for h in (fh, sh):
        h.setFormatter(fmt)
        h.addFilter(RedactingFilter())
        root.addHandler(h)
