"""Main FocusQuote popup card widget and background sync worker."""

from __future__ import annotations

import html
import time
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from PyQt6.QtCore import (
    QEasingCurve,
    QSize,
    Qt,
    QThread,
    QTimer,
    QVariantAnimation,
    pyqtSignal,
)
from PyQt6.QtGui import QKeyEvent
from PyQt6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from focusquote import ai_client, paths, styles
from focusquote.ui_helpers import (
    FramelessCardWindow,
    apply_card_shadow,
    build_gear_icon,
    load_rounded_sticker,
)
from i18n import DEFAULT_LANGUAGE, normalize_language, tr
from quote_store import QuoteStore


class SyncWorker(QThread):
    """Quiet background worker that syncs shared AI quotes into SQLite after wake delay."""

    sync_finished = pyqtSignal(bool, int, str)

    def __init__(
        self,
        db_path: Path,
        quotes_file: Path,
        delay_sec: float = 0.0,
        lang: str = DEFAULT_LANGUAGE,
    ) -> None:
        super().__init__()
        self._db_path = Path(db_path)
        self._quotes_file = Path(quotes_file)
        self._delay_sec = max(0.0, float(delay_sec))
        self._lang = normalize_language(lang)

    def run(self) -> None:
        if self._delay_sec > 0:
            deadline = time.monotonic() + self._delay_sec
            while time.monotonic() < deadline:
                if self.isInterruptionRequested():
                    return
                self.msleep(50)

        if self.isInterruptionRequested():
            return

        store = QuoteStore(self._db_path, self._quotes_file)
        ok, added = store.sync_from_remote(timeout=2.5)
        stats = store.get_stats(self._lang)
        remote_updated_at = str(stats.get("remote_updated_at") or "")
        self.sync_finished.emit(ok, added, remote_updated_at)


