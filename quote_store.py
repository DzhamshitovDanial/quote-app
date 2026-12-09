"""Local SQLite quote storage with deck-of-cards non-repeating selection and remote sync."""

from __future__ import annotations

import contextlib
import dataclasses
import datetime as dt
import json
import random
import sqlite3
import time
import urllib.error
import urllib.request
from pathlib import Path

import text_utils

PRIMARY_REMOTE_URL = "https://dzhamshitovdanial.github.io/quote-app/ai_quotes_db.json"
FALLBACK_REMOTE_URL = "https://raw.githubusercontent.com/DzhamshitovDanial/quote-app/main/docs/ai_quotes_db.json"
REMOTE_URLS: tuple[str, ...] = (PRIMARY_REMOTE_URL, FALLBACK_REMOTE_URL)

DEFAULT_LANG = "ru"
SUPPORTED_LANGS: tuple[str, ...] = ("kk", "ru", "en")
DECK_COOLDOWN_KEEP = 10
MAX_RESPONSE_BYTES = 5 * 1024 * 1024


def _read_bounded_response(resp, max_bytes: int | None = None) -> bytes:
    limit = MAX_RESPONSE_BYTES if max_bytes is None else max_bytes
    raw = resp.read(limit + 1)
    if len(raw) > limit:
        raise ValueError(f"HTTP response exceeded {limit} bytes limit")
    return raw


@dataclasses.dataclass(slots=True)
class QuoteRecord:
    """Represents a stored quote returned to the UI."""

    id: str
    lang: str
    text: str
    source: str
    category: str
    added_at: str | None = None


