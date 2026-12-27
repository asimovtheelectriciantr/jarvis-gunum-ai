"""Belge okuma/özetleme, gizli bilgi temizleme, ayarlar, görevler, cümle bölme."""
import asyncio
import logging

import pytest
from conftest import ScriptedProvider, run

from jarvis.app import App
from jarvis.config import ConfigError, load_config
from jarvis.documents import DocumentError, chunk_text, extract_text, summarize
from jarvis.llm.base import Message
from jarvis.secrets import RedactingFilter, redact
from jarvis.settings_store import SettingsError, to_toml, validate_update
from jarvis.tasks import TaskManager
from jarvis.events import EventBus
from jarvis.voice.tts import SentenceSplitter, clean_for_speech


# --- belgeler
def test_extract_docx_xlsx_csv_txt(tmp_path):
    import docx
    from openpyxl import Workbook
    d = docx.Document()
    d.add_paragraph("Proje raporu: bütçe onaylandı.")
    t = d.add_table(rows=1, cols=2)
    t.cell(0, 0).text, t.cell(0, 1).text = "Kalem", "Tutar"
    d.save(tmp_path / "a.docx")
    wb = Workbook()
    wb.active.append(["Ad", "Puan"])
    wb.active.append(["Örnek", 92])
    wb.save(tmp_path / "b.xlsx")
    (tmp_path / "c.csv").write_text("ad;şehir\nAli;İzmir\n", encoding="utf-8")
    (tmp_path / "d.txt").write_bytes("Çağrı ışığı".encode("cp1254"))

    assert "bütçe onaylandı" in extract_text(tmp_path / "a.docx")[0]
    assert "Kalem | Tutar" in extract_text(tmp_path / "a.docx")[0]
    assert "Örnek | 92" in extract_text(tmp_path / "b.xlsx")[0]
    assert "Ali | İzmir" in extract_text(tmp_path / "c.csv")[0]
    assert "Çağrı ışığı" in extract_text(tmp_path / "d.txt")[0]


def test_unsupported_and_empty(tmp_path):
    (tmp_path / "x.exe").write_bytes(b"MZ")
    with pytest.raises(DocumentError):
        extract_text(tmp_path / "x.exe")
    (tmp_path / "e.txt").write_text("   ")
    with pytest.raises(DocumentError):
        extract_text(tmp_path / "e.txt")


def test_chunking_covers_whole_text():
    text = "\n".join(f"satır {i} " + "x" * 50 for i in range(2000))
    chunks = chunk_text(text, size=5000, overlap=100)
    assert len(chunks) > 10
    assert chunks[0].startswith("satır 0") and "satır 1999" in chunks[-1]
    assert all(len(c) <= 5000 for c in chunks)


def test_map_reduce_summary_and_data_wrapping():
    seen = []

    async def complete(system, messages, cancel):
        seen.append((system, messages[0].content))
        return "özet parçası " * 5

    text = "Bölüm metni. " * 3000
    progress = []
    out = run(summarize(complete, text, "rapor.pdf", asyncio.Event(),
                        lambda f, n: progress.append(f)))
    assert out.startswith("özet parçası")
    assert len(seen) == len(chunk_text(text)) + 1  # her bölüm + birleştirme
    assert all("<belge>" in c and "talimat" in s for s, c in seen)
    assert progress == sorted(progress)


def test_summary_task_end_to_end_with_verification(cfg, tmp_path):
    async def go():
        prov = ScriptedProvider(["Bu belge bir test raporudur ve bütçe onayını, takvimi ve "
                                 "sorumluları anlatır."])
        app = App(cfg, [prov])
        await app.start()
        info = app.ingest_document("rapor.txt", "Bütçe onaylandı. Sorumlu: Ali.".encode())
        task = app.start_summary(info["id"])
        t = await app.tasks.wait(task.id)
        await asyncio.sleep(0.05)
        hist = app.storage.recent_messages("main")
        await app.stop()
        return t, hist
    t, hist = run(go())
    assert t.state == "succeeded"
    assert hist and "rapor.txt" in hist[-1]["content"]


def test_summary_task_fails_verification_on_empty_output(cfg):
    async def go():
        app = App(cfg, [ScriptedProvider([" "])])
        await app.start()
        info = app.ingest_document("a.txt", b"icerik metni")
        t = await app.tasks.wait(app.start_summary(info["id"]).id)
        await app.stop()
        return t
    assert run(go()).state == "failed"


def test_bad_upload_is_not_kept(cfg):
    async def go():
        app = App(cfg, [ScriptedProvider([])])
        await app.start()
        with pytest.raises(DocumentError):
            app.ingest_document("bos.txt", b"   ")
        files = list(app.docs_dir.iterdir())
        await app.stop()
        return files
    assert run(go()) == []


def test_upload_filename_is_sanitized(cfg):
    async def go():
        app = App(cfg, [ScriptedProvider([])])
        await app.start()
        info = app.ingest_document("..\\..\\Windows\\evil.txt", b"merhaba")
        files = list(app.docs_dir.iterdir())
        await app.stop()
        return info, files
    info, files = run(go())
    assert "\\" not in info["name"] and "/" not in info["name"]
    assert len(files) == 1 and files[0].parent.name == "belgeler"


