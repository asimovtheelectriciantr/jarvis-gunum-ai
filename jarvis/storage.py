"""SQLite tabanlı yerel depolama: konuşma geçmişi, belgeler ve işlem kaydı."""
from __future__ import annotations

from contextlib import contextmanager
import json
import sqlite3
import threading
import time
import uuid
from pathlib import Path

from .secrets import redact

SCHEMA = """
CREATE TABLE IF NOT EXISTS agenda (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL, anchor TEXT NOT NULL, rhythm TEXT NOT NULL,
    due TEXT, pending TEXT, state TEXT NOT NULL DEFAULT 'active',
    checklist TEXT NOT NULL, checked TEXT NOT NULL DEFAULT '[]',
    revision INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS agenda_alerts (
    id INTEGER PRIMARY KEY AUTOINCREMENT, created TEXT NOT NULL, rid INTEGER,
    label TEXT NOT NULL, detail TEXT NOT NULL, seen INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS bulletin (
    key TEXT PRIMARY KEY, payload TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    conv_id TEXT NOT NULL,
    role TEXT NOT NULL,
    content TEXT NOT NULL,
    kind TEXT NOT NULL DEFAULT 'real',
    ts REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_messages_conv ON messages(conv_id, id);
CREATE TABLE IF NOT EXISTS documents (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    path TEXT NOT NULL,
    chars INTEGER NOT NULL,
    ts REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS memories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    category TEXT NOT NULL,
    text TEXT NOT NULL,
    source TEXT NOT NULL,
    pinned INTEGER NOT NULL DEFAULT 0,
    deleted INTEGER NOT NULL DEFAULT 0,
    created REAL NOT NULL,
    updated REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS entities (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL,
    data TEXT NOT NULL,
    created REAL NOT NULL,
    updated REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_entities_kind ON entities(kind);
CREATE TABLE IF NOT EXISTS devices (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    person TEXT NOT NULL,
    role TEXT NOT NULL,
    token_hash TEXT NOT NULL,
    created REAL NOT NULL,
    last_seen REAL,
    revoked INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS locations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    device_id TEXT NOT NULL,
    person TEXT NOT NULL,
    lat REAL NOT NULL,
    lon REAL NOT NULL,
    accuracy REAL,
    ts REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_locations_dev ON locations(device_id, ts);
CREATE TABLE IF NOT EXISTS deliveries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts REAL NOT NULL,
    channel TEXT NOT NULL,
    target TEXT NOT NULL,
    summary TEXT NOT NULL,
    outcome TEXT NOT NULL,
    attempts INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS camera_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts REAL NOT NULL,
    camera_id INTEGER NOT NULL,
    camera TEXT NOT NULL,
    kind TEXT NOT NULL,
    text TEXT NOT NULL,
    confidence REAL,
    clip TEXT,
    snapshot TEXT,
    false_alarm INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS library_sources (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL,
    label TEXT NOT NULL,
    location TEXT NOT NULL,
    docs INTEGER NOT NULL DEFAULT 0,
    indexed_at REAL,
    created REAL NOT NULL
);
CREATE VIRTUAL TABLE IF NOT EXISTS library_fts USING fts5(
    title, body, source_id UNINDEXED, path UNINDEXED, tokenize='unicode61'
);
CREATE TABLE IF NOT EXISTS audit (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts REAL NOT NULL,
    actor TEXT NOT NULL,
    action TEXT NOT NULL,
    detail TEXT NOT NULL,
    outcome TEXT NOT NULL
);
"""


