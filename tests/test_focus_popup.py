"""Unit tests for FocusQuote pure-logic helpers.

GUI tests are marked with ``gui`` and skipped automatically when no display /
Qt platform is available (e.g. headless CI without a virtual display).
"""

from __future__ import annotations

import json

import pytest

import focus_popup
import i18n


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


# --------------------------------------------------------------------------- #
# quotes.json integrity
# --------------------------------------------------------------------------- #
def test_quotes_file_has_100_unique_entries_per_language():
    data = json.loads(focus_popup.QUOTES_FILE.read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    assert set(data.keys()) == {"kk", "ru", "en"}
    for lang, quotes in data.items():
        assert isinstance(quotes, list), lang
        assert len(quotes) == 100, lang
        assert len(set(quotes)) == 100, lang
        assert all(isinstance(q, str) and q.strip() for q in quotes), lang
    # Ensure Kazakh quotes actually contain Kazakh-specific letters
    kk_joined = " ".join(data["kk"])
    assert any(ch in kk_joined for ch in "әіңғүұқөһ")


# --------------------------------------------------------------------------- #
# load_local_quotes / get_offline_quote
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("lang", ["kk", "ru", "en"])
def test_load_local_quotes_returns_100_for_each_language(lang):
    quotes = focus_popup.load_local_quotes(lang)
    assert isinstance(quotes, list)
    assert len(quotes) == 100


def test_load_local_quotes_supports_legacy_list_format(tmp_path, monkeypatch):
    legacy = tmp_path / "quotes.json"
    legacy.write_text('["One", "Two"]', encoding="utf-8")
    monkeypatch.setattr(focus_popup, "QUOTES_FILE", legacy)
    assert focus_popup.load_local_quotes("kk") == ["One", "Two"]


def test_get_offline_quote_avoids_immediate_repeat(tmp_path, monkeypatch):
    # Redirect the state file into a temp dir so the test is isolated.
    state_file = tmp_path / "last_quote.txt"
    monkeypatch.setattr(focus_popup, "LAST_QUOTE_FILE", state_file)

    first = focus_popup.get_offline_quote("kk")
    second = focus_popup.get_offline_quote("kk")
    assert first != second  # no immediate repeat

    # The chosen index must be persisted.
    assert state_file.read_text(encoding="utf-8").strip().isdigit()


def test_get_offline_quote_handles_corrupt_state(tmp_path, monkeypatch):
    state_file = tmp_path / "last_quote.txt"
    state_file.write_text("not-an-int", encoding="utf-8")
    monkeypatch.setattr(focus_popup, "LAST_QUOTE_FILE", state_file)

    quote = focus_popup.get_offline_quote("en")
    assert isinstance(quote, str) and quote


# --------------------------------------------------------------------------- #
# pick_user_prompt & get_quote fallback behaviour
# --------------------------------------------------------------------------- #
def test_pick_user_prompt_excludes_harsh_when_disabled(monkeypatch):
    seen_prompts: list[str] = []

    def fake_choices(prompts, weights, k):
        seen_prompts.extend(prompts)
        return [prompts[0]]

    monkeypatch.setattr(focus_popup.random, "choices", fake_choices)
    focus_popup.pick_user_prompt(lang="ru", allow_harsh=False)
    assert len(seen_prompts) == 4
    assert all("пинок" not in p for p in seen_prompts)


def test_get_quote_offline_returns_local(monkeypatch):
    monkeypatch.setattr(focus_popup, "get_offline_quote", lambda **kwargs: "LOCAL")
    text, is_ai = focus_popup.get_quote(api_key="", use_offline=True, lang="kk")
    assert (text, is_ai) == ("LOCAL", False)


def test_get_quote_falls_back_when_api_fails(monkeypatch):
    monkeypatch.setattr(focus_popup, "fetch_ai_quote", lambda key, **kwargs: None)
    monkeypatch.setattr(focus_popup, "get_offline_quote", lambda **kwargs: "LOCAL")
    text, is_ai = focus_popup.get_quote(api_key="sk-test", use_offline=False, lang="en")
    assert (text, is_ai) == ("LOCAL", False)


def test_get_quote_uses_ai_when_available(monkeypatch):
    monkeypatch.setattr(focus_popup, "fetch_ai_quote", lambda key, **kwargs: "AI QUOTE")
    text, is_ai = focus_popup.get_quote(api_key="sk-test", use_offline=False, lang="kk")
    assert (text, is_ai) == ("AI QUOTE", True)


def test_fetch_ai_quote_rejects_non_ascii_key(monkeypatch):
    called = False

    def fake_post(*args, **kwargs):
        nonlocal called
        called = True
        raise AssertionError("requests.post should not be called for non-ASCII keys")

    monkeypatch.setattr(focus_popup.requests, "post", fake_post)
    assert focus_popup.fetch_ai_quote("sk-ключ") is None
    assert called is False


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
        ("en", "Back to work [Esc]", "Built-in quote", "s"),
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
    win.force_close()