class FocusQuoteWindow(FramelessCardWindow):
    """Frameless dark-minimalist popup card centered on the active monitor."""

    def __init__(
        self,
        initial_quote: str,
        initial_is_ai: bool,
        api_key: str,
        use_offline: bool,
        cooldown_sec: float,
        on_open_settings: Callable[[], None] | None = None,
        on_mutex_handoff: Callable[[], bool] | None = None,
        lang: str = DEFAULT_LANGUAGE,
        allow_harsh: bool = True,
        *,
        initial_source: str | None = None,
        remote_updated_at: str = "",
        ai_provider: str = paths.DEFAULT_AI_PROVIDER,
        proxy_url: str = "",
        ai_mode: bool = True,
        store: QuoteStore | None = None,
        start_background_sync: bool = False,
        sync_delay_sec: float = 0.0,
    ) -> None:
        super().__init__()
        self._api_key = api_key
        self._use_offline = use_offline
        self._cooldown_sec = max(0.0, cooldown_sec)
        self._on_open_settings = on_open_settings
        self._on_mutex_handoff = on_mutex_handoff
        self._lang = normalize_language(lang)
        self._allow_harsh = allow_harsh
        self._ai_provider = paths.normalize_provider(ai_provider)
        self._proxy_url = proxy_url
        self._ai_mode = ai_mode
        self._store = store
        self._remote_updated_at = remote_updated_at
        self._opening_settings = False
        self._force_close = False
        self._can_close = self._cooldown_sec <= 0.0
        self._worker: ai_client.QuoteWorker | None = None
        self._sync_worker: SyncWorker | None = None
        self._cooldown_start = time.monotonic()
        self._fade_out_anim: QVariantAnimation | None = None

        resolved_source = initial_source or ("live_ai" if initial_is_ai else "builtin")

        self._setup_window()
        self._build_ui()
        self._apply_quote(initial_quote, resolved_source, remote_updated_at)
        self._update_time_label()
        self._setup_timers()
        self.center_on_active_monitor()

        if start_background_sync and self._store is not None and not self._use_offline and self._ai_mode:
            self._start_sync_worker(sync_delay_sec)

    def _setup_window(self) -> None:
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_QuitOnClose, True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setWindowTitle(tr(self._lang, "window_title"))

    def _build_ui(self) -> None:
        outer_layout = QVBoxLayout(self)
        outer_layout.setContentsMargins(
            self.SHADOW_MARGIN,
            self.SHADOW_MARGIN,
            self.SHADOW_MARGIN,
            self.SHADOW_MARGIN,
        )
        outer_layout.setSpacing(0)

        self.card = QFrame(self)
        self.card.setObjectName("card")
        self.card.setFixedWidth(self.CARD_WIDTH)
        self.card.setStyleSheet(styles.CARD_QSS)

        apply_card_shadow(self.card)
        outer_layout.addWidget(self.card)

        card_layout = QVBoxLayout(self.card)
        card_layout.setContentsMargins(0, 0, 0, 0)
        card_layout.setSpacing(0)

        # 1. Header
        header_widget = QWidget(self.card)
        header_layout = QHBoxLayout(header_widget)
        header_layout.setContentsMargins(28, 18, 28, 18)
        header_layout.setSpacing(8)

        self.status_dot = QFrame(header_widget)
        self.status_dot.setFixedSize(8, 8)
        header_layout.addWidget(self.status_dot, 0, Qt.AlignmentFlag.AlignVCenter)

        self.status_label = QLabel(header_widget)
        self.status_label.setStyleSheet(styles.HEADER_LABEL_QSS)
        header_layout.addWidget(self.status_label, 0, Qt.AlignmentFlag.AlignVCenter)
        header_layout.addStretch(1)

        self.time_label = QLabel(header_widget)
        self.time_label.setStyleSheet(styles.TIME_LABEL_QSS)
        header_layout.addWidget(self.time_label, 0, Qt.AlignmentFlag.AlignVCenter)
        card_layout.addWidget(header_widget)

        # 2. Divider
        divider = QFrame(self.card)
        divider.setFixedHeight(1)
        divider.setStyleSheet(styles.DIVIDER_QSS)
        card_layout.addWidget(divider)

        # 3. Main Body
        body_widget = QWidget(self.card)
        body_layout = QVBoxLayout(body_widget)
        body_layout.setContentsMargins(28, 28, 28, 24)
        body_layout.setSpacing(0)

        sticker_pixmap = load_rounded_sticker()
        self.sticker_label = QLabel(body_widget)
        self.sticker_label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.sticker_label.setStyleSheet(styles.TRANSPARENT_QSS)
        if sticker_pixmap is not None:
            self.sticker_label.setPixmap(sticker_pixmap)
            body_layout.addWidget(self.sticker_label)
            body_layout.addSpacing(18)
        else:
            self.sticker_label.hide()

        self.quote_label = QLabel(body_widget)
        self.quote_label.setWordWrap(True)
        self.quote_label.setTextFormat(Qt.TextFormat.RichText)
        self.quote_label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.quote_label.setStyleSheet(styles.QUOTE_LABEL_QSS)
        body_layout.addWidget(self.quote_label)
        body_layout.addSpacing(10)

        self.source_label = QLabel(body_widget)
        self.source_label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.source_label.setStyleSheet(styles.SOURCE_LABEL_QSS)
        body_layout.addWidget(self.source_label)
        body_layout.addSpacing(24)

        # 4. Bottom Button Bar
        buttons_layout = QHBoxLayout()
        buttons_layout.setContentsMargins(0, 0, 0, 0)
        buttons_layout.setSpacing(8)

        self.refresh_btn = QPushButton("↻", body_widget)
        self.refresh_btn.setFixedSize(44, 44)
        self.refresh_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.refresh_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.refresh_btn.setToolTip(tr(self._lang, "refresh_tooltip"))
        self.refresh_btn.setStyleSheet(styles.ICON_BTN_QSS)
        self.refresh_btn.clicked.connect(self._on_refresh_clicked)
        buttons_layout.addWidget(self.refresh_btn, 0, Qt.AlignmentFlag.AlignVCenter)

        self.settings_btn = QPushButton(body_widget)
        self.settings_btn.setFixedSize(44, 44)
        self.settings_btn.setIcon(build_gear_icon("#FAFAFA"))
        self.settings_btn.setIconSize(QSize(18, 18))
        self.settings_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.settings_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.settings_btn.setToolTip(tr(self._lang, "settings_tooltip"))
        self.settings_btn.setStyleSheet(styles.ICON_BTN_QSS)
        self.settings_btn.clicked.connect(self._on_settings_clicked)
        buttons_layout.addWidget(self.settings_btn, 0, Qt.AlignmentFlag.AlignVCenter)

        buttons_layout.addStretch(1)

        self.action_btn = QPushButton(tr(self._lang, "action_btn"), body_widget)
        self.action_btn.setFixedHeight(44)
        self.action_btn.setAutoDefault(False)
        self.action_btn.setDefault(False)
        self.action_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.action_btn.clicked.connect(self._on_action_clicked)
        buttons_layout.addWidget(self.action_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        body_layout.addLayout(buttons_layout)

        # 5. Cooldown Progress Bar Row
        self.cooldown_row = QWidget(body_widget)
        self.cooldown_row.setStyleSheet(styles.COOLDOWN_ROW_QSS)
        cooldown_outer = QHBoxLayout(self.cooldown_row)
        cooldown_outer.setContentsMargins(0, 16, 0, 0)
        cooldown_outer.setSpacing(8)
        cooldown_outer.addStretch(1)

        self.progress_bar = QProgressBar(self.cooldown_row)
        self.progress_bar.setTextVisible(False)
        self.progress_bar.setRange(0, 1000)
        self.progress_bar.setValue(0)
        self.progress_bar.setFixedSize(130, 4)
        self.progress_bar.setStyleSheet(styles.COOLDOWN_PROGRESS_BAR_QSS)
        cooldown_outer.addWidget(self.progress_bar, 0, Qt.AlignmentFlag.AlignVCenter)

        self.cooldown_label = QLabel(self.cooldown_row)
        self.cooldown_label.setMinimumWidth(36)
        self.cooldown_label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.cooldown_label.setStyleSheet(styles.COOLDOWN_LABEL_QSS)
        cooldown_outer.addWidget(self.cooldown_label, 0, Qt.AlignmentFlag.AlignVCenter)
        cooldown_outer.addStretch(1)

        body_layout.addWidget(self.cooldown_row)
        if self._cooldown_sec <= 0.0:
            self.cooldown_row.hide()

        card_layout.addWidget(body_widget)
        self._apply_action_button_state()

    def _apply_action_button_state(self) -> None:
        if self._can_close:
            self.action_btn.setEnabled(True)
            self.action_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            self.action_btn.setStyleSheet(styles.PRIMARY_PILL_BTN_QSS)
        else:
            self.action_btn.setEnabled(False)
            self.action_btn.setCursor(Qt.CursorShape.ArrowCursor)
            self.action_btn.setStyleSheet(styles.PRIMARY_PILL_BTN_DISABLED_QSS)

    def _setup_timers(self) -> None:
        self._clock_timer = QTimer(self)
        self._clock_timer.setInterval(15_000)
        self._clock_timer.timeout.connect(self._update_time_label)
        self._clock_timer.start()

        self._cooldown_timer = QTimer(self)
        self._cooldown_timer.setInterval(16)
        self._cooldown_timer.timeout.connect(self._tick_cooldown)

        if self._cooldown_sec > 0.0:
            self._cooldown_start = time.monotonic()
            self._tick_cooldown()
            self._cooldown_timer.start()

    def _update_time_label(self) -> None:
        self.time_label.setText(datetime.now().strftime("%H:%M"))

    def _tick_cooldown(self) -> None:
        elapsed = time.monotonic() - self._cooldown_start
        unit = tr(self._lang, "sec_unit")
        if elapsed >= self._cooldown_sec:
            self._cooldown_timer.stop()
            self.progress_bar.setValue(1000)
            self.cooldown_label.setText(f"0 {unit}")
            self._can_close = True
            self._apply_action_button_state()
            self._fade_out_cooldown_row()
            return

        progress = int((elapsed / self._cooldown_sec) * 1000)
        remaining_sec = max(1, int((self._cooldown_sec - elapsed) + 0.999))
        self.progress_bar.setValue(min(1000, max(0, progress)))
        self.cooldown_label.setText(f"{remaining_sec} {unit}")

    def _fade_out_cooldown_row(self) -> None:
        anim = QVariantAnimation(self)
        anim.setDuration(200)
        anim.setStartValue(1.0)
        anim.setEndValue(0.0)
        anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        anim.valueChanged.connect(self._set_cooldown_visual_alpha)
        anim.start()
        self._fade_out_anim = anim

    def _set_cooldown_visual_alpha(self, alpha: float) -> None:
        a = max(0, min(255, int(round(float(alpha) * 255))))
        self.progress_bar.setStyleSheet(styles.cooldown_progress_bar_qss(a))
        self.cooldown_label.setStyleSheet(styles.cooldown_label_qss(a))

    def _format_source_label(self, source: str, remote_updated_at: str = "") -> str:
        if source == "shared_ai":
            short_date = paths.format_short_date(remote_updated_at or self._remote_updated_at)
            if short_date:
                return tr(self._lang, "source_ai_cached", date=short_date)
            return tr(self._lang, "source_ai_shared")
        if source == "live_ai":
            provider_name = paths.get_provider_display_name(self._ai_provider)
            return tr(self._lang, "source_ai_provider", provider=provider_name)
        return tr(self._lang, "source_offline")

    def _apply_quote(self, quote_text: str, source: str, remote_updated_at: str = "") -> None:
        is_ai = source in ("shared_ai", "live_ai")
        dot_color = "#22C55E" if is_ai else "#F59E0B"
        status_text = tr(self._lang, "status_ai") if is_ai else tr(self._lang, "status_offline")
        source_text = self._format_source_label(source, remote_updated_at)

        self.status_dot.setStyleSheet(styles.status_dot_qss(dot_color))
        self.status_label.setText(status_text)
        self.source_label.setText(source_text)
        escaped = html.escape(quote_text)
        self.quote_label.setText(f'<div style="line-height: 132%;">{escaped}</div>')

    def _start_sync_worker(self, delay_sec: float) -> None:
        if self._store is None:
            return
        if self._sync_worker is not None and self._sync_worker.isRunning():
            return
        self._sync_worker = SyncWorker(
            db_path=self._store.db_path,
            quotes_file=self._store.quotes_file or paths.QUOTES_FILE,
            delay_sec=delay_sec,
            lang=self._lang,
        )
        self._sync_worker.sync_finished.connect(self._on_background_sync_finished)
        self._sync_worker.start()

    def _on_background_sync_finished(self, ok: bool, added: int, remote_updated_at: str) -> None:
        if ok and remote_updated_at:
            self._remote_updated_at = remote_updated_at

    def _on_refresh_clicked(self) -> None:
        if self._worker is not None and self._worker.isRunning():
            return

        has_live_ai = not self._use_offline and bool(self._api_key or self._proxy_url)
        if not has_live_ai and self._store is not None:
            record = self._store.next_quote(
                self._lang,
                ai_mode=(self._ai_mode and not self._use_offline),
                allow_harsh=self._allow_harsh,
            )
            if record is not None:
                stats = self._store.get_stats(self._lang, allow_harsh=self._allow_harsh)
                remote_updated = str(stats.get("remote_updated_at") or self._remote_updated_at)
                self._apply_quote(record.text, record.source, remote_updated)
                self.center_on_active_monitor()
                return

        self.refresh_btn.setEnabled(False)
        self._worker = ai_client.QuoteWorker(
            self._api_key,
            self._use_offline,
            lang=self._lang,
            allow_harsh=self._allow_harsh,
            provider=self._ai_provider,
            proxy_url=self._proxy_url,
            db_path=self._store.db_path if self._store is not None else paths.DB_FILE,
            quotes_file=(self._store.quotes_file if self._store is not None else paths.QUOTES_FILE) or paths.QUOTES_FILE,
            ai_mode=self._ai_mode,
        )
        self._worker.quote_details_ready.connect(self._on_quote_refreshed)
        self._worker.finished.connect(self._on_worker_finished)
        self._worker.start()

    def _on_quote_refreshed(self, quote_text: str, source: str, remote_updated_at: str) -> None:
        if remote_updated_at:
            self._remote_updated_at = remote_updated_at
        self._apply_quote(quote_text, source, remote_updated_at)
        self.center_on_active_monitor()

    def _on_worker_finished(self) -> None:
        self.refresh_btn.setEnabled(True)

    def _on_action_clicked(self) -> None:
        if self._can_close:
            self.close()

    def force_close(self) -> None:
        """Close the window bypassing the cooldown guard (used for preview/settings handoff)."""
        self._force_close = True
        self.close()

    def _on_settings_clicked(self) -> None:
        if self._on_open_settings is not None:
            self._on_open_settings()
            return

        if self._on_mutex_handoff is not None and not self._on_mutex_handoff():
            self._force_close = True
            self.close()
            return

        from focusquote.settings_ui import SettingsWindow

        settings_win = SettingsWindow()
        app = QApplication.instance()
        if app is not None:
            app._focusquote_settings_window = settings_win  # type: ignore[attr-defined]
        self._force_close = True
        self._opening_settings = True
        settings_win.show_with_fade()
        self.close()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in (
            Qt.Key.Key_Escape,
            Qt.Key.Key_Return,
            Qt.Key.Key_Enter,
            Qt.Key.Key_Space,
        ):
            if self._can_close:
                self.close()
            event.accept()
            return
        super().keyPressEvent(event)

    def _stop_threads(self) -> None:
        if self._worker is not None:
            try:
                self._worker.quote_details_ready.disconnect(self._on_quote_refreshed)
            except TypeError:
                pass
            try:
                self._worker.finished.disconnect(self._on_worker_finished)
            except TypeError:
                pass
            if self._worker.isRunning():
                self._worker.requestInterruption()
                self._worker.wait(5500)

        if self._sync_worker is not None:
            try:
                self._sync_worker.sync_finished.disconnect(self._on_background_sync_finished)
            except TypeError:
                pass
            if self._sync_worker.isRunning():
                self._sync_worker.requestInterruption()
                self._sync_worker.wait(3500)

    def closeEvent(self, event) -> None:
        if not self._can_close and not self._force_close:
            event.ignore()
            return

        self._clock_timer.stop()
        self._cooldown_timer.stop()
        if self._fade_in_anim is not None:
            self._fade_in_anim.stop()
        if self._fade_out_anim is not None:
            self._fade_out_anim.stop()
        self._stop_threads()
        super().closeEvent(event)
        if not self._opening_settings and self._on_open_settings is None:
            QApplication.quit()