class Storage:
    def __init__(self, db_path: Path):
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self.path = db_path
        self._lock = threading.Lock()
        self._db = sqlite3.connect(str(db_path), check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.executescript(SCHEMA)
        self._db.commit()

    def close(self) -> None:
        with self._lock:
            self._db.close()

    @contextmanager
    def transaction(self):
        """Kısa, işlemci içi adımlar. Kilit tutulurken ağ veya await yok."""
        with self._lock, self._db:
            self._db.execute("BEGIN IMMEDIATE")
            yield self._db

    # --- genel yardımcılar (modüller için)
    def execute(self, sql: str, params: tuple = ()) -> int:
        with self._lock, self._db:
            cur = self._db.execute(sql, params)
            if sql.lstrip().upper().startswith(("INSERT ", "REPLACE ")):
                return cur.lastrowid
            return cur.rowcount

    def query(self, sql: str, params: tuple = ()) -> list[dict]:
        with self._lock:
            return [dict(r) for r in self._db.execute(sql, params).fetchall()]

    # --- mesajlar
    def add_message(self, conv_id: str, role: str, content: str, kind: str = "real") -> int:
        with self._lock:
            cur = self._db.execute(
                "INSERT INTO messages(conv_id, role, content, kind, ts) VALUES (?,?,?,?,?)",
                (conv_id, role, content, kind, time.time()))
            self._db.commit()
            return cur.lastrowid

    def recent_messages(self, conv_id: str, limit: int = 24) -> list[dict]:
        with self._lock:
            rows = self._db.execute(
                "SELECT role, content, kind, ts FROM messages WHERE conv_id=? "
                "ORDER BY id DESC LIMIT ?", (conv_id, limit)).fetchall()
        return [dict(r) for r in reversed(rows)]

    # --- belgeler
    def add_document(self, name: str, path: str, chars: int) -> str:
        doc_id = uuid.uuid4().hex[:12]
        with self._lock:
            self._db.execute("INSERT INTO documents(id,name,path,chars,ts) VALUES (?,?,?,?,?)",
                             (doc_id, name, path, chars, time.time()))
            self._db.commit()
        return doc_id

    def get_document(self, doc_id: str) -> dict | None:
        with self._lock:
            r = self._db.execute("SELECT * FROM documents WHERE id=?", (doc_id,)).fetchone()
        return dict(r) if r else None

    def list_documents(self) -> list[dict]:
        with self._lock:
            rows = self._db.execute(
                "SELECT id,name,chars,ts FROM documents ORDER BY ts DESC LIMIT 50").fetchall()
        return [dict(r) for r in rows]

    # --- işlem kaydı
    def audit(self, actor: str, action: str, detail: dict | str, outcome: str) -> None:
        d = detail if isinstance(detail, str) else json.dumps(detail, ensure_ascii=False)
        with self._lock:
            self._db.execute("INSERT INTO audit(ts,actor,action,detail,outcome) VALUES (?,?,?,?,?)",
                             (time.time(), actor, action, redact(d)[:2000], outcome))
            self._db.commit()

    def list_audit(self, limit: int = 200) -> list[dict]:
        with self._lock:
            rows = self._db.execute("SELECT * FROM audit ORDER BY id DESC LIMIT ?",
                                    (limit,)).fetchall()
        return [dict(r) for r in rows]

    # --- silme
    def wipe(self, scope: str) -> dict:
        """scope: history | documents | audit | memory | locations | camera | all"""
        counts = {}
        with self._lock:
            if scope == "all":
                counts["agenda"] = self._db.execute("DELETE FROM agenda").rowcount
                self._db.execute("DELETE FROM agenda_alerts")
                self._db.execute("DELETE FROM bulletin")
            if scope in ("history", "all"):
                counts["messages"] = self._db.execute("DELETE FROM messages").rowcount
            if scope in ("documents", "all"):
                paths = [r[0] for r in self._db.execute("SELECT path FROM documents")]
                counts["documents"] = self._db.execute("DELETE FROM documents").rowcount
                for p in paths:
                    try:
                        Path(p).unlink(missing_ok=True)
                    except OSError:
                        pass
            if scope in ("memory", "all"):
                counts["memories"] = self._db.execute("DELETE FROM memories").rowcount
            if scope in ("locations", "all"):
                counts["locations"] = self._db.execute("DELETE FROM locations").rowcount
            if scope in ("camera", "all"):
                counts["camera_events"] = self._db.execute("DELETE FROM camera_events").rowcount
            if scope in ("library", "all"):
                self._db.execute("DELETE FROM library_fts")
                counts["library"] = self._db.execute("DELETE FROM library_sources").rowcount
            if scope in ("audit", "all"):
                counts["audit"] = self._db.execute("DELETE FROM audit").rowcount
            self._db.commit()
            self._db.execute("VACUUM")
        return counts
