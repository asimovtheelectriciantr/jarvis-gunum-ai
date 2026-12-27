"""Arayüzden değiştirilebilen ayarlar (beyaz liste) ve TOML'a yazma.

Gizli bilgiler buradan değiştirilemez ve dosyaya yazılmaz.
"""
from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import urlsplit
from typing import Any

# anahtar -> (tip, izinli değerler veya None)
EDITABLE: dict[str, tuple[type, tuple | None]] = {
    "assistant.user_name": (str, None),
    "assistant.verbosity": (str, ("kisa", "normal", "ayrintili")),
    "llm.order": (list, ("ollama", "anthropic", "openai_compat", "simulation")),
    "llm.allow_fallback": (bool, None),
    "llm.ollama.base_url": (str, None),
    "llm.ollama.model": (str, None),
    "llm.anthropic.model": (str, None),
    "llm.openai_compat.base_url": (str, None),
    "llm.openai_compat.model": (str, None),
    "voice.stt": (str, ("whisper", "none")),
    "voice.whisper_model": (str, ("tiny", "base", "small", "medium", "large-v3")),
    "voice.tts": (str, ("browser", "piper", "sapi", "none")),
    "voice.piper_exe": (str, None),
    "voice.piper_model": (str, None),
    "voice.sapi_voice": (str, None),
    "voice.speak_replies": (bool, None),
    "simulation.interval_seconds": (int, None),
    "notify.enabled": (bool, None),
    "notify.server": (str, None),
    "notify.family_topic": (str, None),
    "notify.quiet_start": (str, None),
    "notify.quiet_end": (str, None),
    "notify.max_per_hour": (int, None),
    "phone.enabled": (bool, None),
    "phone.public_host": (str, None),
    "phone.checkin_grace_minutes": (int, None),
    "esp32.enabled": (bool, None),
    "esp32.port": (str, None),
    "esp32.simulate": (bool, None),
    "cellular.enabled": (bool, None),
    "cellular.port": (str, None),
    "cellular.simulate": (bool, None),
    "cellular.max_sms_per_hour": (int, None),
    "cellular.max_calls_per_hour": (int, None),
    "camera.retention_days": (int, None),
    "camera.cooldown_seconds": (int, None),
    "camera.dwell_seconds": (int, None),
    "camera.yolo_onnx": (str, None),
    "camera.alert_repeat_seconds": (int, None),
    "camera.alert_max_repeats": (int, None),
}

_INT_RANGES = {"simulation.interval_seconds": (2, 3600), "notify.max_per_hour": (1, 500),
               "phone.checkin_grace_minutes": (1, 240), "cellular.max_sms_per_hour": (1, 100),
               "cellular.max_calls_per_hour": (1, 30), "camera.retention_days": (1, 365),
               "camera.cooldown_seconds": (5, 3600), "camera.dwell_seconds": (3, 3600),
               "camera.alert_repeat_seconds": (0, 600), "camera.alert_max_repeats": (1, 20)}


class SettingsError(ValueError):
    pass


def validate_update(key: str, value: Any) -> Any:
    if key not in EDITABLE:
        raise SettingsError(f"değiştirilemez ayar: {key}")
    typ, allowed = EDITABLE[key]
    if typ is int and isinstance(value, bool) or not isinstance(value, typ):
        raise SettingsError(f"{key}: {typ.__name__} bekleniyordu")
    if typ is str:
        value = value.strip()
        if len(value) > 300:
            raise SettingsError(f"{key}: çok uzun")
        if key.endswith("base_url") and value and not value.startswith(("http://", "https://")):
            raise SettingsError(f"{key}: http:// veya https:// ile başlamalı")
    if typ is list:
        if not value or not all(v in allowed for v in value) or len(set(value)) != len(value):
            raise SettingsError(f"{key}: izinli değerler {allowed}")
    elif allowed is not None and value not in allowed:
        raise SettingsError(f"{key}: izinli değerler {allowed}")
    if typ is int:
        lo, hi = _INT_RANGES.get(key, (0, 10**6))
        if not lo <= value <= hi:
            raise SettingsError(f"{key}: {lo}-{hi} arası olmalı")
    if key in ("notify.quiet_start", "notify.quiet_end") and not re.fullmatch(
            r"([01][0-9]|2[0-3]):[0-5][0-9]", value):
        raise SettingsError(f"{key}: SS:DD biçiminde olmalı")
    if key == "phone.public_host" and value:
        value = value.lower()
        if (len(value) > 253 or "xn--" in value or not re.fullmatch(
                r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,24}", value)):
            raise SettingsError("Yalnızca alan adını yazın (ör. asistan.example.com).")
    if key == "notify.server" or key.endswith("base_url") and value:
        u = urlsplit(value)
        if (not u.hostname or u.username is not None or u.password is not None or u.fragment
                or u.query or "\\" in value or any(c.isspace() for c in value)
                or not (u.scheme == "https" or u.scheme == "http" and
                        u.hostname in ("127.0.0.1", "localhost", "::1"))):
            raise SettingsError("Dış hizmetlerde kimlik bilgisi içermeyen HTTPS adresi gerekir.")
    if key.endswith(".port") and value and not re.fullmatch(r"(COM[0-9]{1,3}|/dev/[\w/.-]+)",
                                                          value):
        raise SettingsError(f"{key}: COM3 gibi bir port adı olmalı")
    return value


def snapshot(cfg) -> dict:
    return {k: cfg.get(k) for k in EDITABLE}


def _toml_value(v: Any) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return str(v)
    if isinstance(v, list):
        return "[" + ", ".join(_toml_value(x) for x in v) + "]"
    s = str(v).replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")
    return f'"{s}"'


def to_toml(data: dict) -> str:
    lines: list[str] = ["# JARVIS ayarları — arayüzden kaydedildi. Gizli anahtar YAZMAYIN.\n"]

    def emit(table: dict, prefix: str):
        scalars = {k: v for k, v in table.items() if not isinstance(v, dict)}
        if scalars:
            if prefix:
                lines.append(f"\n[{prefix}]")
            for k, v in scalars.items():
                lines.append(f"{k} = {_toml_value(v)}")
        for k, v in table.items():
            if isinstance(v, dict):
                emit(v, f"{prefix}.{k}" if prefix else k)

    emit(data, "")
    return "\n".join(lines) + "\n"


def save(cfg, path: Path) -> None:
    from tempfile import NamedTemporaryFile
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as tmp:
        tmp.write(to_toml(cfg.data))
    Path(tmp.name).replace(path)
