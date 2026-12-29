"""SQLite + FTS5 persistent storage and user settings for PanoKasa."""

from __future__ import annotations

from contextlib import contextmanager
import hashlib
import json
import os
import sqlite3
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Iterator

DEFAULT_SETTINGS: dict[str, Any] = {
    "hotkey": "Alt+S",
    "hide_sensitive": True,
    "ignore_sensitive": False,
    "enable_ocr": True,
    "auto_paste": True,
    "max_items": 500,
    "autostart": False,
    "show_intro": True,
}


def default_data_dir() -> Path:
    """Resolve safe persistent data directory for frozen .exe and source runs."""
    if getattr(sys, "frozen", False):
        base = Path(os.environ.get("LOCALAPPDATA") or tempfile.gettempdir()) / "PanoKasa"
    else:
        base = Path(__file__).resolve().parent.parent / "data"
    base.mkdir(parents=True, exist_ok=True)
    return base


class Storage:
    """Thread-safe SQLite FTS5 clipboard vault + JSON settings."""

    def __init__(self, data_dir: Path | None = None) -> None:
        self.data_dir = Path(data_dir) if data_dir else default_data_dir()
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.images_dir = self.data_dir / "images"
        self.images_dir.mkdir(parents=True, exist_ok=True)
        self.db_path = self.data_dir / "panokasa.db"
        self.settings_path = self.data_dir / "settings.json"
        self._lock = threading.Lock()
        self._init_db()
        self._seed_if_empty()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
        finally:
            conn.close()

    def _init_db(self) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS clips (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    digest TEXT UNIQUE NOT NULL,
                    kind TEXT NOT NULL,
                    lang TEXT NOT NULL DEFAULT '',
                    source_app TEXT NOT NULL DEFAULT '',
                    content TEXT NOT NULL DEFAULT '',
                    preview TEXT NOT NULL DEFAULT '',
                    image_file TEXT NOT NULL DEFAULT '',
                    ocr_text TEXT NOT NULL DEFAULT '',
                    meta TEXT NOT NULL DEFAULT '',
                    is_pinned INTEGER NOT NULL DEFAULT 0,
                    is_sensitive INTEGER NOT NULL DEFAULT 0,
                    copy_count INTEGER NOT NULL DEFAULT 1,
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE VIRTUAL TABLE IF NOT EXISTS clips_fts
                USING fts5(content, preview, ocr_text, source_app, meta, kind, content='clips', content_rowid='id')
                """
            )
            conn.execute(
                """
                CREATE TRIGGER IF NOT EXISTS clips_ai AFTER INSERT ON clips BEGIN
                    INSERT INTO clips_fts(rowid, content, preview, ocr_text, source_app, meta, kind)
                    VALUES (new.id, new.content, new.preview, new.ocr_text, new.source_app, new.meta, new.kind);
                END;
                """
            )
            conn.execute(
                """
                CREATE TRIGGER IF NOT EXISTS clips_ad AFTER DELETE ON clips BEGIN
                    INSERT INTO clips_fts(clips_fts, rowid, content, preview, ocr_text, source_app, meta, kind)
                    VALUES ('delete', old.id, old.content, old.preview, old.ocr_text, old.source_app, old.meta, old.kind);
                END;
                """
            )
            conn.execute(
                """
                CREATE TRIGGER IF NOT EXISTS clips_au AFTER UPDATE ON clips BEGIN
                    INSERT INTO clips_fts(clips_fts, rowid, content, preview, ocr_text, source_app, meta, kind)
                    VALUES ('delete', old.id, old.content, old.preview, old.ocr_text, old.source_app, old.meta, old.kind);
                    INSERT INTO clips_fts(rowid, content, preview, ocr_text, source_app, meta, kind)
                    VALUES (new.id, new.content, new.preview, new.ocr_text, new.source_app, new.meta, new.kind);
                END;
                """
            )
            conn.commit()

    def _seed_if_empty(self) -> None:
        if os.environ.get("PANOKASA_NO_SEED") == "1":
            return
        with self._lock, self._connect() as conn:
            cnt = conn.execute("SELECT COUNT(*) FROM clips").fetchone()[0]
            if cnt > 0:
                return
        starters = [
            {
                "kind": "code",
                "lang": "python",
                "source_app": "PanoKasa",
                "content": "from fastapi import FastAPI\napp = FastAPI(title='PanoKasa Ready')\n@app.get('/health')\ndef health():\n    return {'status': 'ok'}",
                "preview": "from fastapi import FastAPI\napp = FastAPI(title='PanoKasa Ready')",
                "meta": "PYTHON",
                "is_pinned": 1,
            },
            {
                "kind": "color",
                "lang": "css-color",
                "source_app": "PanoKasa",
                "content": "#38BDF8",
                "preview": "#38BDF8",
                "meta": "#38BDF8",
                "is_pinned": 0,
            },
            {
                "kind": "url",
                "lang": "url",
                "source_app": "PanoKasa",
                "content": "https://ardakaya.tr",
                "preview": "https://ardakaya.tr",
                "meta": "ardakaya.tr",
                "is_pinned": 0,
            },
            {
                "kind": "text",
                "lang": "plain",
                "source_app": "PanoKasa",
                "content": "Alt+S ile her yerden aç, Enter ile önceki pencerene doğrudan yapıştır.",
                "preview": "Alt+S ile her yerden aç, Enter ile doğrudan yapıştır.",
                "meta": "70 krk",
                "is_pinned": 0,
            },
        ]
        for s in starters:
            self.add_clip(
                kind=s["kind"],
                lang=s["lang"],
                source_app=s["source_app"],
                content=s["content"],
                preview=s["preview"],
                meta=s["meta"],
                is_pinned=s["is_pinned"],
            )

    def get_settings(self) -> dict[str, Any]:
        with self._lock:
            data = dict(DEFAULT_SETTINGS)
            if self.settings_path.is_file():
                try:
                    loaded = json.loads(self.settings_path.read_text(encoding="utf-8"))
                    if isinstance(loaded, dict):
                        data.update(loaded)
                except Exception:
                    pass
            return data

    def save_settings(self, updates: dict[str, Any]) -> dict[str, Any]:
        current = self.get_settings()
        for k, v in updates.items():
            if k in DEFAULT_SETTINGS:
                current[k] = v
        with self._lock:
            self.settings_path.write_text(json.dumps(current, ensure_ascii=False, indent=2), encoding="utf-8")
        return current

    @staticmethod
    def compute_digest(kind: str, content: str, raw_bytes: bytes | None = None) -> str:
        h = hashlib.blake2b(digest_size=16)
        h.update(kind.encode("utf-8"))
        if raw_bytes is not None:
            h.update(raw_bytes)
        else:
            h.update(content.encode("utf-8", errors="ignore"))
        return h.hexdigest()

    def add_clip(
        self,
        *,
        kind: str,
        lang: str = "",
        source_app: str = "",
        content: str = "",
        preview: str = "",
        image_file: str = "",
        ocr_text: str = "",
        meta: str = "",
        is_pinned: int = 0,
        is_sensitive: int = 0,
        raw_bytes: bytes | None = None,
    ) -> int:
        now = time.time()
        digest = self.compute_digest("image" if kind == "image" else "text", content, raw_bytes=raw_bytes)
        with self._lock, self._connect() as conn:
            existing = conn.execute("SELECT id, copy_count FROM clips WHERE digest = ?", (digest,)).fetchone()
            if existing:
                clip_id = int(existing["id"])
                conn.execute(
                    "UPDATE clips SET copy_count = copy_count + 1, updated_at = ?, source_app = COALESCE(NULLIF(?, ''), source_app) WHERE id = ?",
                    (now, source_app, clip_id),
                )
                conn.commit()
                return clip_id

            cur = conn.execute(
                """
                INSERT INTO clips (digest, kind, lang, source_app, content, preview, image_file, ocr_text, meta, is_pinned, is_sensitive, copy_count, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?)
                """,
                (digest, kind, lang, source_app, content, preview, image_file, ocr_text, meta, is_pinned, is_sensitive, now, now),
            )
            clip_id = int(cur.lastrowid)
            conn.commit()

        self._enforce_limit()
        return clip_id

    def update_ocr_text(self, clip_id: int, ocr_text: str) -> None:
        clean = ocr_text.strip()
        if not clean:
            return
        with self._lock, self._connect() as conn:
            conn.execute(
                "UPDATE clips SET ocr_text = ?, preview = ? WHERE id = ?",
                (clean, clean[:220], clip_id),
            )
            conn.commit()

    def update_clip_content(
        self,
        clip_id: int,
        *,
        kind: str,
        lang: str,
        content: str,
        preview: str,
        meta: str,
        is_sensitive: int,
    ) -> dict[str, Any] | None:
        now = time.time()
        digest = self.compute_digest("text", content)
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT id FROM clips WHERE id = ?", (clip_id,)).fetchone()
            if not row:
                return None
            # Avoid UNIQUE digest collision if identical content already exists elsewhere
            dup = conn.execute("SELECT id FROM clips WHERE digest = ? AND id != ?", (digest, clip_id)).fetchone()
            if dup:
                digest = f"{digest}_{clip_id}"
            conn.execute(
                """
                UPDATE clips
                SET digest = ?, kind = ?, lang = ?, content = ?, preview = ?, meta = ?, is_sensitive = ?, updated_at = ?
                WHERE id = ?
                """,
                (digest, kind, lang, content, preview, meta, is_sensitive, now, clip_id),
            )
            conn.commit()
            updated = conn.execute("SELECT * FROM clips WHERE id = ?", (clip_id,)).fetchone()
            return dict(updated) if updated else None

    def _enforce_limit(self) -> None:
        max_items = int(self.get_settings().get("max_items", 500))
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT id, image_file FROM clips WHERE is_pinned = 0 ORDER BY updated_at DESC LIMIT -1 OFFSET ?",
                (max(50, max_items),),
            ).fetchall()
            for r in rows:
                if r["image_file"]:
                    img_p = self.images_dir / r["image_file"]
                    try:
                        if img_p.is_file():
                            img_p.unlink()
                    except OSError:
                        pass
                conn.execute("DELETE FROM clips WHERE id = ?", (r["id"],))
            conn.commit()

    def search_clips(self, query: str = "", category: str = "all", limit: int = 120) -> list[dict[str, Any]]:
        q = query.strip()
        cat = category.strip().lower()
        params: list[Any] = []
        where: list[str] = []

        if cat == "pinned":
            where.append("c.is_pinned = 1")
        elif cat in {"code", "url", "color", "image", "sensitive", "text"}:
            where.append("c.kind = ?")
            params.append(cat)

        with self._lock, self._connect() as conn:
            if q:
                # Safe prefix/substring fallback alongside FTS5
                fts_tokens = [f'"{tok.replace(chr(34), "")}"*' for tok in q.split() if tok.strip()]
                fts_expr = " AND ".join(fts_tokens) if fts_tokens else ""
                sql_where = (" AND ".join(where) + " AND ") if where else ""
                rows = []
                if fts_expr:
                    try:
                        rows = conn.execute(
                            f"""
                            SELECT c.* FROM clips c
                            JOIN clips_fts f ON f.rowid = c.id
                            WHERE {sql_where} clips_fts MATCH ?
                            ORDER BY c.is_pinned DESC, c.updated_at DESC
                            LIMIT ?
                            """,
                            (*params, fts_expr, limit),
                        ).fetchall()
                    except sqlite3.OperationalError:
                        rows = []
                if not rows:
                    like = f"%{q}%"
                    rows = conn.execute(
                        f"""
                        SELECT c.* FROM clips c
                        WHERE {sql_where} (c.content LIKE ? OR c.ocr_text LIKE ? OR c.source_app LIKE ? OR c.meta LIKE ?)
                        ORDER BY c.is_pinned DESC, c.updated_at DESC
                        LIMIT ?
                        """,
                        (*params, like, like, like, like, limit),
                    ).fetchall()
            else:
                sql_where = ("WHERE " + " AND ".join(where)) if where else ""
                rows = conn.execute(
                    f"""
                    SELECT c.* FROM clips c
                    {sql_where}
                    ORDER BY c.is_pinned DESC, c.updated_at DESC
                    LIMIT ?
                    """,
                    (*params, limit),
                ).fetchall()

            return [dict(r) for r in rows]

    def get_clip(self, clip_id: int) -> dict[str, Any] | None:
        with self._lock, self._connect() as conn:
            r = conn.execute("SELECT * FROM clips WHERE id = ?", (clip_id,)).fetchone()
            return dict(r) if r else None

    def toggle_pin(self, clip_id: int) -> dict[str, Any] | None:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT is_pinned FROM clips WHERE id = ?", (clip_id,)).fetchone()
            if not row:
                return None
            new_val = 0 if row["is_pinned"] else 1
            conn.execute("UPDATE clips SET is_pinned = ? WHERE id = ?", (new_val, clip_id))
            conn.commit()
            return dict(conn.execute("SELECT * FROM clips WHERE id = ?", (clip_id,)).fetchone())

    def delete_clip(self, clip_id: int) -> bool:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT image_file FROM clips WHERE id = ?", (clip_id,)).fetchone()
            if not row:
                return False
            if row["image_file"]:
                try:
                    p = self.images_dir / row["image_file"]
                    if p.is_file():
                        p.unlink()
                except OSError:
                    pass
            conn.execute("DELETE FROM clips WHERE id = ?", (clip_id,))
            conn.commit()
            return True

    def clear_unpinned(self) -> int:
        with self._lock, self._connect() as conn:
            rows = conn.execute("SELECT image_file FROM clips WHERE is_pinned = 0 AND image_file != ''").fetchall()
            for r in rows:
                try:
                    p = self.images_dir / r["image_file"]
                    if p.is_file():
                        p.unlink()
                except OSError:
                    pass
            cur = conn.execute("DELETE FROM clips WHERE is_pinned = 0")
            conn.commit()
            return int(cur.rowcount)

    def stats(self) -> dict[str, int]:
        with self._lock, self._connect() as conn:
            total = conn.execute("SELECT COUNT(*) FROM clips").fetchone()[0]
            pinned = conn.execute("SELECT COUNT(*) FROM clips WHERE is_pinned = 1").fetchone()[0]
            images = conn.execute("SELECT COUNT(*) FROM clips WHERE kind = 'image'").fetchone()[0]
            code = conn.execute("SELECT COUNT(*) FROM clips WHERE kind = 'code'").fetchone()[0]
            return {"total": total, "pinned": pinned, "images": images, "code": code}