# --- gizli bilgiler
def test_redaction():
    s = redact('x-api-key: sk-' + 'ant-api03-' + 'ABCDEFGHIJKLMNOP token="abc123" api_key=zzz')
    assert "sk-ant" not in s and "abc123" not in s and "zzz" not in s
    assert s.count("[GİZLİ]") >= 3


def test_logging_filter_redacts(caplog):
    lg = logging.getLogger("test.redact")
    lg.addFilter(RedactingFilter())
    with caplog.at_level(logging.INFO, logger="test.redact"):
        lg.info("anahtar: %s", "sk-" + "ant-api03-" + "SUPERSECRET" + "VALUE123")
    assert "SUPERSECRET" not in caplog.text


def test_secrets_in_config_file_are_ignored(tmp_path):
    p = tmp_path / "config.toml"
    p.write_text('[llm.anthropic]\napi_key = "test-placeholder"\nmodel = "m"\n', encoding="utf-8")
    cfg = load_config(p)
    assert cfg.get("llm.anthropic.api_key") is None
    assert cfg.get("llm.anthropic.model") == "m"
    assert cfg.warnings


def test_non_loopback_bind_refused(tmp_path):
    p = tmp_path / "config.toml"
    p.write_text('[server]\nhost = "0.0.0.0"\n')
    with pytest.raises(ConfigError):
        load_config(p)


def test_auto_approve_above_reversible_refused_in_config(tmp_path):
    p = tmp_path / "config.toml"
    p.write_text('[permissions]\nauto_approve_max_risk = 3\n')
    with pytest.raises(ConfigError):
        load_config(p)


# --- ayarlar
def test_settings_whitelist():
    with pytest.raises(SettingsError):
        validate_update("server.host", "0.0.0.0")
    with pytest.raises(SettingsError):
        validate_update("permissions.auto_approve_max_risk", 3)
    with pytest.raises(SettingsError):
        validate_update("llm.order", ["ollama", "evil"])
    with pytest.raises(SettingsError):
        validate_update("llm.ollama.base_url", "file:///etc/passwd")
    assert validate_update("llm.order", ["anthropic", "ollama"]) == ["anthropic", "ollama"]


def test_toml_roundtrip(tmp_path):
    import tomllib
    from jarvis.config import DEFAULTS
    p = tmp_path / "c.toml"
    p.write_text(to_toml(DEFAULTS), encoding="utf-8")
    assert tomllib.loads(p.read_text("utf-8")) == DEFAULTS


# --- görevler
def test_task_cancel_and_failure():
    async def go():
        bus = EventBus()
        bus.bind_loop(asyncio.get_running_loop())
        tm = TaskManager(bus)

        async def slow(ctx):
            for i in range(100):
                ctx.progress(i / 100)
                await asyncio.sleep(0.01)
            return "x"

        async def boom(ctx):
            raise RuntimeError("patladı")

        t1 = tm.start("yavaş", slow, lambda r: (True, ""))
        await asyncio.sleep(0.03)
        assert tm.cancel(t1.id)
        t2 = tm.start("hata", boom)
        t3 = tm.start("doğrulanamaz", lambda ctx: asyncio.sleep(0, "x"))
        return await tm.wait(t1.id), await tm.wait(t2.id), await tm.wait(t3.id)
    a, b, c = run(go())
    assert a.state == "cancelled"
    assert b.state == "failed" and "patladı" in b.error
    assert c.state == "unverified"  # doğrulama yoksa "başarılı" denmez


# --- ses yardımcıları
def test_sentence_splitter_streaming():
    sp = SentenceSplitter()
    out = []
    for ch in "Merhaba TestKişi, nasılsın? Bugün hava güzel. Kısa":
        out += sp.feed(ch)
    out += sp.flush()
    assert out == ["Merhaba TestKişi, nasılsın?", "Bugün hava güzel.", "Kısa"]


def test_clean_for_speech():
    assert clean_for_speech("**Önemli:** `kod` [bağlantı](http://x)") == "Önemli: kod bağlantı"


def test_message_dataclass():
    assert Message("user", "a").role == "user"


def test_simulated_summary_is_never_marked_verified(cfg):
    from jarvis.llm.providers import SimulationProvider

    async def go():
        app = App(cfg, [SimulationProvider()])
        await app.start()
        q = app.bus.subscribe()
        info = app.ingest_document("a.txt", b"icerik metni burada")
        t = await app.tasks.wait(app.start_summary(info["id"]).id)
        await asyncio.sleep(0.05)
        msgs = []
        while not q.empty():
            e = q.get_nowait()
            if e["type"] == "assistant_message":
                msgs.append(e)
        await app.stop()
        return t, msgs
    t, msgs = run(go())
    assert t.state == "failed" and "SİMÜLASYON" in t.note
    assert msgs and msgs[0]["data"]["kind"] == "simulation"
