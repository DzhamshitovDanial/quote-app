"""Unit tests for text_utils, quote_store, ai_quotes_db.json, and daily generator."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import quote_store
import text_utils

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR / "scripts"))
import generate_daily_quotes  # noqa: E402


# --------------------------------------------------------------------------- #
# text_utils
# --------------------------------------------------------------------------- #
def test_normalize_text_and_make_quote_id():
    assert text_utils.normalize_text("  Ёлка — в лесу!  ") == "елка в лесу"
    assert text_utils.normalize_text("Таңдау: дұрыс жол.") == "таңдау дұрыс жол"

    qid1 = text_utils.make_quote_id("ru", "Ёлка — в лесу!")
    qid2 = text_utils.make_quote_id("ru", "елка в лесу")
    assert qid1 == qid2
    assert len(qid1) == 12


def test_is_fuzzy_duplicate_sequence_and_jaccard():
    existing = [text_utils.normalize_text("Закрой лишние вкладки и начни одну главную задачу.")]
    # High SequenceMatcher ratio
    assert text_utils.is_fuzzy_duplicate(
        "Закрой лишние вкладки и начни одну важную задачу!",
        existing,
    )
    # High Jaccard word overlap (same words reordered)
    assert text_utils.is_fuzzy_duplicate(
        "Начни одну главную задачу и закрой лишние вкладки.",
        existing,
    )
    # Distinct quote
    assert not text_utils.is_fuzzy_duplicate(
        "Сначала реши задачу сам, а потом открой теорию.",
        existing,
    )


def test_stop_word_regex_word_boundaries():
    # Words containing stop-word substrings MUST pass
    assert text_utils.validate_quote("Бір маңызды істі таңда да, баста.", "kk")
    assert text_utils.validate_quote("Дұрыс таңдау жасау маңызды.", "kk")
    assert text_utils.validate_quote("Кешігу себебін сылтауратпа, қазір баста.", "kk")
    assert text_utils.validate_quote("Можно утроить темп, если убрать всё лишнее.", "ru")

    # Standalone stop-words MUST be rejected
    assert not text_utils.validate_quote("Бүгін таң жақсы, қазір баста.", "kk")
    assert not text_utils.validate_quote("Кеш болмай тұрып, істі аяқта.", "kk")
    assert not text_utils.validate_quote("Начни это утро с одной задачи.", "ru")
    assert not text_utils.validate_quote("Оставь сериалы на вечер.", "ru")
    assert not text_utils.validate_quote("Put down the phone and begin.", "en")
    assert not text_utils.validate_quote("Do not open TikTok right now.", "en")


def test_validate_quote_rejects_emojis_cliches_and_bad_scripts():
    assert not text_utils.validate_quote("Сделай один шаг сейчас 🚀", "ru")
    assert not text_utils.validate_quote("Верь в себя и ты сможешь всё.", "ru")
    assert not text_utils.validate_quote("Өзіңе сен, бәрі қолыңнан келеді.", "kk")
    assert not text_utils.validate_quote("Believe in yourself and start today.", "en")
    # Russian text passed as Kazakh lacks Kazakh-specific letters
    assert not text_utils.validate_quote("Сделай один шаг прямо сейчас.", "kk")
    # Kazakh chars in Russian text
    assert not text_utils.validate_quote("Бір қадам жаса прямо сейчас.", "ru")
    # Cyrillic in English text
    assert not text_utils.validate_quote("Start now прямо сейчас.", "en")


# --------------------------------------------------------------------------- #
# QuoteStore SQLite deck-of-cards & sync
# --------------------------------------------------------------------------- #
def test_quote_store_import_all_formats(tmp_path):
    db_path = tmp_path / "focusquote.db"

    # 1. Categorized dict format
    cat_file = tmp_path / "quotes_cat.json"
    cat_file.write_text(
        json.dumps(
            {
                "kk": [{"text": "Қай істі дәл қазір бастайсың?", "category": "question"}],
                "ru": [{"text": "Хватит мяться, начни работу.", "category": "harsh"}],
                "en": ["Pick one task and begin."],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    store = quote_store.QuoteStore(db_path, cat_file)
    assert store.import_builtin_quotes() == 3
    assert store.import_builtin_quotes() == 0  # idempotent

    # 2. Legacy flat list format
    legacy_file = tmp_path / "quotes_legacy.json"
    legacy_file.write_text(json.dumps(["First legacy task.", "Second legacy task."]), encoding="utf-8")
    assert store.import_builtin_quotes(legacy_file) == 2


def test_quote_store_deck_never_repeats_until_exhausted_and_keeps_last_10(tmp_path):
    db_path = tmp_path / "focusquote.db"
    quotes_file = tmp_path / "quotes.json"
    en_quotes = [{"text": f"Focus reminder number {i} for work.", "category": "mantra"} for i in range(15)]
    quotes_file.write_text(json.dumps({"en": en_quotes}), encoding="utf-8")

    store = quote_store.QuoteStore(db_path, quotes_file)
    store.import_builtin_quotes()

    # Traverse full deck of 15 without any repeat
    first_pass = []
    for _ in range(15):
        rec = store.next_quote("en", ai_mode=False, allow_harsh=True)
        assert rec is not None
        first_pass.append(rec.text)
    assert len(set(first_pass)) == 15

    # Next reset must keep the last 10 shown quotes unseen=False (seen=1),
    # so only the earliest 5 from first_pass can appear in the next 5 draws.
    last_10 = set(first_pass[-10:])
    next_5 = []
    for _ in range(5):
        rec = store.next_quote("en", ai_mode=False, allow_harsh=True)
        assert rec is not None
        assert rec.text not in last_10
        next_5.append(rec.text)
    assert len(set(next_5)) == 5


def test_quote_store_deck_reset_for_small_pool_keeps_only_last_one(tmp_path):
    db_path = tmp_path / "focusquote.db"
    quotes_file = tmp_path / "quotes.json"
    en_quotes = [{"text": f"Short pool item {i} now.", "category": "mantra"} for i in range(4)]
    quotes_file.write_text(json.dumps({"en": en_quotes}), encoding="utf-8")

    store = quote_store.QuoteStore(db_path, quotes_file)
    store.import_builtin_quotes()

    seen = [store.next_quote("en", ai_mode=False).text for _ in range(4)]
    assert len(set(seen)) == 4

    next_draw = store.next_quote("en", ai_mode=False)
    assert next_draw is not None
    assert next_draw.text != seen[-1]


def test_quote_store_allow_harsh_false_excludes_harsh_quotes(tmp_path):
    db_path = tmp_path / "focusquote.db"
    quotes_file = tmp_path / "quotes.json"
    quotes_file.write_text(
        json.dumps(
            {
                "ru": [
                    {"text": "Какую одну задачу закроешь сейчас?", "category": "question"},
                    {"text": "Хватит ныть и искать отмазки.", "category": "harsh"},
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    store = quote_store.QuoteStore(db_path, quotes_file)
    store.import_builtin_quotes()

    for _ in range(5):
        rec = store.next_quote("ru", ai_mode=True, allow_harsh=False)
        assert rec is not None
        assert rec.category != "harsh"
        assert rec.text == "Какую одну задачу закроешь сейчас?"


def test_quote_store_sync_from_remote_fallback_and_dedup(tmp_path, monkeypatch):
    db_path = tmp_path / "focusquote.db"
    quotes_file = tmp_path / "quotes.json"
    quotes_file.write_text(
        json.dumps(
            {
                "en": [{"text": "Pick one concrete target and start.", "category": "mantra"}],
                "ru": [],
                "kk": [],
            }
        ),
        encoding="utf-8",
    )

    remote_payload = {
        "updated_at": "2026-12-07",
        "provider": "DeepSeek",
        "quotes": {
            "en": [
                # Fuzzy duplicate of builtin — must be skipped
                {"id": "dup1", "text": "Pick one concrete target and start!", "category": "mantra"},
                # Valid new AI quote
                {"id": "new1", "text": "Solve one problem before reading the explanation.", "category": "study"},
                # Invalid stop word — must be rejected
                {"id": "bad1", "text": "Put down your phone immediately.", "category": "harsh"},
            ],
            "ru": [
                {"id": "ru1", "text": "Выбери одну конкретную задачу на ближайший час.", "category": "question"}
            ],
            "kk": [
                {"id": "kk1", "text": "Бір нақты тапсырманы таңда да, дәл қазір баста.", "category": "mantra"}
            ],
        },
    }

    store = quote_store.QuoteStore(
        db_path,
        quotes_file,
        remote_urls=("https://primary.invalid/db.json", "https://fallback.valid/db.json"),
    )
    store.import_builtin_quotes()

    class FakeResp:
        status = 200

        def __init__(self, body: str) -> None:
            self._body = body

        def read(self, amt: int = -1) -> bytes:
            data = self._body.encode("utf-8")
            return data if amt is None or amt < 0 else data[:amt]

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    seen_urls: list[str] = []

    def fake_urlopen(req, timeout=2.5):
        seen_urls.append(req.full_url)
        if "primary.invalid" in req.full_url:
            raise TimeoutError("primary timed out")
        return FakeResp(json.dumps(remote_payload, ensure_ascii=False))

    monkeypatch.setattr(quote_store.urllib.request, "urlopen", fake_urlopen)

    ok, added = store.sync_from_remote(timeout=2.5)
    assert ok is True
    assert added == 3
    assert seen_urls == ["https://primary.invalid/db.json", "https://fallback.valid/db.json"]
    assert not store.needs_sync(12.0)

    # AI quote prioritized over builtin when ai_mode=True
    rec = store.next_quote("en", ai_mode=True, allow_harsh=True)
    assert rec is not None
    assert rec.source == "shared_ai"
    assert rec.text == "Solve one problem before reading the explanation."

    stats = store.get_stats("en", allow_harsh=True)
    assert stats["total"] == 2
    assert stats["ai_total"] == 1
    assert stats["remote_updated_at"] == "2026-12-07"


def test_quote_store_add_live_ai_quote_and_recent(tmp_path):
    db_path = tmp_path / "focusquote.db"
    store = quote_store.QuoteStore(db_path)

    rec1 = store.add_live_ai_quote("ru", "Сфокусируйся на одном деле.", category="mantra")
    rec2 = store.add_live_ai_quote("ru", "Закрой лишнее и начни сейчас.", category="mantra")
    assert rec1 is not None and rec1.source == "live_ai"
    assert rec2 is not None and rec2.source == "live_ai"

    recent = store.get_recent_quotes("ru", limit=8)
    assert recent == ["Сфокусируйся на одном деле.", "Закрой лишнее и начни сейчас."]


# --------------------------------------------------------------------------- #
# Starter docs/ai_quotes_db.json & generate_daily_quotes.py
# --------------------------------------------------------------------------- #
def test_starter_ai_quotes_db_integrity_and_non_overlap():
    db_file = ROOT_DIR / "docs" / "ai_quotes_db.json"
    quotes_file = ROOT_DIR / "quotes.json"
    assert db_file.is_file()

    db = json.loads(db_file.read_text(encoding="utf-8"))
    builtin = json.loads(quotes_file.read_text(encoding="utf-8"))

    assert db["provider"] == "DeepSeek"
    for lang in ("kk", "ru", "en"):
        entries = db["quotes"][lang]
        assert len(entries) >= 25
        assert db["total"][lang] == len(entries)

        builtin_norms = [text_utils.normalize_text(item["text"]) for item in builtin[lang]]
        seen_norms = list(builtin_norms)
        seen_ids: set[str] = set()
        seen_cats: set[str] = set()

        for entry in entries:
            assert text_utils.validate_quote(entry["text"], lang), f"{lang}: {entry['text']}"
            assert entry["id"] == text_utils.make_quote_id(lang, entry["text"])
            assert entry["id"] not in seen_ids
            assert entry["category"] in text_utils.VALID_CATEGORIES
            norm = text_utils.normalize_text(entry["text"])
            assert not text_utils.is_fuzzy_duplicate(norm, seen_norms, already_normalized=True)
            seen_ids.add(entry["id"])
            seen_norms.append(norm)
            seen_cats.add(entry["category"])

        assert seen_cats == set(text_utils.VALID_CATEGORIES)


def test_generate_daily_quotes_without_key_does_not_touch_file(tmp_path):
    target = tmp_path / "ai_quotes_db.json"
    original = '{"updated_at": "2026-01-01", "provider": "DeepSeek", "total": {}, "quotes": {}}\n'
    target.write_text(original, encoding="utf-8")

    rc = generate_daily_quotes.run_generation(api_key="", output_path=target)
    assert rc == 1
    assert target.read_text(encoding="utf-8") == original


def test_generate_daily_quotes_accumulates_and_guards_small_batches(tmp_path):
    target = tmp_path / "ai_quotes_db.json"
    initial = {
        "updated_at": "2026-12-01",
        "provider": "DeepSeek",
        "total": {"kk": 1, "ru": 1, "en": 1},
        "quotes": {
            "kk": [
                {
                    "id": text_utils.make_quote_id("kk", "Бір істі таңда да, баста."),
                    "text": "Бір істі таңда да, баста.",
                    "category": "mantra",
                    "added_at": "2026-12-01",
                }
            ],
            "ru": [
                {
                    "id": text_utils.make_quote_id("ru", "Выбери одну цель и начни."),
                    "text": "Выбери одну цель и начни.",
                    "category": "mantra",
                    "added_at": "2026-12-01",
                }
            ],
            "en": [
                {
                    "id": text_utils.make_quote_id("en", "Pick one target and begin."),
                    "text": "Pick one target and begin.",
                    "category": "mantra",
                    "added_at": "2026-12-01",
                }
            ],
        },
    }
    target.write_text(json.dumps(initial, ensure_ascii=False), encoding="utf-8")
    empty_builtin = tmp_path / "quotes.json"
    empty_builtin.write_text('{"kk": [], "ru": [], "en": []}', encoding="utf-8")

    def fake_fetcher(api_key, lang, count, existing_texts):
        if lang == "ru":
            # Only 2 valid quotes (< 5) -> must keep old 'ru' unchanged
            return [
                {"category": "mantra", "text": "Одна цель, никаких оправданий."},
                {"category": "study", "text": "Сделай тест без конспекта."},
            ]
        if lang == "en":
            return [
                {"category": "question", "text": "Which single milestone moves your project forward today?"},
                {"category": "mantra", "text": "Sharp focus, zero noise, begin."},
                {"category": "study", "text": "Write an explanation from memory before checking any reference material."},
                {"category": "stoic", "text": "Guard your own action and leave external noise alone."},
                {"category": "harsh", "text": "Quit stalling and finish the hardest part right away."},
                {"category": "study", "text": "Practice mixed problems instead of repeating identical exercises."},
            ]
        raise TimeoutError("kk timeout")

    rc = generate_daily_quotes.run_generation(
        api_key="sk-test-fake",
        output_path=target,
        count_per_lang=6,
        builtin_file=empty_builtin,
        legacy_file=tmp_path / "nonexistent.json",
        fetcher=fake_fetcher,
    )
    assert rc == 0
    saved = json.loads(target.read_text(encoding="utf-8"))
    # kk and ru preserved intact; en accumulated 1 + 6 = 7
    assert len(saved["quotes"]["kk"]) == 1
    assert len(saved["quotes"]["ru"]) == 1
    assert len(saved["quotes"]["en"]) == 7
    assert saved["total"] == {"kk": 1, "ru": 1, "en": 7}


def test_quote_store_sync_rejects_oversized_remote_payload(tmp_path, monkeypatch):
    db_path = tmp_path / "focusquote.db"
    quotes_file = tmp_path / "quotes.json"
    quotes_file.write_text('{"en": [], "ru": [], "kk": []}', encoding="utf-8")

    monkeypatch.setattr(quote_store, "MAX_RESPONSE_BYTES", 64)
    oversized_payload = json.dumps(
        {
            "updated_at": "2026-12-09",
            "provider": "DeepSeek",
            "quotes": {
                "en": [{"text": "Pick one concrete task and start now.", "category": "mantra"}],
                "ru": [],
                "kk": [],
            },
        }
    )

    class OversizedResp:
        status = 200

        def read(self, amt: int = -1) -> bytes:
            data = oversized_payload.encode("utf-8")
            return data if amt is None or amt < 0 else data[:amt]

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    store = quote_store.QuoteStore(db_path, quotes_file, remote_urls=("https://example.invalid/db.json",))
    monkeypatch.setattr(quote_store.urllib.request, "urlopen", lambda req, timeout=2.5: OversizedResp())

    ok, added = store.sync_from_remote(timeout=2.5)
    assert (ok, added) == (False, 0)


def test_generate_daily_quotes_enforces_rolling_window_cap(tmp_path):
    target = tmp_path / "ai_quotes_db.json"
    seed_texts = [
        "Seed alpha focus target today.",
        "Seed bravo clear work plan.",
        "Seed charlie finish hard section.",
        "Seed delta avoid noisy tabs.",
        "Seed echo steady progress counts.",
        "Seed foxtrot keep momentum high.",
    ]
    new_texts = [
        "Fresh golf pick one task.",
        "Fresh hotel start ten minutes.",
        "Fresh india solve before reading.",
        "Fresh juliet check your errors.",
        "Fresh kilo drop needless worry.",
        "Fresh lima close distracting work.",
    ]
    initial = {
        "updated_at": "2026-12-01",
        "provider": "DeepSeek",
        "total": {"kk": 0, "ru": 0, "en": len(seed_texts)},
        "quotes": {
            "kk": [],
            "ru": [],
            "en": [
                {
                    "id": text_utils.make_quote_id("en", txt),
                    "text": txt,
                    "category": "mantra",
                    "added_at": "2026-12-01",
                }
                for txt in seed_texts
            ],
        },
    }
    target.write_text(json.dumps(initial, ensure_ascii=False), encoding="utf-8")
    empty_builtin = tmp_path / "quotes.json"
    empty_builtin.write_text('{"kk": [], "ru": [], "en": []}', encoding="utf-8")

    def fake_fetcher(api_key, lang, count, existing_texts):
        if lang == "en":
            return [{"category": "mantra", "text": txt} for txt in new_texts]
        return []

    rc = generate_daily_quotes.run_generation(
        api_key="sk-test-fake",
        output_path=target,
        count_per_lang=6,
        max_quotes_per_lang=8,
        builtin_file=empty_builtin,
        legacy_file=tmp_path / "nonexistent.json",
        fetcher=fake_fetcher,
    )
    assert rc == 0
    saved = json.loads(target.read_text(encoding="utf-8"))
    en_texts = [entry["text"] for entry in saved["quotes"]["en"]]
    assert len(en_texts) == 8
    assert saved["total"]["en"] == 8
    assert en_texts == (seed_texts + new_texts)[-8:]
