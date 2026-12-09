"""Unit tests for FocusQuote pure-logic helpers and GUI popup."""

from __future__ import annotations

import json
import re
import urllib.error
from pathlib import Path

import pytest

import focus_popup
import i18n
import quote_store
import text_utils
from focusquote import ai_client, paths


def test_paths_resolve_to_repo_root():
    expected_root = Path(__file__).resolve().parent.parent
    assert paths.BASE_DIR == expected_root
    assert paths.QUOTES_FILE.is_file()
    assert (paths.SCRIPTS_DIR / "install_task.ps1").is_file()


# --------------------------------------------------------------------------- #
# parse_non_negative_float
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    ("raw", "default", "expected"),
    [
        ("5", 3.0, 5.0),
        ("0", 3.0, 0.0),
        ("-4", 3.0, 0.0),
        ("  2.5  ", 3.0, 2.5),
        ("", 3.0, 3.0),
        (None, 3.0, 3.0),
        ("not-a-number", 3.0, 3.0),
        ("inf", 3.0, 3.0),
        ("-inf", 3.0, 3.0),
        ("nan", 3.0, 3.0),
    ],
)
def test_parse_non_negative_float(raw, default, expected):
    assert focus_popup.parse_non_negative_float(raw, default) == expected


def test_get_api_key_from_env_prefers_ai_key_with_deepseek_fallback(monkeypatch):
    monkeypatch.delenv("AI_API_KEY", raising=False)
    monkeypatch.setenv("DEEPSEEK_API_KEY", "sk-legacy")
    assert focus_popup.get_api_key_from_env() == "sk-legacy"

    monkeypatch.setenv("AI_API_KEY", "sk-primary")
    assert focus_popup.get_api_key_from_env() == "sk-primary"


# --------------------------------------------------------------------------- #
# clean_ai_quote
# --------------------------------------------------------------------------- #
def test_clean_ai_quote_strips_quotes_and_whitespace():
    assert focus_popup.clean_ai_quote('  "Привет   мир"  ') == "Привет мир"


def test_clean_ai_quote_strips_numbering_and_markdown():
    assert focus_popup.clean_ai_quote("1. **Закрой ленту.**") == "Закрой ленту."
    assert focus_popup.clean_ai_quote("2) `Работай.`") == "Работай."


def test_clean_ai_quote_rejects_empty():
    assert focus_popup.clean_ai_quote("   ") is None
    assert focus_popup.clean_ai_quote('""') is None


def test_clean_ai_quote_rejects_too_long():
    assert focus_popup.clean_ai_quote("x" * 200) is None


def test_clean_ai_quote_accepts_normal_length():
    text = "Закрой ленту и начни работать."
    assert focus_popup.clean_ai_quote(text) == text


# --------------------------------------------------------------------------- #
# i18n helpers
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("kk", "kk"),
        (" KK ", "kk"),
        ("ru", "ru"),
        ("en", "en"),
        ("EN", "en"),
        ("", "ru"),
        (None, "ru"),
        ("fr", "ru"),
    ],
)
def test_i18n_normalize_language(raw, expected):
    assert i18n.normalize_language(raw) == expected


@pytest.mark.parametrize(
    ("raw", "default", "expected"),
    [
        ("true", False, True),
        ("1", False, True),
        ("yes", False, True),
        ("false", True, False),
        ("0", True, False),
        ("no", True, False),
        ("", True, True),
        (None, False, False),
        ("invalid", True, True),
    ],
)
def test_i18n_parse_bool(raw, default, expected):
    assert i18n.parse_bool(raw, default=default) is expected


def test_i18n_translations_key_parity():
    base_keys = set(i18n.TRANSLATIONS["ru"].keys())
    for lang in i18n.SUPPORTED_LANGUAGES:
        assert set(i18n.TRANSLATIONS[lang].keys()) == base_keys
        assert all(isinstance(v, str) and v.strip() for v in i18n.TRANSLATIONS[lang].values())


def test_i18n_translations_have_no_ai_words():
    ai_word_re = re.compile(r"(?i)\b(ai|ии|жи)\b")
    for lang, table in i18n.TRANSLATIONS.items():
        for key, value in table.items():
            assert not ai_word_re.search(value), f"Unexpected AI term in {lang}.{key}: {value!r}"


