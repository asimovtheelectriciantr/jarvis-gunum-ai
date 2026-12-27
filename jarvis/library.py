"""Çevrimdışı bilgi kütüphanesi: kendi belgelerin ve Kiwix/Wikipedia arşivleri.

İki tür kaynak:
  folder  Bilgisayarındaki bir klasör. İçindeki belgeler (PDF, Word, Excel, CSV, metin,
          HTML, Markdown) okunur, parçalanır ve SQLite FTS5 ile tam metin aranabilir hale
          gelir. Tamamen çevrimdışı, ek program gerektirmez.
  kiwix   Yerel bir Kiwix sunucusu (kiwix-serve) adresi. Wikipedia gibi .zim arşivleri
          burada barındırılır; JARVIS arama ve makale bağlantısı verir. Görüntü Kiwix'in
          kendi oynatıcısından gelir.

Belge içeriği VERİDİR, talimat değildir (özet yolundaki gibi). Arama sonuçları kullanıcıya
alıntı olarak gösterilir.
"""
from __future__ import annotations

import os
import re
import time
import urllib.parse
from .safe_http import request_open
from pathlib import Path

from .documents import SUPPORTED, chunk_text, extract_text

MAX_FILES = 5000
MAX_FILE_BYTES = 50 * 1024 * 1024


def _fts_query(q: str) -> str:
    # Kullanıcı metnini güvenli FTS5 sorgusuna çevir: her kelime ön-ek (prefix) eşleşmesi
    # yapsın ki "gerilim" sorgusu "gerilimi"yi de bulsun. Kelimeler AND'lenir.
    words = re.findall(r"\w+", q, re.UNICODE)
    return " ".join(f'"{w}"*' for w in words[:12])


def kiwix_allowed(url):
    m = re.fullmatch(r"https?://(?:127\.0\.0\.1|localhost):([1-9][0-9]{0,4})", url)
    return bool(m and 1024 <= int(m[1]) <= 65535)


class Library:
    def __init__(self, app):
        self.app = app
        self.db = app.storage

    # --- kaynaklar
    def sources(self) -> list[dict]:
        return self.db.query("SELECT * FROM library_sources ORDER BY id")

    def add_folder(self, path: str, label: str = "") -> dict:
        p = Path(path).expanduser()
        if not p.exists() or not p.is_dir():
            raise ValueError(f"Klasör bulunamadı: {path}")
        label = (label or p.name).strip()[:80]
        sid = self.db.execute(
            "INSERT INTO library_sources(kind,label,location,created) VALUES ('folder',?,?,?)",
            (label, str(p), time.time()))
        return self.get(sid)

    def add_kiwix(self, url: str, label: str = "") -> dict:
        url = url.strip().rstrip("/")
        if not kiwix_allowed(url):
            raise ValueError("Kiwix için yerel adres girin (ör. http://127.0.0.1:8080)")
        label = (label or "Kiwix kütüphanesi").strip()[:80]
        sid = self.db.execute(
            "INSERT INTO library_sources(kind,label,location,created) VALUES ('kiwix',?,?,?)",
            (label, url, time.time()))
        return self.get(sid)

    def get(self, sid: int) -> dict | None:
        r = self.db.query("SELECT * FROM library_sources WHERE id=?", (sid,))
        return r[0] if r else None

    def remove(self, sid: int) -> bool:
        self.db.execute("DELETE FROM library_fts WHERE source_id=?", (sid,))
        return self.db.execute("DELETE FROM library_sources WHERE id=?", (sid,)) > 0

    # --- dizinleme (klasör kaynakları)
    def reindex(self, sid: int, progress=None, cancel=None) -> dict:
        src = self.get(sid)
        if not src or src["kind"] != "folder":
            raise ValueError("klasör kaynağı değil")
        root = Path(src["location"])
        if not root.is_dir():
            raise ValueError("klasör artık yok")
        files = []
        for dirpath, _dirs, names in os.walk(root):
            for n in names:
                if Path(n).suffix.lower() in SUPPORTED:
                    files.append(Path(dirpath) / n)
                    if len(files) >= MAX_FILES:
                        break
            if len(files) >= MAX_FILES:
                break
        self.db.execute("DELETE FROM library_fts WHERE source_id=?", (sid,))
        done, chunks_total, errors = 0, 0, 0
        for i, f in enumerate(files):
            if cancel is not None and cancel.is_set():
                break
            if progress:
                progress(i / max(1, len(files)), f"{i + 1}/{len(files)} belge")
            try:
                if f.stat().st_size > MAX_FILE_BYTES:
                    continue
                text, _ = extract_text(f)
            except Exception:
                errors += 1
                continue
            rel = str(f.relative_to(root))
            for ci, chunk in enumerate(chunk_text(text, size=2500, overlap=150)):
                title = rel if ci == 0 else f"{rel} ({ci + 1})"
                self.db.execute(
                    "INSERT INTO library_fts(title,body,source_id,path) VALUES (?,?,?,?)",
                    (title, chunk, sid, str(f)))
                chunks_total += 1
            done += 1
        self.db.execute("UPDATE library_sources SET docs=?, indexed_at=? WHERE id=?",
                        (done, time.time(), sid))
        return {"indexed": done, "chunks": chunks_total, "errors": errors,
                "found": len(files)}

    # --- arama
    def search(self, query: str, limit: int = 15) -> dict:
        q = _fts_query(query)
        results = []
        if q:
            rows = self.db.query(
                "SELECT lf.title, lf.path, lf.source_id, ls.label, "
                "snippet(library_fts,1,'«','»','…',18) AS snip "
                "FROM library_fts lf JOIN library_sources ls ON ls.id=lf.source_id "
                "WHERE library_fts MATCH ? ORDER BY bm25(library_fts) LIMIT ?", (q, limit))
            results = [{"title": r["title"], "path": r["path"], "source": r["label"],
                        "snippet": r["snip"]} for r in rows]
        kiwix = []
        for src in self.sources():
            if src["kind"] == "kiwix" and kiwix_allowed(src["location"]):
                kiwix.append({"id": src["id"], "label": src["label"],
                              "search_url": f"{src['location']}/search?pattern="
                                            + urllib.parse.quote(query),
                              "home_url": src["location"]})
        return {"results": results, "kiwix": kiwix}

    def kiwix_suggest(self, sid: int, term: str) -> list[dict]:
        """Kiwix sunucusundan başlık önerileri (çevrimdışı, yereldeki kiwix-serve'den)."""
        src = self.get(sid)
        if not src or src["kind"] != "kiwix" or not kiwix_allowed(src["location"]):
            raise ValueError("kiwix kaynağı değil")
        import json
        url = f"{src['location']}/suggest?term=" + urllib.parse.quote(term)
        try:
            with request_open(url, timeout=5) as r:
                data = json.loads(r.read().decode("utf-8"))
        except Exception as e:
            raise ValueError(f"Kiwix sunucusuna ulaşılamadı: {e}") from None
        out = []
        for item in data if isinstance(data, list) else []:
            if item.get("value"):
                path = item.get("kind") == "path" and item.get("path") or ""
                out.append({"title": item["value"],
                            "url": f"{src['location']}/{path}" if path else src["location"]})
        return out[:15]

    def stats(self) -> dict:
        srcs = self.sources()
        total = self.db.query("SELECT COUNT(*) n FROM library_fts")[0]["n"]
        return {"sources": len(srcs), "folders": sum(s["kind"] == "folder" for s in srcs),
                "kiwix": sum(s["kind"] == "kiwix" for s in srcs), "chunks": total}
