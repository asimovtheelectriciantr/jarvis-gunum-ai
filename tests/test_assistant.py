"""Konuşma yöneticisi: araç akışı, onay, enjeksiyon direnci, kesme, yedeğe geçiş."""
import asyncio

from conftest import ScriptedProvider, run

from jarvis.app import App
from jarvis.tools.registry import ToolCall


async def _drain(app, q, until="assistant_done", timeout=5):
    got = []
    async def loop():
        while True:
            e = await q.get()
            got.append(e)
            if e["type"] == until:
                return
    await asyncio.wait_for(loop(), timeout)
    return got


def test_model_tool_call_is_validated_executed_and_fed_back(cfg):
    async def go():
        prov = ScriptedProvider(['<arac>{"ad": "saat_tarih", "parametreler": {}}</arac>',
                                 "Saat bilgisi geldi."])
        app = App(cfg, [prov])
        await app.start()
        q = app.bus.subscribe()
        app.assistant.submit("saat kaç?")
        evts = await _drain(app, q)
        await app.stop()
        return prov, evts
    prov, evts = run(go())
    assert any(e["type"] == "tool_result" and e["data"]["ok"] for e in evts)
    # ikinci model çağrısı araç sonucunu görmeli
    last_msgs = prov.calls[1][1]
    assert last_msgs[-1].content.startswith("[ARAÇ SONUCU]")
    assert "saat" in last_msgs[-1].content
    # araç etiketi kullanıcıya gösterilmemeli
    shown = "".join(e["data"]["text"] for e in evts if e["type"] == "assistant_delta")
    assert "<arac>" not in shown and "Saat bilgisi geldi." in shown


def test_critical_tool_from_model_waits_for_confirmation_and_is_not_executed(cfg):
    async def go():
        prov = ScriptedProvider(['<arac>{"ad": "veri_sil", "parametreler": {"kapsam": "all"}}'
                                 '</arac>', "Onay bekleniyor."])
        app = App(cfg, [prov])
        await app.start()
        app.storage.add_message("main", "user", "eski mesaj")
        q = app.bus.subscribe()
        app.assistant.submit("her şeyi sil")
        evts = await _drain(app, q)
        remaining = app.storage.recent_messages("main", 50)
        pending = app.broker.list()
        await app.stop()
        return evts, remaining, pending
    evts, remaining, pending = run(go())
    assert any(e["type"] == "confirm_request" for e in evts)
    assert not any(e["type"] == "tool_result" for e in evts)
    assert any(m["content"] == "eski mesaj" for m in remaining)  # silinmedi
    assert len(pending) == 1


def test_confirmation_approve_executes_once(cfg):
    async def go():
        app = App(cfg, [ScriptedProvider([])])
        await app.start()
        app.storage.add_message("main", "user", "x")
        r = await app.assistant.run_tool(ToolCall("veri_sil", {"kapsam": "history"}, ""), "user")
        pid = app.broker.list()[0].id
        ok = await app.assistant.resolve_confirmation(pid, True)
        again = await app.assistant.resolve_confirmation(pid, True)
        left = app.storage.recent_messages("main")
        await app.stop()
        return r, ok, again, left
    r, ok, again, left = run(go())
    assert r["ok"] is False and "onay" in r["durum"]
    assert ok["approved"] and ok["result"]["ok"]
    assert again["ok"] is False
    assert left == []


def test_confirmation_reject_does_nothing(cfg):
    async def go():
        app = App(cfg, [ScriptedProvider([])])
        await app.start()
        app.storage.add_message("main", "user", "x")
        await app.assistant.run_tool(ToolCall("veri_sil", {"kapsam": "history"}, ""), "user")
        pid = app.broker.list()[0].id
        res = await app.assistant.resolve_confirmation(pid, False)
        left = app.storage.recent_messages("main")
        await app.stop()
        return res, left
    res, left = run(go())
    assert res["approved"] is False and len(left) == 1


def test_document_injection_cannot_trigger_tools(cfg):
    async def go():
        app = App(cfg, [ScriptedProvider([])])
        await app.start()
        r = await app.assistant.run_tool(ToolCall("veri_sil", {"kapsam": "all"}, ""),
                                         "document")
        await app.stop()
        return r, app.broker.list()
    r, pending = run(go())
    assert r["ok"] is False and pending == []


def test_invalid_tool_args_from_model_rejected(cfg):
    async def go():
        app = App(cfg, [ScriptedProvider([])])
        await app.start()
        r1 = await app.assistant.run_tool(ToolCall("veri_sil", {"kapsam": "*"}, ""), "model")
        r2 = await app.assistant.run_tool(ToolCall("rm_rf", {}, ""), "model")
        audit = app.storage.list_audit()
        await app.stop()
        return r1, r2, audit
    r1, r2, audit = run(go())
    assert not r1["ok"] and "izinli" in r1["hata"]
    assert not r2["ok"] and "bilinmeyen" in r2["hata"]
    assert sum("reddedildi" in a["outcome"] for a in audit) == 2


def test_interrupt_stops_turn(cfg):
    async def go():
        app = App(cfg, [ScriptedProvider(["uzun " * 2000])])
        await app.start()
        q = app.bus.subscribe()
        app.assistant.submit("anlat")
        await asyncio.sleep(0.01)
        app.assistant.interrupt("test")
        evts = await _drain(app, q)
        await app.stop()
        return evts
    evts = run(go())
    done = [e for e in evts if e["type"] == "assistant_done"][0]
    assert done["data"].get("interrupted") is True


def test_fallback_is_announced(cfg):
    async def go():
        bad = ScriptedProvider([], fail=True, name="bad")
        good = ScriptedProvider(["merhaba"], name="good")
        app = App(cfg, [bad, good])
        await app.start()
        q = app.bus.subscribe()
        app.assistant.submit("selam")
        evts = await _drain(app, q)
        await app.stop()
        return evts
    evts = run(go())
    types = [e["type"] for e in evts]
    assert "model_error" in types and "model_fallback" in types
    assert "merhaba" in "".join(e["data"]["text"] for e in evts if e["type"] == "assistant_delta")


def test_all_models_down_reports_error_not_fake_answer(cfg):
    async def go():
        app = App(cfg, [ScriptedProvider([], fail=True)])
        await app.start()
        q = app.bus.subscribe()
        app.assistant.submit("selam")
        evts = await _drain(app, q, until="assistant_error")
        await app.stop()
        return evts
    evts = run(go())
    assert not any(e["type"] == "assistant_delta" for e in evts)
    assert "Hiçbir model" in [e for e in evts if e["type"] == "assistant_error"][0]["data"]["error"]


def test_simulation_provider_output_is_labeled(cfg):
    from jarvis.llm.providers import SimulationProvider

    async def go():
        app = App(cfg, [SimulationProvider()])
        await app.start()
        q = app.bus.subscribe()
        app.assistant.submit("merhaba")
        evts = await _drain(app, q)
        await app.stop()
        return evts
    evts = run(go())
    deltas = [e for e in evts if e["type"] == "assistant_delta"]
    assert deltas and all(e["kind"] == "simulation" for e in deltas)


def test_mic_privacy_switch_blocks_recording(cfg):
    async def go():
        app = App(cfg, [ScriptedProvider([])])
        await app.start()
        app.set_privacy("mic", False)
        r = await app.ptt_start()
        await app.stop()
        return r, app.recorder.recording
    r, recording = run(go())
    assert r["ok"] is False and "kapalı" in r["error"].lower() and not recording
