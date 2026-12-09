"""FocusQuote CLI entry point and public compatibility exports."""

from __future__ import annotations

import argparse
import os
import sys

from dotenv import load_dotenv
from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import QApplication

from focusquote import __version__, paths
from focusquote.ai_client import (
    MAX_RESPONSE_BYTES,
    QuoteWorker,
    _request_ai_quote,
    clean_ai_quote,
    fetch_ai_quote,
    get_offline_quote,
    get_quote,
    load_local_quotes,
    pick_user_prompt,
)
from focusquote.card_window import FocusQuoteWindow, SyncWorker
from focusquote.paths import (
    AI_PROVIDERS,
    LAST_QUOTE_FILE,
    QUOTES_FILE,
    get_api_key_from_env,
    normalize_provider,
    parse_non_negative_float,
)
from focusquote.win_platform import (
    MUTEX_NAME,
    SETTINGS_MUTEX_NAME,
    acquire_single_instance_mutex,
    release_single_instance_mutex,
    try_acquire_single_instance_mutex,
)
from i18n import normalize_language, parse_bool
from quote_store import QuoteStore

__all__ = [
    "AI_PROVIDERS",
    "FocusQuoteWindow",
    "LAST_QUOTE_FILE",
    "MAX_RESPONSE_BYTES",
    "QApplication",
    "QUOTES_FILE",
    "QuoteWorker",
    "SyncWorker",
    "__version__",
    "_request_ai_quote",
    "clean_ai_quote",
    "fetch_ai_quote",
    "get_api_key_from_env",
    "get_offline_quote",
    "get_quote",
    "load_local_quotes",
    "main",
    "parse_args",
    "parse_non_negative_float",
    "pick_user_prompt",
]


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="FocusQuote anti-procrastination popup")
    parser.add_argument(
        "--offline",
        action="store_true",
        help="Force offline quote mode without calling remote AI sources",
    )
    parser.add_argument(
        "--no-delay",
        action="store_true",
        help="Skip WAKE_DELAY_SEC before background sync",
    )
    parser.add_argument(
        "--settings",
        action="store_true",
        help="Open the FocusQuote settings window",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"FocusQuote {__version__}",
        help="Show the FocusQuote version and exit",
    )
    return parser.parse_args(argv)


def main() -> int:
    load_dotenv(paths.ENV_FILE, override=False)
    args = parse_args()

    mutex_name = SETTINGS_MUTEX_NAME if args.settings else MUTEX_NAME
    active_mutex: list[int | None] = [acquire_single_instance_mutex(mutex_name)]

    def _handoff_to_settings_mutex() -> bool:
        settings_handle, acquired = try_acquire_single_instance_mutex(SETTINGS_MUTEX_NAME)
        if not acquired:
            return False
        old_handle = active_mutex[0]
        active_mutex[0] = settings_handle
        release_single_instance_mutex(old_handle)
        return True

    try:
        app = QApplication(sys.argv)
        app.setQuitOnLastWindowClosed(True)
        if paths.ICON_FILE.is_file():
            app.setWindowIcon(QIcon(str(paths.ICON_FILE)))

        if args.settings:
            from focusquote.settings_ui import SettingsWindow

            settings_window = SettingsWindow()
            settings_window.show_with_fade()
            return app.exec()

        api_key = get_api_key_from_env()
        ai_mode = parse_bool(os.getenv("AI_MODE"), default=True)
        allow_harsh = parse_bool(os.getenv("ALLOW_HARSH_QUOTES"), default=True)
        sync_interval_hours = parse_non_negative_float(os.getenv("SYNC_INTERVAL_HOURS"), 12.0)
        cooldown_sec = parse_non_negative_float(os.getenv("COOLDOWN_SEC"), 3.0)
        wake_delay_sec = parse_non_negative_float(os.getenv("WAKE_DELAY_SEC"), 2.0)
        lang = normalize_language(os.getenv("APP_LANGUAGE"))
        ai_provider = normalize_provider(os.getenv("AI_PROVIDER"))
        proxy_url = os.getenv("AI_PROXY_URL", "").strip()

        store = QuoteStore(paths.DB_FILE, paths.QUOTES_FILE)
        store.import_builtin_quotes()

        did_initial_sync = False
        if ai_mode and not args.offline and store.count_shared_ai(lang) == 0:
            store.sync_from_remote(timeout=2.5)
            did_initial_sync = True

        record = store.next_quote(
            lang,
            ai_mode=(ai_mode and not args.offline),
            allow_harsh=allow_harsh,
        )
        if record is not None:
            initial_quote = record.text
            initial_source = record.source
        else:
            initial_quote = get_offline_quote(lang)
            initial_source = "builtin"

        stats = store.get_stats(lang, allow_harsh=allow_harsh)
        remote_updated_at = str(stats.get("remote_updated_at") or "")

        should_bg_sync = (
            ai_mode
            and not args.offline
            and not did_initial_sync
            and store.needs_sync(sync_interval_hours)
        )
        sync_delay_sec = 0.0 if args.no_delay else wake_delay_sec

        window = FocusQuoteWindow(
            initial_quote=initial_quote,
            initial_is_ai=(initial_source in ("shared_ai", "live_ai")),
            api_key=api_key,
            use_offline=args.offline,
            cooldown_sec=cooldown_sec,
            on_mutex_handoff=_handoff_to_settings_mutex,
            lang=lang,
            allow_harsh=allow_harsh,
            initial_source=initial_source,
            remote_updated_at=remote_updated_at,
            ai_provider=ai_provider,
            proxy_url=proxy_url,
            ai_mode=ai_mode,
            store=store,
            start_background_sync=should_bg_sync,
            sync_delay_sec=sync_delay_sec,
        )
        window.show_with_fade()
        return app.exec()
    finally:
        release_single_instance_mutex(active_mutex[0])


if __name__ == "__main__":
    sys.exit(main())
