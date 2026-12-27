"""Ayar yükleme.

Ayarlar `config.toml` dosyasından okunur (yoksa varsayılanlar kullanılır).
Gizli bilgiler (API anahtarları) bu dosyada TUTULMAZ: ortam değişkeninden veya
Windows Kimlik Bilgisi Yöneticisi'nden (keyring) okunur. Dosyada anahtar bulunursa
yok sayılır ve uyarı verilir.
"""
from __future__ import annotations

import copy
import ipaddress
import logging
import os
import sys
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

log = logging.getLogger("jarvis.config")

PROJECT_ROOT = Path(__file__).resolve().parent.parent

DEFAULTS: dict[str, Any] = {
    "server": {"host": "127.0.0.1", "port": 8765},
    "assistant": {
        "name": "JARVIS",
        "user_name": "",
        "verbosity": "kisa",          # kisa | normal | ayrintili
        "history_turns": 12,
        "max_tool_rounds": 3,
    },
    "llm": {
        # Sırayla denenir. "simulation" yalnızca açıkça seçilirse kullanılır.
        "order": ["ollama"],
        "allow_fallback": True,
        "ollama": {"base_url": "http://127.0.0.1:11434", "model": "qwen2.5:7b", "timeout": 120},
        "anthropic": {"model": "claude-sonnet-5-5", "max_tokens": 1024, "timeout": 120},
        "openai_compat": {"base_url": "", "model": "", "timeout": 120},
    },
    "voice": {
        "stt": "whisper",              # whisper | none
        "whisper_model": "small",      # tiny | base | small | medium
        "whisper_device": "cpu",       # cpu | cuda
        "tts": "browser",              # browser | piper | sapi | none
        "piper_exe": "",
        "piper_model": "",
        "sapi_voice": "",              # boşsa Türkçe ses aranır
        "speak_replies": True,
        "max_record_seconds": 60,
    },
    "privacy": {"mic_enabled": False, "camera_enabled": False, "location_enabled": False},
    "permissions": {
        # 0=okuma, 1=geri alınabilir: bu seviyeye kadar onay istemeden çalışır
        "auto_approve_max_risk": 1,
        "confirmation_ttl_seconds": 120,
    },
    "simulation": {"enabled": False, "interval_seconds": 8},
    "memory": {"max_in_prompt": 40},
    "notify": {
        "enabled": False,
        "server": "https://ntfy.sh",
        "topic": "",              # boşsa rastgele üretilir (veri klasöründe saklanır)
        "family_topic": "",       # aile/acil kişiler bu konuya abone olur (SOS)
        "quiet_start": "23:00",
        "quiet_end": "07:00",
        "max_per_hour": 20,
        "dedupe_seconds": 120,
    },
    "phone": {
        "enabled": False,
        "public_host": "",        # ör. "bilgisayar.kuyruk-adi.ts.net" (tailscale serve)
        "checkin_grace_minutes": 10,
        "location_history_days": 7,
    },
    "esp32": {"enabled": False, "port": "", "simulate": False, "heartbeat_timeout": 10},
    "cellular": {
        "enabled": False, "port": "", "baud": 115200, "simulate": False,
        "max_sms_per_hour": 10, "max_calls_per_hour": 3, "ring_seconds": 25,
    },
    "camera": {
        "retention_days": 7, "clip_pre_seconds": 3, "clip_post_seconds": 5,
        "cooldown_seconds": 60, "dwell_seconds": 20, "fps": 5, "min_area": 0.01,
        "yolo_onnx": "", "alert_repeat_seconds": 30, "alert_max_repeats": 4,
    },
    "gods_eye": {
        "tile_url": "https://tile.openstreetmap.org/{z}/{x}/{y}.png",
        "center": [41.015, 28.979], "zoom": 12,
    },
    "paths": {"data_dir": ""},
}

_SECRET_KEYS = {"api_key", "apikey", "token", "password", "secret", "parola", "sifre"}


class ConfigError(ValueError):
    pass


def _deep_merge(base: dict, override: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in override.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def _strip_secrets(d: dict, path: str = "") -> list[str]:
    found = []
    for k in list(d.keys()):
        full = f"{path}.{k}" if path else k
        if isinstance(d[k], dict):
            found += _strip_secrets(d[k], full)
        elif k.lower() in _SECRET_KEYS:
            found.append(full)
            del d[k]
    return found


def default_data_dir() -> Path:
    if sys.platform == "win32" and os.environ.get("LOCALAPPDATA"):
        return Path(os.environ["LOCALAPPDATA"]) / "Jarvis"
    return Path.home() / ".jarvis"


def _is_loopback(host: str) -> bool:
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


@dataclass
class Config:
    data: dict = field(default_factory=lambda: copy.deepcopy(DEFAULTS))
    source: Path | None = None
    warnings: list[str] = field(default_factory=list)

    def get(self, dotted: str, default: Any = None) -> Any:
        cur: Any = self.data
        for part in dotted.split("."):
            if not isinstance(cur, dict) or part not in cur:
                return default
            cur = cur[part]
        return cur

    def set(self, dotted: str, value: Any) -> None:
        parts = dotted.split(".")
        cur = self.data
        for p in parts[:-1]:
            cur = cur.setdefault(p, {})
        cur[parts[-1]] = value

    @property
    def data_dir(self) -> Path:
        p = self.get("paths.data_dir") or ""
        return Path(p) if p else default_data_dir()

    def validate(self) -> None:
        host = self.get("server.host")
        if not _is_loopback(str(host)):
            # Aşama 1'de uzaktan erişim yok. Ham portu ağa açmayı reddet.
            raise ConfigError(
                f"server.host='{host}' kabul edilmedi: Aşama 1'de sunucu yalnızca "
                "127.0.0.1 üzerinde çalışır. Uzaktan erişim Aşama 3'te kimlik doğrulamalı "
                "ve şifreli tünel ile eklenecek."
            )
        risk = self.get("permissions.auto_approve_max_risk")
        if not isinstance(risk, int) or not 0 <= risk <= 1:
            raise ConfigError("permissions.auto_approve_max_risk 0 veya 1 olmalı "
                              "(hassas ve kritik işlemler otomatik onaylanamaz).")


def load_config(path: Path | None = None) -> Config:
    if path is None and getattr(sys, "frozen", False):
        path = default_data_dir().with_name("JarvisPersonal") / "config.toml"
    path = path or (PROJECT_ROOT / "config.toml")
    cfg = Config(source=path)
    if getattr(sys, "frozen", False):
        cfg.set("paths.data_dir", str(path.parent))
    if path.exists():
        with open(path, "rb") as f:
            user = tomllib.load(f)
        secrets = _strip_secrets(user)
        for s in secrets:
            msg = (f"'{s}' ayar dosyasında bulundu ve YOK SAYILDI. Anahtarları ortam "
                   "değişkeni veya Windows Kimlik Bilgisi Yöneticisi ile verin (README).")
            cfg.warnings.append(msg)
            log.warning(msg)
        cfg.data = _deep_merge(cfg.data, user)
        cfg.source = path
    cfg.validate()
    return cfg
