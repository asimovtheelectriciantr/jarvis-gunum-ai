"""Kalıcı, düzenlenebilir hafıza.

Kullanıcının tercihleri, projeleri ve kendisinin söylediği kalıcı bilgiler. Arayüzden
eklenip düzenlenebilir ve silinebilir. Model yalnızca kullanıcının konuşmasından kayıt
önerebilir; belge/web/kamera içeriği hafızaya yazamaz (yetki politikası, origin=document).
"""
from __future__ import annotations

import time

from .storage import Storage

CATEGORIES = ("tercih", "proje", "kisi", "rutin", "genel")
MAX_TEXT = 500


class MemoryError_(ValueError):
    pass


def _fold(s: str) -> str:
    return s.replace("I", "ı").replace("İ", "i").lower()


class MemoryStore:
    def __init__(self, storage: Storage):
        self.db = storage

    def add(self, text: str, category: str = "genel", source: str = "user",
            pinned: bool = False) -> dict:
        text = " ".join(str(text).split())
        if not text:
            raise MemoryError_("boş hafıza kaydı")
        if len(text) > MAX_TEXT:
            raise MemoryError_(f"en fazla {MAX_TEXT} karakter")
        if category not in CATEGORIES:
            raise MemoryError_(f"kategori: {CATEGORIES}")
        # birebir aynısı varsa tekrar ekleme
        for m in self.list():
            if _fold(m["text"]) == _fold(text):
                return m
        now = time.time()
        mid = self.db.execute(
            "INSERT INTO memories(category,text,source,pinned,created,updated) "
            "VALUES (?,?,?,?,?,?)", (category, text, source, int(pinned), now, now))
        return self.get(mid)

    def get(self, mid: int) -> dict | None:
        r = self.db.query("SELECT * FROM memories WHERE id=?", (mid,))
        return r[0] if r else None

    def update(self, mid: int, text: str | None = None, category: str | None = None,
               pinned: bool | None = None) -> dict:
        m = self.get(mid)
        if not m or m["deleted"]:
            raise MemoryError_("kayıt bulunamadı")
        text = m["text"] if text is None else " ".join(str(text).split())
        category = m["category"] if category is None else category
        if not text or len(text) > MAX_TEXT or category not in CATEGORIES:
            raise MemoryError_("geçersiz değer")
        pin = m["pinned"] if pinned is None else int(bool(pinned))
        self.db.execute("UPDATE memories SET text=?, category=?, pinned=?, updated=? WHERE id=?",
                        (text, category, pin, time.time(), mid))
        return self.get(mid)

    def forget(self, mid: int) -> bool:
        """Geri alınabilir silme (çöp kutusu)."""
        return self.db.execute("UPDATE memories SET deleted=1, updated=? WHERE id=? AND "
                               "deleted=0", (time.time(), mid)) > 0

    def restore(self, mid: int) -> bool:
        return self.db.execute("UPDATE memories SET deleted=0 WHERE id=? AND deleted=1",
                               (mid,)) > 0

    def purge(self, mid: int) -> bool:
        return self.db.execute("DELETE FROM memories WHERE id=?", (mid,)) > 0

    def list(self, include_deleted: bool = False) -> list[dict]:
        q = "SELECT * FROM memories" + ("" if include_deleted else " WHERE deleted=0")
        return self.db.query(q + " ORDER BY pinned DESC, updated DESC")

    def search(self, query: str, limit: int = 10) -> list[dict]:
        words = [w for w in _fold(query).split() if len(w) > 1]
        scored = []
        for m in self.list():
            t = _fold(m["text"] + " " + m["category"])
            score = sum(w in t for w in words)
            if score:
                scored.append((score, m))
        scored.sort(key=lambda x: (-x[0], -x[1]["updated"]))
        return [m for _, m in scored[:limit]]

    def prompt_block(self, limit: int = 40) -> str:
        items = self.list()[:limit]
        if not items:
            return "(henüz kayıt yok)"
        return "\n".join(f"- [#{m['id']} {m['category']}] {m['text']}" for m in items)