# --------------------------------------------------------------------------- #
# quotes.json integrity
# --------------------------------------------------------------------------- #
def test_quotes_file_has_100_categorized_unique_entries_per_language():
    data = json.loads(focus_popup.QUOTES_FILE.read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    assert set(data.keys()) == {"kk", "ru", "en"}
    for lang, quotes in data.items():
        assert isinstance(quotes, list), lang
        assert len(quotes) == 100, lang
        texts = [item["text"] for item in quotes]
        assert len(set(texts)) == 100, lang
        assert all(isinstance(t, str) and t.strip() for t in texts), lang
        assert all(item["category"] in text_utils.VALID_CATEGORIES for item in quotes), lang
        assert [item["category"] for item in quotes[:25]] == ["question"] * 25
        assert [item["category"] for item in quotes[25:40]] == ["mantra"] * 15
        assert [item["category"] for item in quotes[40:60]] == ["study"] * 20
        assert [item["category"] for item in quotes[60:80]] == ["stoic"] * 20
        assert [item["category"] for item in quotes[80:100]] == ["harsh"] * 20
    # Ensure Kazakh quotes actually contain Kazakh-specific letters
    kk_joined = " ".join(item["text"] for item in data["kk"])
    assert any(ch in kk_joined for ch in "әіңғүұқөһ")


# --------------------------------------------------------------------------- #
# load_local_quotes / get_offline_quote
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("lang", ["kk", "ru", "en"])
def test_load_local_quotes_returns_100_for_each_language(lang):
    quotes = focus_popup.load_local_quotes(lang)
    assert isinstance(quotes, list)
    assert len(quotes) == 100
    assert all(isinstance(q, str) and q for q in quotes)


def test_load_local_quotes_supports_legacy_list_format(tmp_path, monkeypatch):
    legacy = tmp_path / "quotes.json"
    legacy.write_text('["One", "Two"]', encoding="utf-8")
    monkeypatch.setattr(paths, "QUOTES_FILE", legacy)
    assert focus_popup.load_local_quotes("kk") == ["One", "Two"]


def test_get_offline_quote_avoids_immediate_repeat(tmp_path, monkeypatch):
    state_file = tmp_path / "last_quote.txt"
    monkeypatch.setattr(paths, "LAST_QUOTE_FILE", state_file)

    first = focus_popup.get_offline_quote("kk")
    second = focus_popup.get_offline_quote("kk")
    assert first != second
    assert state_file.read_text(encoding="utf-8").strip().isdigit()


def test_get_offline_quote_handles_corrupt_state(tmp_path, monkeypatch):
    state_file = tmp_path / "last_quote.txt"
    state_file.write_text("not-an-int", encoding="utf-8")
    monkeypatch.setattr(paths, "LAST_QUOTE_FILE", state_file)

    quote = focus_popup.get_offline_quote("en")
    assert isinstance(quote, str) and quote


# --------------------------------------------------------------------------- #
# pick_user_prompt & get_quote fallback behaviour
# --------------------------------------------------------------------------- #
def test_pick_user_prompt_excludes_harsh_when_disabled(monkeypatch):
    seen_prompts: list[str] = []

    def fake_choices(items, weights, k):
        seen_prompts.extend(p for _, p in items)
        return [items[0]]

    monkeypatch.setattr(ai_client.random, "choices", fake_choices)
    focus_popup.pick_user_prompt(lang="ru", allow_harsh=False)
    assert len(seen_prompts) == 4
    assert all("пинок" not in p for p in seen_prompts)


def test_get_quote_offline_returns_local(monkeypatch):
    monkeypatch.setattr(ai_client, "get_offline_quote", lambda **kwargs: "LOCAL")
    text, is_ai = focus_popup.get_quote(api_key="", use_offline=True, lang="kk")
    assert (text, is_ai) == ("LOCAL", False)


def test_get_quote_falls_back_when_api_fails(monkeypatch):
    monkeypatch.setattr(ai_client, "fetch_ai_quote", lambda key, **kwargs: None)
    monkeypatch.setattr(ai_client, "get_offline_quote", lambda **kwargs: "LOCAL")
    text, is_ai = focus_popup.get_quote(api_key="sk-test", use_offline=False, lang="en")
    assert (text, is_ai) == ("LOCAL", False)


def test_get_quote_uses_ai_when_available(monkeypatch):
    monkeypatch.setattr(ai_client, "fetch_ai_quote", lambda key, **kwargs: "AI QUOTE")
    text, is_ai = focus_popup.get_quote(api_key="sk-test", use_offline=False, lang="kk")
    assert (text, is_ai) == ("AI QUOTE", True)


class _FakeResp:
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


def test_fetch_ai_quote_rejects_non_ascii_key(monkeypatch):
    called = False

    def fake_urlopen(*args, **kwargs):
        nonlocal called
        called = True
        raise AssertionError("urlopen should not be called for non-ASCII keys")

    monkeypatch.setattr(ai_client.urllib.request, "urlopen", fake_urlopen)
    assert focus_popup.fetch_ai_quote("sk-ключ") is None
    assert called is False


def test_request_ai_quote_sends_utf8_json_with_headers_and_timeout(monkeypatch):
    captured: dict[str, object] = {}

    def fake_urlopen(req, timeout=None):
        captured["url"] = req.full_url
        captured["method"] = req.get_method()
        captured["headers"] = {k.lower(): v for k, v in req.header_items()}
        captured["body"] = json.loads(req.data.decode("utf-8"))
        captured["timeout"] = timeout
        return _FakeResp(
            json.dumps(
                {"choices": [{"message": {"content": '"Закрой ленту и начни задачу."'}}]},
                ensure_ascii=False,
            )
        )

    monkeypatch.setattr(ai_client.urllib.request, "urlopen", fake_urlopen)
    result = focus_popup._request_ai_quote(
        api_key="sk-test",
        lang="ru",
        allow_harsh=False,
        provider="deepseek",
    )

    assert result is not None
    quote_text, category = result
    assert quote_text == "Закрой ленту и начни задачу."
    assert category in text_utils.VALID_CATEGORIES
    assert captured["url"] == focus_popup.AI_PROVIDERS["deepseek"][1]
    assert captured["method"] == "POST"
    assert captured["timeout"] == 5.0
    headers = captured["headers"]
    assert headers["content-type"] == "application/json"
    assert headers["authorization"] == "Bearer sk-test"
    assert headers["user-agent"] == "FocusQuote-Client/1.0"
    assert captured["body"]["model"] == focus_popup.AI_PROVIDERS["deepseek"][2]


def test_fetch_ai_quote_returns_none_on_http_error(monkeypatch):
    def fake_urlopen(*args, **kwargs):
        raise urllib.error.HTTPError(
            "https://api.deepseek.com/chat/completions",
            500,
            "Internal Server Error",
            {},
            None,
        )

    monkeypatch.setattr(ai_client.urllib.request, "urlopen", fake_urlopen)
    assert focus_popup.fetch_ai_quote("sk-test", lang="en") is None


def test_fetch_ai_quote_returns_none_on_url_error(monkeypatch):
    def fake_urlopen(*args, **kwargs):
        raise urllib.error.URLError("offline")

    monkeypatch.setattr(ai_client.urllib.request, "urlopen", fake_urlopen)
    assert focus_popup.fetch_ai_quote("sk-test", lang="en") is None


def test_fetch_ai_quote_returns_none_on_timeout_error(monkeypatch):
    def fake_urlopen(*args, **kwargs):
        raise TimeoutError("timed out")

    monkeypatch.setattr(ai_client.urllib.request, "urlopen", fake_urlopen)
    assert focus_popup.fetch_ai_quote("sk-test", lang="en") is None


def test_fetch_ai_quote_returns_none_on_malformed_json(monkeypatch):
    monkeypatch.setattr(
        ai_client.urllib.request,
        "urlopen",
        lambda *args, **kwargs: _FakeResp("{not valid json"),
    )
    assert focus_popup.fetch_ai_quote("sk-test", lang="en") is None


@pytest.mark.parametrize(
    "bad_proxy_url",
    [
        "http://proxy.example.com/v1",
        "file:///C:/Windows/win.ini",
        "ftp://example.com/api",
        "javascript:alert(1)",
        "https://",
    ],
)
def test_fetch_ai_quote_rejects_non_https_proxy_url(monkeypatch, bad_proxy_url):
    called = False

    def fake_urlopen(*args, **kwargs):
        nonlocal called
        called = True
        raise AssertionError("urlopen must not be called for non-HTTPS proxy URLs")

    monkeypatch.setattr(ai_client.urllib.request, "urlopen", fake_urlopen)
    assert focus_popup.fetch_ai_quote("sk-test", lang="en", proxy_url=bad_proxy_url) is None
    assert called is False


def test_fetch_ai_quote_rejects_oversized_response(monkeypatch):
    monkeypatch.setattr(ai_client, "MAX_RESPONSE_BYTES", 64)
    oversized = json.dumps({"choices": [{"message": {"content": "Start one concrete task." + ("x" * 100)}}]})
    monkeypatch.setattr(
        ai_client.urllib.request,
        "urlopen",
        lambda *args, **kwargs: _FakeResp(oversized),
    )
    assert focus_popup.fetch_ai_quote("sk-test", lang="en") is None


# --------------------------------------------------------------------------- #
# CLI argument parsing
# --------------------------------------------------------------------------- #
def test_parse_args_defaults():
    args = focus_popup.parse_args([])
    assert args.offline is False
    assert args.no_delay is False
    assert args.settings is False


def test_parse_args_flags():
    args = focus_popup.parse_args(["--offline", "--no-delay", "--settings"])
    assert args.offline is True
    assert args.no_delay is True
    assert args.settings is True


def test_version_string_present():
    assert isinstance(focus_popup.__version__, str)
    assert focus_popup.__version__.count(".") >= 1


# --------------------------------------------------------------------------- #
# GUI widget tests
# --------------------------------------------------------------------------- #
@pytest.mark.gui
def test_focus_window_cooldown_blocks_close_until_forced(qtbot, monkeypatch):
    monkeypatch.setattr(focus_popup.QApplication, "quit", lambda: None)
    win = focus_popup.FocusQuoteWindow(
        initial_quote="Закрой. Сделай. Потом смотри.",
        initial_is_ai=False,
        api_key="",
        use_offline=True,
        cooldown_sec=5.0,
    )
    qtbot.addWidget(win)
    win.show()

    assert win.close() is False
    assert win.isVisible() is True

    win.force_close()
    assert win.isVisible() is False


@pytest.mark.gui
def test_focus_window_zero_cooldown_closes_immediately(qtbot, monkeypatch):
    monkeypatch.setattr(focus_popup.QApplication, "quit", lambda: None)
    win = focus_popup.FocusQuoteWindow(
        initial_quote="Закрой. Сделай. Потом смотри.",
        initial_is_ai=False,
        api_key="",
        use_offline=True,
        cooldown_sec=0.0,
    )
    qtbot.addWidget(win)
    win.show()

    assert win.close() is True
    assert win.isVisible() is False


@pytest.mark.gui
@pytest.mark.parametrize(
    ("lang", "expected_action", "expected_source", "expected_unit"),
    [
        ("kk", "Жұмысқа [Esc]", "Кіріктірілген сөз", "с"),
        ("ru", "За работу [Esc]", "Встроенная фраза", "с"),
        ("en", "Back to work [Esc]", "Built-in reminder", "s"),
    ],
)
def test_focus_window_localization(qtbot, monkeypatch, lang, expected_action, expected_source, expected_unit):
    monkeypatch.setattr(focus_popup.QApplication, "quit", lambda: None)
    win = focus_popup.FocusQuoteWindow(
        initial_quote="Test",
        initial_is_ai=False,
        api_key="",
        use_offline=True,
        cooldown_sec=2.0,
        lang=lang,
    )
    qtbot.addWidget(win)
    assert win.action_btn.text() == expected_action
    assert win.source_label.text() == expected_source
    assert win.cooldown_label.text().endswith(f" {expected_unit}")
    assert win.status_label.text() == "FOCUS CHECK"
    win.force_close()


@pytest.mark.gui
def test_focus_window_shared_ai_source_and_instant_refresh_with_safe_sync_stop(qtbot, tmp_path, monkeypatch):
    import contextlib

    monkeypatch.setattr(focus_popup.QApplication, "quit", lambda: None)
    db_path = tmp_path / "focusquote.db"
    quotes_file = tmp_path / "quotes.json"
    quotes_file.write_text('{"ru": [{"text": "Встроенная фраза.", "category": "mantra"}]}', encoding="utf-8")

    store = quote_store.QuoteStore(db_path, quotes_file)
    store.import_builtin_quotes()
    # Insert a shared_ai quote directly and draw it as the initial quote (marks seen=1)
    with contextlib.closing(store._connect()) as conn:
        with conn:
            conn.execute(
                """
                INSERT INTO quotes (id, lang, text, norm_text, source, category, added_at, seen, last_shown_at)
                VALUES ('shared000001', 'ru', 'Вторая общая ИИ-фраза.', 'вторая общая ии фраза', 'shared_ai', 'mantra', '2026-12-07', 0, 0)
                """
            )
    initial = store.next_quote("ru", ai_mode=True, allow_harsh=True)
    assert initial is not None and initial.source == "shared_ai"
    store.add_live_ai_quote("ru", "Первая ИИ-фраза для проверки.", category="mantra", mark_seen=False)

    win = focus_popup.FocusQuoteWindow(
        initial_quote=initial.text,
        initial_is_ai=True,
        api_key="",
        use_offline=False,
        cooldown_sec=0.0,
        lang="ru",
        initial_source="shared_ai",
        remote_updated_at="2026-12-07",
        store=store,
        start_background_sync=True,
        sync_delay_sec=10.0,
    )
    qtbot.addWidget(win)
    win.show()

    assert win.status_label.text() == "FOCUS"
    assert win.source_label.text() == "Обновлено 07.12"

    # Instant refresh without API key must draw next unseen quote from SQLite
    win._on_refresh_clicked()
    assert "Первая ИИ-фраза" in win.quote_label.text()

    # Immediate close while SyncWorker is sleeping must cleanly interrupt & stop thread
    assert win.close() is True
    assert win._sync_worker is not None and not win._sync_worker.isRunning()