class QuoteStore:
    """SQLite-backed quote repository with deck-of-cards traversal and remote sync."""

    def __init__(
        self,
        db_path: Path,
        quotes_file: Path | None = None,
        remote_urls: tuple[str, ...] = REMOTE_URLS,
    ) -> None:
        self.db_path = Path(db_path)
        self.quotes_file = Path(quotes_file) if quotes_file is not None else None
        self.remote_urls = tuple(remote_urls)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self.db_path), timeout=5.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA busy_timeout=5000")
        return conn

    def _init_schema(self) -> None:
        with contextlib.closing(self._connect()) as conn:
            with conn:
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS quotes (
                        id TEXT PRIMARY KEY,
                        lang TEXT NOT NULL,
                        text TEXT NOT NULL,
                        norm_text TEXT NOT NULL,
                        source TEXT NOT NULL,
                        category TEXT NOT NULL DEFAULT 'general',
                        added_at TEXT,
                        seen INTEGER NOT NULL DEFAULT 0,
                        last_shown_at REAL NOT NULL DEFAULT 0,
                        UNIQUE(lang, norm_text)
                    )
                    """
                )
                conn.execute(
                    """
                    CREATE INDEX IF NOT EXISTS idx_quotes_deck
                    ON quotes (lang, seen, source, category, last_shown_at)
                    """
                )
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS meta (
                        key TEXT PRIMARY KEY,
                        value TEXT
                    )
                    """
                )

    def _get_meta(self, conn: sqlite3.Connection, key: str, default: str = "") -> str:
        row = conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
        if row is None or row["value"] is None:
            return default
        return str(row["value"])

    def _set_meta(self, conn: sqlite3.Connection, key: str, value: str) -> None:
        conn.execute(
            "INSERT INTO meta (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )

    def import_builtin_quotes(self, quotes_file: Path | None = None) -> int:
        """Import built-in quotes from quotes.json using INSERT OR IGNORE."""
        target = Path(quotes_file) if quotes_file is not None else self.quotes_file
        if target is None or not target.is_file():
            return 0

        try:
            raw = json.loads(target.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return 0

        entries_by_lang: dict[str, list[tuple[str, str]]] = {}
        if isinstance(raw, dict):
            for lang_code, items in raw.items():
                code = str(lang_code).strip().lower()
                if code not in SUPPORTED_LANGS or not isinstance(items, list):
                    continue
                parsed: list[tuple[str, str]] = []
                for item in items:
                    if isinstance(item, dict):
                        text = str(item.get("text") or "").strip()
                        category = str(item.get("category") or "general").strip().lower() or "general"
                    else:
                        text = str(item).strip()
                        category = "general"
                    if text:
                        parsed.append((text, category))
                entries_by_lang[code] = parsed
        elif isinstance(raw, list):
            parsed_legacy: list[tuple[str, str]] = []
            for item in raw:
                if isinstance(item, dict):
                    text = str(item.get("text") or "").strip()
                    category = str(item.get("category") or "general").strip().lower() or "general"
                else:
                    text = str(item).strip()
                    category = "general"
                if text:
                    parsed_legacy.append((text, category))
            entries_by_lang[DEFAULT_LANG] = parsed_legacy
        else:
            return 0

        inserted = 0
        with contextlib.closing(self._connect()) as conn:
            with conn:
                for lang_code, items in entries_by_lang.items():
                    for text, category in items:
                        norm = text_utils.normalize_text(text)
                        if not norm:
                            continue
                        qid = text_utils.make_quote_id(lang_code, text)
                        cur = conn.execute(
                            """
                            INSERT OR IGNORE INTO quotes
                                (id, lang, text, norm_text, source, category, added_at, seen, last_shown_at)
                            VALUES (?, ?, ?, ?, 'builtin', ?, NULL, 0, 0)
                            """,
                            (qid, lang_code, text, norm, category),
                        )
                        if cur.rowcount > 0:
                            inserted += 1
                        elif category != "general":
                            conn.execute(
                                """
                                UPDATE quotes
                                SET category = ?
                                WHERE id = ? AND source = 'builtin' AND category = 'general'
                                """,
                                (category, qid),
                            )
        return inserted

    def _fetch_remote_payload(self, timeout: float = 2.5) -> dict[str, object] | None:
        for url in self.remote_urls:
            try:
                req = urllib.request.Request(
                    url,
                    headers={"User-Agent": "FocusQuote-Client/1.0", "Accept": "application/json"},
                )
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    if getattr(resp, "status", 200) != 200:
                        continue
                    data = json.loads(_read_bounded_response(resp).decode("utf-8"))
                    if isinstance(data, dict) and isinstance(data.get("quotes"), dict):
                        return data
            except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError, ValueError):
                continue
        return None

    def sync_from_remote(self, timeout: float = 2.5) -> tuple[bool, int]:
        """Download shared AI quotes from GitHub Pages (with raw fallback) and store new ones."""
        payload = self._fetch_remote_payload(timeout=timeout)
        if payload is None:
            return False, 0

        quotes_block = payload.get("quotes")
        if not isinstance(quotes_block, dict):
            return False, 0

        remote_updated_at = str(payload.get("updated_at") or "").strip()
        remote_provider = str(payload.get("provider") or "DeepSeek").strip() or "DeepSeek"
        today_str = dt.date.today().isoformat()

        added = 0
        with contextlib.closing(self._connect()) as conn:
            with conn:
                for lang_code in SUPPORTED_LANGS:
                    items = quotes_block.get(lang_code)
                    if not isinstance(items, list):
                        continue

                    existing_rows = conn.execute(
                        "SELECT id, norm_text FROM quotes WHERE lang = ?",
                        (lang_code,),
                    ).fetchall()
                    existing_ids = {str(r["id"]) for r in existing_rows}
                    existing_norms_set = {str(r["norm_text"]) for r in existing_rows}
                    existing_norms_list = list(existing_norms_set)

                    for raw_item in items:
                        if isinstance(raw_item, dict):
                            raw_text = str(raw_item.get("text") or "")
                            category = str(raw_item.get("category") or "general").strip().lower() or "general"
                            added_at = str(raw_item.get("added_at") or remote_updated_at or today_str).strip()
                            raw_id = str(raw_item.get("id") or "").strip()
                        elif isinstance(raw_item, str):
                            raw_text = raw_item
                            category = "general"
                            added_at = remote_updated_at or today_str
                            raw_id = ""
                        else:
                            continue

                        cleaned = text_utils.clean_quote_text(raw_text)
                        if not cleaned:
                            continue
                        norm = text_utils.normalize_text(cleaned)
                        if not norm:
                            continue
                        qid = raw_id or text_utils.make_quote_id(lang_code, cleaned)

                        # Filter exact id / norm_text first before fuzzy matching & validation
                        if qid in existing_ids or norm in existing_norms_set:
                            continue
                        if not text_utils.validate_quote(cleaned, lang_code):
                            continue
                        if text_utils.is_fuzzy_duplicate(norm, existing_norms_list, already_normalized=True):
                            continue
                        if category not in text_utils.VALID_CATEGORIES:
                            category = "general"

                        canonical_id = text_utils.make_quote_id(lang_code, cleaned)
                        if canonical_id in existing_ids:
                            continue

                        cur = conn.execute(
                            """
                            INSERT OR IGNORE INTO quotes
                                (id, lang, text, norm_text, source, category, added_at, seen, last_shown_at)
                            VALUES (?, ?, ?, ?, 'shared_ai', ?, ?, 0, 0)
                            """,
                            (canonical_id, lang_code, cleaned, norm, category, added_at),
                        )
                        if cur.rowcount > 0:
                            added += 1
                            existing_ids.add(canonical_id)
                            existing_norms_set.add(norm)
                            existing_norms_list.append(norm)

                self._set_meta(conn, "last_sync_ts", str(time.time()))
                if remote_updated_at:
                    self._set_meta(conn, "remote_updated_at", remote_updated_at)
                if remote_provider:
                    self._set_meta(conn, "remote_provider", remote_provider)

        return True, added

    def needs_sync(self, interval_hours: float = 12.0) -> bool:
        """Return True if last sync timestamp is missing or older than interval_hours."""
        interval_sec = max(0.0, float(interval_hours)) * 3600.0
        with contextlib.closing(self._connect()) as conn:
            raw_ts = self._get_meta(conn, "last_sync_ts", "")
        if not raw_ts:
            return True
        try:
            last_ts = float(raw_ts)
        except ValueError:
            return True
        return (time.time() - last_ts) >= interval_sec

    def count_shared_ai(self, lang: str) -> int:
        """Return number of shared_ai quotes stored for the requested language."""
        lang_code = str(lang or DEFAULT_LANG).strip().lower()
        with contextlib.closing(self._connect()) as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS cnt FROM quotes WHERE lang = ? AND source = 'shared_ai'",
                (lang_code,),
            ).fetchone()
        return int(row["cnt"]) if row is not None else 0

    def add_live_ai_quote(
        self,
        lang: str,
        text: str,
        category: str = "general",
        mark_seen: bool = True,
    ) -> QuoteRecord | None:
        """Persist a live-generated AI quote permanently in SQLite."""
        lang_code = str(lang or DEFAULT_LANG).strip().lower()
        cleaned = text_utils.clean_quote_text(text)
        norm = text_utils.normalize_text(cleaned)
        if not cleaned or not norm:
            return None

        cat = str(category or "general").strip().lower()
        if cat not in text_utils.VALID_CATEGORIES:
            cat = "general"
        qid = text_utils.make_quote_id(lang_code, cleaned)
        today_str = dt.date.today().isoformat()

        with contextlib.closing(self._connect()) as conn:
            with conn:
                max_row = conn.execute(
                    "SELECT COALESCE(MAX(last_shown_at), 0.0) AS max_ts FROM quotes WHERE lang = ?",
                    (lang_code,),
                ).fetchone()
                max_ts = float(max_row["max_ts"]) if max_row is not None else 0.0
                shown_ts = max(time.time(), max_ts + 0.0001) if mark_seen else 0.0
                seen_val = 1 if mark_seen else 0

                conn.execute(
                    """
                    INSERT OR IGNORE INTO quotes
                        (id, lang, text, norm_text, source, category, added_at, seen, last_shown_at)
                    VALUES (?, ?, ?, ?, 'live_ai', ?, ?, ?, ?)
                    """,
                    (qid, lang_code, cleaned, norm, cat, today_str, seen_val, shown_ts),
                )
                row = conn.execute(
                    "SELECT id, lang, text, source, category, added_at FROM quotes WHERE lang = ? AND norm_text = ?",
                    (lang_code, norm),
                ).fetchone()
                if row is not None and mark_seen:
                    conn.execute(
                        "UPDATE quotes SET seen = 1, last_shown_at = ? WHERE id = ?",
                        (shown_ts, row["id"]),
                    )

        if row is None:
            return None
        return QuoteRecord(
            id=str(row["id"]),
            lang=str(row["lang"]),
            text=str(row["text"]),
            source=str(row["source"]),
            category=str(row["category"]),
            added_at=str(row["added_at"]) if row["added_at"] is not None else None,
        )

    def _pick_unseen_row(
        self,
        conn: sqlite3.Connection,
        lang_code: str,
        ai_mode: bool,
        allow_harsh: bool,
    ) -> sqlite3.Row | None:
        harsh_clause = "" if allow_harsh else " AND category != 'harsh'"
        if ai_mode:
            ai_rows = conn.execute(
                f"""
                SELECT id, lang, text, source, category, added_at
                FROM quotes
                WHERE lang = ? AND seen = 0 AND source IN ('shared_ai', 'live_ai'){harsh_clause}
                """,
                (lang_code,),
            ).fetchall()
            if ai_rows:
                return random.choice(ai_rows)

            builtin_rows = conn.execute(
                f"""
                SELECT id, lang, text, source, category, added_at
                FROM quotes
                WHERE lang = ? AND seen = 0 AND source = 'builtin'{harsh_clause}
                """,
                (lang_code,),
            ).fetchall()
            if builtin_rows:
                return random.choice(builtin_rows)
            return None

        builtin_rows = conn.execute(
            f"""
            SELECT id, lang, text, source, category, added_at
            FROM quotes
            WHERE lang = ? AND seen = 0 AND source = 'builtin'{harsh_clause}
            """,
            (lang_code,),
        ).fetchall()
        if builtin_rows:
            return random.choice(builtin_rows)
        return None

    def _reset_deck_if_needed(
        self,
        conn: sqlite3.Connection,
        lang_code: str,
        ai_mode: bool,
        allow_harsh: bool,
    ) -> None:
        harsh_clause = "" if allow_harsh else " AND category != 'harsh'"
        source_clause = "" if ai_mode else " AND source = 'builtin'"
        all_rows = conn.execute(
            f"""
            SELECT id
            FROM quotes
            WHERE lang = ?{source_clause}{harsh_clause}
            ORDER BY last_shown_at DESC
            """,
            (lang_code,),
        ).fetchall()

        total = len(all_rows)
        if total == 0:
            return

        if total > DECK_COOLDOWN_KEEP:
            keep_count = DECK_COOLDOWN_KEEP
        elif total > 1:
            keep_count = 1
        else:
            keep_count = 0

        keep_ids = {str(r["id"]) for r in all_rows[:keep_count]}
        for row in all_rows:
            qid = str(row["id"])
            new_seen = 1 if qid in keep_ids else 0
            conn.execute("UPDATE quotes SET seen = ? WHERE id = ?", (new_seen, qid))

    def next_quote(
        self,
        lang: str,
        ai_mode: bool = True,
        allow_harsh: bool = True,
    ) -> QuoteRecord | None:
        """Select an unseen quote using the deck-of-cards algorithm and mark it seen."""
        lang_code = str(lang or DEFAULT_LANG).strip().lower()
        with contextlib.closing(self._connect()) as conn:
            with conn:
                chosen = self._pick_unseen_row(conn, lang_code, ai_mode, allow_harsh)
                if chosen is None:
                    self._reset_deck_if_needed(conn, lang_code, ai_mode, allow_harsh)
                    chosen = self._pick_unseen_row(conn, lang_code, ai_mode, allow_harsh)

                if chosen is None and not allow_harsh:
                    # Fallback if a custom DB only had harsh quotes
                    chosen = self._pick_unseen_row(conn, lang_code, ai_mode, True)

                if chosen is None:
                    return None

                max_row = conn.execute(
                    "SELECT COALESCE(MAX(last_shown_at), 0.0) AS max_ts FROM quotes WHERE lang = ?",
                    (lang_code,),
                ).fetchone()
                max_ts = float(max_row["max_ts"]) if max_row is not None else 0.0
                now_ts = max(time.time(), max_ts + 0.0001)
                conn.execute(
                    "UPDATE quotes SET seen = 1, last_shown_at = ? WHERE id = ?",
                    (now_ts, chosen["id"]),
                )

                return QuoteRecord(
                    id=str(chosen["id"]),
                    lang=str(chosen["lang"]),
                    text=str(chosen["text"]),
                    source=str(chosen["source"]),
                    category=str(chosen["category"]),
                    added_at=str(chosen["added_at"]) if chosen["added_at"] is not None else None,
                )

    def get_recent_quotes(self, lang: str, limit: int = 8) -> list[str]:
        """Return up to `limit` most recently shown quotes for anti-repeat prompting."""
        lang_code = str(lang or DEFAULT_LANG).strip().lower()
        lim = max(1, int(limit))
        with contextlib.closing(self._connect()) as conn:
            rows = conn.execute(
                """
                SELECT text
                FROM quotes
                WHERE lang = ? AND last_shown_at > 0
                ORDER BY last_shown_at DESC
                LIMIT ?
                """,
                (lang_code, lim),
            ).fetchall()
        # Return chronological order (oldest -> newest)
        return [str(r["text"]) for r in reversed(rows)]

    def get_stats(self, lang: str, allow_harsh: bool = True) -> dict[str, object]:
        """Return quote pool counts and remote sync metadata for the settings UI."""
        lang_code = str(lang or DEFAULT_LANG).strip().lower()
        harsh_clause = "" if allow_harsh else " AND category != 'harsh'"
        with contextlib.closing(self._connect()) as conn:
            total_row = conn.execute(
                f"SELECT COUNT(*) AS cnt FROM quotes WHERE lang = ?{harsh_clause}",
                (lang_code,),
            ).fetchone()
            ai_row = conn.execute(
                f"""
                SELECT COUNT(*) AS cnt
                FROM quotes
                WHERE lang = ? AND source IN ('shared_ai', 'live_ai'){harsh_clause}
                """,
                (lang_code,),
            ).fetchone()
            unseen_row = conn.execute(
                f"SELECT COUNT(*) AS cnt FROM quotes WHERE lang = ? AND seen = 0{harsh_clause}",
                (lang_code,),
            ).fetchone()
            remote_updated_at = self._get_meta(conn, "remote_updated_at", "")
            remote_provider = self._get_meta(conn, "remote_provider", "")

        return {
            "total": int(total_row["cnt"]) if total_row is not None else 0,
            "ai_total": int(ai_row["cnt"]) if ai_row is not None else 0,
            "unseen": int(unseen_row["cnt"]) if unseen_row is not None else 0,
            "remote_updated_at": remote_updated_at,
            "remote_provider": remote_provider,
        }
