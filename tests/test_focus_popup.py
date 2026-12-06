"""Unit tests for FocusQuote pure-logic helpers.

GUI tests are marked with ``gui`` and skipped automatically when no display /
Qt platform is available (e.g. headless CI without a virtual display).
"""

from __future__ import annotations

import json

import pytest

import focus_popup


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
# quotes.json integrity
# --------------------------------------------------------------------------- #
def test_quotes_file_has_100_unique_entries():
    quotes = json.loads(focus_popup.QUOTES_FILE.read_text(encoding="utf-8"))
    assert isinstance(quotes, list)
    assert len(quotes) == 100
    assert len(set(quotes)) == 100
    assert all(isinstance(q, str) and q.strip() for q in quotes)


# --------------------------------------------------------------------------- #
# load_local_quotes / get_offline_quote
# --------------------------------------------------------------------------- #
def test_load_local_quotes_returns_list():
    quotes = focus_popup.load_local_quotes()
    assert isinstance(quotes, list)
    assert len(quotes) >= 1


def test_get_offline_quote_avoids_immediate_repeat(tmp_path, monkeypatch):
    # Redirect the state file into a temp dir so the test is isolated.
    state_file = tmp_path / "last_quote.txt"
    monkeypatch.setattr(focus_popup, "LAST_QUOTE_FILE", state_file)

    first = focus_popup.get_offline_quote()
    second = focus_popup.get_offline_quote()
    assert first != second  # no immediate repeat

    # The chosen index must be persisted.
    assert state_file.read_text(encoding="utf-8").strip().isdigit()


def test_get_offline_quote_handles_corrupt_state(tmp_path, monkeypatch):
    state_file = tmp_path / "last_quote.txt"
    state_file.write_text("not-an-int", encoding="utf-8")
    monkeypatch.setattr(focus_popup, "LAST_QUOTE_FILE", state_file)

    quote = focus_popup.get_offline_quote()
    assert isinstance(quote, str) and quote


# --------------------------------------------------------------------------- #
# get_quote fallback behaviour
# --------------------------------------------------------------------------- #
def test_get_quote_offline_returns_local(monkeypatch):
    monkeypatch.setattr(focus_popup, "get_offline_quote", lambda: "LOCAL")
    text, is_ai = focus_popup.get_quote(api_key="", use_offline=True)
    assert (text, is_ai) == ("LOCAL", False)


def test_get_quote_falls_back_when_api_fails(monkeypatch):
    monkeypatch.setattr(focus_popup, "fetch_ai_quote", lambda key: None)
    monkeypatch.setattr(focus_popup, "get_offline_quote", lambda: "LOCAL")
    text, is_ai = focus_popup.get_quote(api_key="sk-test", use_offline=False)
    assert (text, is_ai) == ("LOCAL", False)


def test_get_quote_uses_ai_when_available(monkeypatch):
    monkeypatch.setattr(focus_popup, "fetch_ai_quote", lambda key: "AI QUOTE")
    text, is_ai = focus_popup.get_quote(api_key="sk-test", use_offline=False)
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
