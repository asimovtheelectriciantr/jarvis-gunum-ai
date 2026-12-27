"""Araç doğrulama ve model çıktısı ayrıştırma testleri."""
import pytest

from jarvis.permissions import Risk
from jarvis.tools.builtin import register_builtin
from jarvis.tools.registry import (Param, ToolError, ToolRegistry, ToolSpec, ToolTagFilter,
                                   parse_tool_calls, strip_tool_calls, validate_args)


async def _noop(app, **kw):
    return kw


SPEC = ToolSpec("ornek", "test", Risk.READ, _noop, {
    "ad": Param("string", required=True, max_len=5),
    "adet": Param("integer", minimum=1, maximum=3),
    "mod": Param("string", enum=["a", "b"]),
})


def test_valid_args_pass():
    assert validate_args(SPEC, {"ad": "abc", "adet": 2, "mod": "a"}) == {"ad": "abc", "adet": 2,
                                                                          "mod": "a"}


@pytest.mark.parametrize("args,msg", [
    ({}, "eksik"),
    ({"ad": "abc", "fazla": 1}, "bilinmeyen"),
    ({"ad": 5}, "string"),
    ({"ad": "abcdefgh"}, "en fazla"),
    ({"ad": "a", "adet": True}, "integer"),
    ({"ad": "a", "adet": 9}, "en fazla"),
    ({"ad": "a", "mod": "c"}, "izinli"),
    ("liste-degil", "nesne"),
])
def test_invalid_args_rejected(args, msg):
    with pytest.raises(ToolError, match=msg):
        validate_args(SPEC, args)


def test_unknown_tool_rejected():
    reg = ToolRegistry()
    register_builtin(reg)
    with pytest.raises(ToolError):
        reg.get("kabuk_calistir")


def test_no_builtin_tool_runs_shell_commands():
    reg = ToolRegistry()
    register_builtin(reg)
    names = {t.name for t in reg.all()}
    assert not any(k in n for n in names for k in ("shell", "kabuk", "cmd", "exec", "calistir"))


def test_destructive_builtin_is_critical():
    reg = ToolRegistry()
    register_builtin(reg)
    assert reg.get("veri_sil").risk == Risk.CRITICAL


def test_parse_tool_calls():
    t = 'Bakayım. <arac>{"ad": "saat_tarih", "parametreler": {}}</arac> bitti'
    calls, errs = parse_tool_calls(t)
    assert [c.name for c in calls] == ["saat_tarih"] and not errs
    assert strip_tool_calls(t) == "Bakayım.  bitti"


def test_parse_malformed_and_limit():
    t = "<arac>{bozuk}</arac>" + "".join(
        '<arac>{"ad": "saat_tarih", "parametreler": {}}</arac>' for _ in range(5))
    calls, errs = parse_tool_calls(t)
    assert len(calls) == 3
    assert any("çözümlenemeyen" in e for e in errs)


def test_stream_filter_hides_tool_blocks_split_across_chunks():
    text = 'Önce <arac>{"ad": "x", "parametreler": {}}</arac>sonra <a> etiketi kalır.'
    for size in (1, 2, 3, 5, 8, 100):
        f, out = ToolTagFilter(), []
        for i in range(0, len(text), size):
            out.append(f.feed(text[i:i + size]))
        out.append(f.flush())
        assert "".join(out) == "Önce sonra <a> etiketi kalır."


def test_stream_filter_unclosed_block_is_hidden():
    f = ToolTagFilter()
    s = f.feed('Merhaba <arac>{"ad": "gizli"') + f.flush()
    assert s == "Merhaba "
