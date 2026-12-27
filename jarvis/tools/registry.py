"""Araç kaydı, parametre doğrulama ve model çıktısından araç çağrısı ayrıştırma.

Model serbest sistem komutu üretemez: yalnızca burada kayıtlı araçları, şemaya uyan
parametrelerle çağırabilir. Kabuk komutu çalıştıran bir araç yoktur.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable

from ..permissions import Risk

Handler = Callable[..., Awaitable[Any]]

_TYPES = {"string": str, "integer": int, "number": (int, float), "boolean": bool}


class ToolError(ValueError):
    pass


@dataclass
class Param:
    type: str
    description: str = ""
    required: bool = False
    enum: list | None = None
    max_len: int = 500
    minimum: float | None = None
    maximum: float | None = None


@dataclass
class ToolSpec:
    name: str
    description: str
    risk: Risk
    handler: Handler
    params: dict[str, Param] = field(default_factory=dict)
    capability: str | None = None
    summarize: Callable[[dict], str] | None = None  # onay ekranı için açıklama

    def describe_for_model(self) -> str:
        ps = ", ".join(
            f"{n}:{p.type}{'' if p.required else '?'}"
            + (f" ({'|'.join(map(str, p.enum))})" if p.enum else "")
            for n, p in self.params.items())
        return f"- {self.name}({ps}): {self.description}"


def validate_args(spec: ToolSpec, args: Any) -> dict:
    if not isinstance(args, dict):
        raise ToolError("parametreler bir nesne olmalı")
    unknown = set(args) - set(spec.params)
    if unknown:
        raise ToolError(f"bilinmeyen parametre: {', '.join(sorted(unknown))}")
    clean = {}
    for name, p in spec.params.items():
        if name not in args:
            if p.required:
                raise ToolError(f"eksik parametre: {name}")
            continue
        v = args[name]
        t = _TYPES[p.type]
        # bool, int'in alt sınıfıdır; ayrıca kontrol et
        if (p.type in ("integer", "number") and isinstance(v, bool)) or not isinstance(v, t):
            raise ToolError(f"{name}: {p.type} bekleniyordu")
        if p.type == "string" and len(v) > p.max_len:
            raise ToolError(f"{name}: en fazla {p.max_len} karakter")
        if p.enum is not None and v not in p.enum:
            raise ToolError(f"{name}: izinli değerler {p.enum}")
        if p.minimum is not None and v < p.minimum:
            raise ToolError(f"{name}: en az {p.minimum}")
        if p.maximum is not None and v > p.maximum:
            raise ToolError(f"{name}: en fazla {p.maximum}")
        clean[name] = v
    return clean


class ToolRegistry:
    def __init__(self):
        self._tools: dict[str, ToolSpec] = {}

    def register(self, spec: ToolSpec) -> None:
        if not re.fullmatch(r"[a-z_]{2,40}", spec.name):
            raise ValueError("araç adı küçük harf ve alt çizgi olmalı")
        self._tools[spec.name] = spec

    def get(self, name: str) -> ToolSpec:
        if name not in self._tools:
            raise ToolError(f"bilinmeyen araç: {name}")
        return self._tools[name]

    def all(self) -> list[ToolSpec]:
        return list(self._tools.values())

    def model_catalog(self) -> str:
        return "\n".join(t.describe_for_model() for t in self._tools.values())


# --- Model çıktısındaki araç çağrıları -------------------------------------------
# Biçim:  <arac>{"ad": "saat_tarih", "parametreler": {}}</arac>
TOOL_RE = re.compile(r"<arac>\s*(\{.*?\})\s*</arac>", re.S)
MAX_CALLS_PER_TURN = 3


@dataclass
class ToolCall:
    name: str
    args: dict
    raw: str


def parse_tool_calls(text: str) -> tuple[list[ToolCall], list[str]]:
    calls, errors = [], []
    for m in TOOL_RE.finditer(text):
        if len(calls) >= MAX_CALLS_PER_TURN:
            errors.append("tur başına en fazla 3 araç çağrısı")
            break
        try:
            obj = json.loads(m.group(1))
            name = obj.get("ad")
            args = obj.get("parametreler", {})
            if not isinstance(name, str):
                raise ValueError("ad eksik")
            calls.append(ToolCall(name, args, m.group(0)))
        except (ValueError, AttributeError) as e:
            errors.append(f"çözümlenemeyen araç çağrısı: {e}")
    return calls, errors


def strip_tool_calls(text: str) -> str:
    return TOOL_RE.sub("", text).strip()


class ToolTagFilter:
    """Akış hâlindeki metinden <arac>...</arac> bloklarını gizler; kalanı yayınlar."""
    OPEN, CLOSE = "<arac>", "</arac>"

    def __init__(self):
        self.buf = ""
        self.inside = False

    def feed(self, chunk: str) -> str:
        self.buf += chunk
        out = []
        while self.buf:
            if self.inside:
                i = self.buf.find(self.CLOSE)
                if i < 0:
                    # kapanışın başlangıcı tamponda kalsın
                    keep = len(self.CLOSE) - 1
                    self.buf = self.buf[-keep:] if len(self.buf) > keep else self.buf
                    break
                self.buf = self.buf[i + len(self.CLOSE):]
                self.inside = False
            else:
                i = self.buf.find(self.OPEN)
                if i >= 0:
                    out.append(self.buf[:i])
                    self.buf = self.buf[i + len(self.OPEN):]
                    self.inside = True
                    continue
                # olası yarım "<ar" etiketini tut
                j = self.buf.rfind("<")
                if j >= 0 and self.OPEN.startswith(self.buf[j:]):
                    out.append(self.buf[:j])
                    self.buf = self.buf[j:]
                else:
                    out.append(self.buf)
                    self.buf = ""
                break
        return "".join(out)

    def flush(self) -> str:
        rest = "" if self.inside else self.buf
        self.buf, self.inside = "", False
        return rest
