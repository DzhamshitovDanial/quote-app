"""Frameless dark-minimalist settings window for FocusQuote."""

from __future__ import annotations

import shutil
import sqlite3
from pathlib import Path

from PyQt6.QtCore import (
    QEasingCurve,
    QRectF,
    Qt,
    QThread,
    QTimer,
    QVariantAnimation,
    pyqtProperty,
    pyqtSignal,
)
from PyQt6.QtGui import (
    QColor,
    QIcon,
    QKeyEvent,
    QPainter,
    QPen,
    QPixmap,
)
from PyQt6.QtWidgets import (
    QAbstractButton,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from focusquote import paths, styles, win_platform
from focusquote.ui_helpers import FramelessCardWindow, apply_card_shadow
from i18n import (
    DEFAULT_LANGUAGE,
    LANGUAGE_LABELS,
    SUPPORTED_LANGUAGES,
    normalize_language,
    parse_bool,
    tr,
)
from quote_store import QuoteStore


class ManualSyncWorker(QThread):
    """Run an on-demand sync from the shared AI quotes database."""

    completed = pyqtSignal(bool, int)

    def __init__(self, db_path: Path, quotes_file: Path) -> None:
        super().__init__()
        self._db_path = Path(db_path)
        self._quotes_file = Path(quotes_file)

    def run(self) -> None:
        store = QuoteStore(self._db_path, self._quotes_file)
        store.import_builtin_quotes()
        ok, added = store.sync_from_remote(timeout=5.0)
        self.completed.emit(ok, added)


class ToggleSwitch(QAbstractButton):
    """Smooth Apple/Linear pill toggle switch painted without nested QGraphicsEffects."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setCheckable(True)
        self.setFixedSize(44, 24)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._offset = 1.0 if self.isChecked() else 0.0
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(140)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.valueChanged.connect(self._on_anim_value)
        self.toggled.connect(self._animate_to_state)

    def get_offset(self) -> float:
        return self._offset

    def set_offset(self, value: float) -> None:
        self._offset = float(value)
        self.update()

    offset = pyqtProperty(float, fget=get_offset, fset=set_offset)

    def _on_anim_value(self, value: float) -> None:
        self._offset = float(value)
        self.update()

    def _animate_to_state(self, checked: bool) -> None:
        self._anim.stop()
        self._anim.setStartValue(self._offset)
        self._anim.setEndValue(1.0 if checked else 0.0)
        self._anim.start()

    def set_checked_instant(self, checked: bool) -> None:
        self._anim.stop()
        self.blockSignals(True)
        self.setChecked(checked)
        self.blockSignals(False)
        self._offset = 1.0 if checked else 0.0
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        rect = QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0)
        radius = rect.height() / 2.0

        if not self.isEnabled():
            track_color = QColor("#27272A")
            border_color = QColor("#3F3F46")
            thumb_color = QColor("#A1A1AA")
        elif self._offset > 0.5:
            track_color = QColor("#22C55E")
            border_color = QColor("#22C55E")
            thumb_color = QColor("#FAFAFA")
        else:
            track_color = QColor("#27272A")
            border_color = QColor("#3F3F46")
            thumb_color = QColor("#FAFAFA")

        painter.setPen(QPen(border_color, 1.0))
        painter.setBrush(track_color)
        painter.drawRoundedRect(rect, radius, radius)

        thumb_size = 18.0
        min_x = 3.0
        max_x = self.width() - thumb_size - 3.0
        thumb_x = min_x + (max_x - min_x) * self._offset
        thumb_y = (self.height() - thumb_size) / 2.0

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(thumb_color)
        painter.drawEllipse(QRectF(thumb_x, thumb_y, thumb_size, thumb_size))
        painter.end()


class SettingsWindow(FramelessCardWindow):
    """Frameless dark-minimalist settings window for FocusQuote."""

    def __init__(self) -> None:
        super().__init__()
        self._lang = DEFAULT_LANGUAGE
        self._ai_mode = True
        self._ai_provider = paths.DEFAULT_AI_PROVIDER
        self._api_key = ""
        self._proxy_url = ""
        self._autostart_enabled = False
        self._autostart_error = ""
        self._autostart_applying = False
        self._task_worker: win_platform.TaskToggleWorker | None = None
        self._sync_worker: ManualSyncWorker | None = None
        self._preview_worker = None
        self._preview_window = None
        self.lang_buttons: dict[str, QPushButton] = {}

        self._toast_timer = QTimer(self)
        self._toast_timer.setSingleShot(True)
        self._toast_timer.setInterval(2200)
        self._toast_timer.timeout.connect(self._hide_toast)

        self._setup_window()
        self._build_ui()
        self._load_state()
        self.center_on_active_monitor()

    def _setup_window(self) -> None:
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_QuitOnClose, True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setWindowTitle(tr(self._lang, "settings_window_title"))
        if paths.ICON_FILE.is_file():
            self.setWindowIcon(QIcon(str(paths.ICON_FILE)))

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
        self.card.setObjectName("settingsCard")
        self.card.setFixedWidth(self.CARD_WIDTH)
        self.card.setStyleSheet(styles.SETTINGS_CARD_QSS)

        apply_card_shadow(self.card)
        outer_layout.addWidget(self.card)

        card_layout = QVBoxLayout(self.card)
        card_layout.setContentsMargins(0, 0, 0, 0)
        card_layout.setSpacing(0)

        # 1. Header
        header = QWidget(self.card)
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(28, 15, 20, 15)
        header_layout.setSpacing(8)

        header_dot = QFrame(header)
        header_dot.setFixedSize(8, 8)
        header_dot.setStyleSheet(styles.status_dot_qss("#A1A1AA"))
        header_layout.addWidget(header_dot, 0, Qt.AlignmentFlag.AlignVCenter)

        self.header_title_label = QLabel(tr(self._lang, "settings_header"), header)
        self.header_title_label.setStyleSheet(styles.HEADER_LABEL_QSS)
        header_layout.addWidget(self.header_title_label, 0, Qt.AlignmentFlag.AlignVCenter)
        header_layout.addStretch(1)

        self.close_btn = QPushButton("×", header)
        self.close_btn.setFixedSize(32, 32)
        self.close_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.close_btn.setToolTip(tr(self._lang, "close_tooltip"))
        self.close_btn.setStyleSheet(styles.SETTINGS_CLOSE_BTN_QSS)
        self.close_btn.clicked.connect(self.close)
        header_layout.addWidget(self.close_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        card_layout.addWidget(header)

        # 2. Divider
        divider = QFrame(self.card)
        divider.setFixedHeight(1)
        divider.setStyleSheet(styles.DIVIDER_QSS)
        card_layout.addWidget(divider)

        # 3. Body
        body = QWidget(self.card)
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(28, 16, 28, 20)
        body_layout.setSpacing(0)

        # Language segmented switch
        self.language_section_label = self._make_section_label(tr(self._lang, "language_label"), body)
        body_layout.addWidget(self.language_section_label)
        body_layout.addSpacing(6)

        lang_box = QFrame(body)
        lang_box.setObjectName("langSwitch")
        lang_box.setStyleSheet(styles.LANG_SWITCH_QSS)
        lang_layout = QHBoxLayout(lang_box)
        lang_layout.setContentsMargins(3, 3, 3, 3)
        lang_layout.setSpacing(4)

        for code in SUPPORTED_LANGUAGES:
            btn = QPushButton(LANGUAGE_LABELS[code], lang_box)
            btn.setCheckable(True)
            btn.setFixedHeight(32)
            btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _checked=False, c=code: self.set_language(c))
            self.lang_buttons[code] = btn
            lang_layout.addWidget(btn, 1)

        body_layout.addWidget(lang_box)
        body_layout.addSpacing(12)

        # Autostart card
        autostart_card = QFrame(body)
        autostart_card.setObjectName("autostartBox")
        autostart_card.setStyleSheet(styles.settings_box_qss("autostartBox"))
        autostart_layout = QHBoxLayout(autostart_card)
        autostart_layout.setContentsMargins(16, 11, 16, 11)
        autostart_layout.setSpacing(12)

        autostart_text_col = QVBoxLayout()
        autostart_text_col.setContentsMargins(0, 0, 0, 0)
        autostart_text_col.setSpacing(4)

        self.autostart_title_label = QLabel(tr(self._lang, "autostart_title"), autostart_card)
        self.autostart_title_label.setStyleSheet(styles.CARD_TITLE_LABEL_QSS)
        autostart_text_col.addWidget(self.autostart_title_label)

        status_row = QHBoxLayout()
        status_row.setContentsMargins(0, 0, 0, 0)
        status_row.setSpacing(7)

        self.autostart_dot = QFrame(autostart_card)
        self.autostart_dot.setFixedSize(8, 8)
        status_row.addWidget(self.autostart_dot, 0, Qt.AlignmentFlag.AlignVCenter)

        self.autostart_status_label = QLabel(autostart_card)
        self.autostart_status_label.setWordWrap(True)
        self.autostart_status_label.setStyleSheet(styles.CARD_DESC_LABEL_QSS)
        status_row.addWidget(self.autostart_status_label, 1, Qt.AlignmentFlag.AlignVCenter)
        autostart_text_col.addLayout(status_row)

        autostart_layout.addLayout(autostart_text_col, 1)

        self.autostart_toggle = ToggleSwitch(autostart_card)
        self.autostart_toggle.toggled.connect(self._on_autostart_toggled)
        autostart_layout.addWidget(self.autostart_toggle, 0, Qt.AlignmentFlag.AlignVCenter)

        body_layout.addWidget(autostart_card)
        body_layout.addSpacing(10)

        # Quote library card (live SQLite stats + Update button)
        ai_card = QFrame(body)
        ai_card.setObjectName("aiModeBox")
        ai_card.setStyleSheet(styles.settings_box_qss("aiModeBox"))
        ai_card_layout = QHBoxLayout(ai_card)
        ai_card_layout.setContentsMargins(16, 11, 16, 11)
        ai_card_layout.setSpacing(12)

        quotes_text_col = QVBoxLayout()
        quotes_text_col.setContentsMargins(0, 0, 0, 0)
        quotes_text_col.setSpacing(3)

        self.ai_mode_title_label = QLabel(tr(self._lang, "ai_mode_title"), ai_card)
        self.ai_mode_title_label.setStyleSheet(styles.CARD_TITLE_LABEL_QSS)
        quotes_text_col.addWidget(self.ai_mode_title_label)

        self.ai_stats_label = QLabel(ai_card)
        self.ai_stats_label.setWordWrap(True)
        self.ai_stats_label.setStyleSheet(styles.CARD_DESC_LABEL_QSS)
        quotes_text_col.addWidget(self.ai_stats_label)
        ai_card_layout.addLayout(quotes_text_col, 1)

        self.sync_now_btn = QPushButton(tr(self._lang, "refresh_now_btn"), ai_card)
        self.sync_now_btn.setFixedHeight(32)
        self.sync_now_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.sync_now_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.sync_now_btn.setStyleSheet(
            styles.secondary_btn_qss(padding="0 12px", radius=8, color="#FAFAFA", weight=600)
        )
        self.sync_now_btn.clicked.connect(self._on_sync_now_clicked)
        ai_card_layout.addWidget(self.sync_now_btn, 0, Qt.AlignmentFlag.AlignVCenter)

        body_layout.addWidget(ai_card)
        body_layout.addSpacing(10)

        # Harsh quotes toggle card
        harsh_card = QFrame(body)
        harsh_card.setObjectName("harshBox")
        harsh_card.setStyleSheet(styles.settings_box_qss("harshBox"))
        harsh_layout = QHBoxLayout(harsh_card)
        harsh_layout.setContentsMargins(16, 11, 16, 11)
        harsh_layout.setSpacing(12)

        harsh_text_col = QVBoxLayout()
        harsh_text_col.setContentsMargins(0, 0, 0, 0)
        harsh_text_col.setSpacing(3)

        self.harsh_title_label = QLabel(tr(self._lang, "harsh_title"), harsh_card)
        self.harsh_title_label.setStyleSheet(styles.CARD_TITLE_LABEL_QSS)
        harsh_text_col.addWidget(self.harsh_title_label)

        self.harsh_desc_label = QLabel(tr(self._lang, "harsh_desc_on"), harsh_card)
        self.harsh_desc_label.setWordWrap(True)
        self.harsh_desc_label.setStyleSheet(styles.CARD_DESC_LABEL_QSS)
        harsh_text_col.addWidget(self.harsh_desc_label)
        harsh_layout.addLayout(harsh_text_col, 1)

        self.harsh_toggle = ToggleSwitch(harsh_card)
        self.harsh_toggle.toggled.connect(self._on_harsh_toggled)
        harsh_layout.addWidget(self.harsh_toggle, 0, Qt.AlignmentFlag.AlignVCenter)

        body_layout.addWidget(harsh_card)
        body_layout.addSpacing(12)

        # Timers (2 columns)
        timers_row = QHBoxLayout()
        timers_row.setContentsMargins(0, 0, 0, 0)
        timers_row.setSpacing(12)

        cooldown_col = QVBoxLayout()
        cooldown_col.setContentsMargins(0, 0, 0, 0)
        cooldown_col.setSpacing(6)
        self.cooldown_section_label = self._make_section_label(tr(self._lang, "cooldown_label"), body)
        cooldown_col.addWidget(self.cooldown_section_label)
        self.cooldown_spin = self._make_spinbox(body)
        cooldown_col.addWidget(self.cooldown_spin)

        wake_col = QVBoxLayout()
        wake_col.setContentsMargins(0, 0, 0, 0)
        wake_col.setSpacing(6)
        self.wake_delay_section_label = self._make_section_label(tr(self._lang, "wake_delay_label"), body)
        wake_col.addWidget(self.wake_delay_section_label)
        self.wake_delay_spin = self._make_spinbox(body)
        wake_col.addWidget(self.wake_delay_spin)

        timers_row.addLayout(cooldown_col, 1)
        timers_row.addLayout(wake_col, 1)
        body_layout.addLayout(timers_row)
        body_layout.addSpacing(12)

        # Sticker picker
        self.sticker_section_label = self._make_section_label(tr(self._lang, "sticker_label"), body)
        body_layout.addWidget(self.sticker_section_label)
        body_layout.addSpacing(6)

        sticker_row = QHBoxLayout()
        sticker_row.setContentsMargins(0, 0, 0, 0)
        sticker_row.setSpacing(8)

        self.sticker_name_label = QLabel(body)
        self.sticker_name_label.setStyleSheet(styles.STICKER_LABEL_QSS)
        sticker_row.addWidget(self.sticker_name_label, 1)

        self.choose_sticker_btn = QPushButton(tr(self._lang, "choose_sticker_btn"), body)
        self.choose_sticker_btn.setFixedHeight(36)
        self.choose_sticker_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.choose_sticker_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.choose_sticker_btn.setStyleSheet(
            styles.secondary_btn_qss(padding="0 14px", radius=10, color="#FAFAFA")
        )
        self.choose_sticker_btn.clicked.connect(self._on_choose_sticker)
        sticker_row.addWidget(self.choose_sticker_btn)

        self.remove_sticker_btn = QPushButton(tr(self._lang, "remove_sticker_btn"), body)
        self.remove_sticker_btn.setFixedHeight(36)
        self.remove_sticker_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.remove_sticker_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.remove_sticker_btn.setStyleSheet(styles.REMOVE_STICKER_BTN_QSS)
        self.remove_sticker_btn.clicked.connect(self._on_remove_sticker)
        sticker_row.addWidget(self.remove_sticker_btn)

        body_layout.addLayout(sticker_row)
        body_layout.addSpacing(16)

        # Bottom action bar
        bottom_row = QHBoxLayout()
        bottom_row.setContentsMargins(0, 0, 0, 0)
        bottom_row.setSpacing(10)

        self.test_btn = QPushButton(tr(self._lang, "test_btn"), body)
        self.test_btn.setFixedHeight(44)
        self.test_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.test_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.test_btn.setStyleSheet(
            styles.secondary_btn_qss(padding="0 18px", radius=10, color="#FAFAFA", weight=600)
        )
        self.test_btn.clicked.connect(self._on_test_window)
        bottom_row.addWidget(self.test_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        bottom_row.addStretch(1)

        self.toast_label = QLabel(tr(self._lang, "saved_toast"), body)
        self.toast_label.setStyleSheet(styles.toast_label_qss("#22C55E"))
        self.toast_label.hide()
        bottom_row.addWidget(self.toast_label, 0, Qt.AlignmentFlag.AlignVCenter)

        self.save_btn = QPushButton(tr(self._lang, "save_btn"), body)
        self.save_btn.setFixedHeight(44)
        self.save_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.save_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.save_btn.setStyleSheet(styles.PRIMARY_PILL_BTN_QSS)
        self.save_btn.clicked.connect(self._on_save_clicked)
        bottom_row.addWidget(self.save_btn, 0, Qt.AlignmentFlag.AlignVCenter)

        body_layout.addLayout(bottom_row)
        card_layout.addWidget(body)
        self._apply_lang_button_styles()

    def _make_section_label(self, text: str, parent: QWidget) -> QLabel:
        label = QLabel(text, parent)
        label.setStyleSheet(styles.SECTION_LABEL_QSS)
        return label

    def _make_spinbox(self, parent: QWidget) -> QSpinBox:
        spin = QSpinBox(parent)
        spin.setRange(0, 15)
        spin.setSuffix(f" {tr(self._lang, 'sec_unit')}")
        spin.setFixedHeight(40)
        spin.setStyleSheet(styles.SPINBOX_QSS)
        return spin

    def _apply_lang_button_styles(self) -> None:
        for code, btn in self.lang_buttons.items():
            is_active = code == self._lang
            btn.setChecked(is_active)
            btn.setStyleSheet(styles.segmented_btn_qss(is_active))

    def set_language(self, lang: str) -> None:
        """Switch UI language immediately without restarting."""
        self._lang = normalize_language(lang)
        self._apply_lang_button_styles()
        self._retranslate_ui()
        self.adjustSize()

    def _refresh_ai_stats_label(self) -> None:
        sync_running = self._sync_worker is not None and self._sync_worker.isRunning()
        self.sync_now_btn.setEnabled(not sync_running)

        try:
            store = QuoteStore(paths.DB_FILE, paths.QUOTES_FILE)
            store.import_builtin_quotes()
            stats = store.get_stats(self._lang, allow_harsh=self.harsh_toggle.isChecked())
        except (OSError, sqlite3.Error):
            stats = {"total": 0, "unseen": 0, "remote_updated_at": ""}

        total = int(stats.get("total") or 0)
        unseen = int(stats.get("unseen") or 0)
        short_date = paths.format_short_date(str(stats.get("remote_updated_at") or ""))
        if short_date:
            text = tr(self._lang, "ai_stats_with_date", total=total, unseen=unseen, date=short_date)
        else:
            text = tr(self._lang, "ai_stats_no_date", total=total, unseen=unseen)
        self.ai_stats_label.setText(text)

    def _retranslate_ui(self) -> None:
        self.setWindowTitle(tr(self._lang, "settings_window_title"))
        self.header_title_label.setText(tr(self._lang, "settings_header"))
        self.close_btn.setToolTip(tr(self._lang, "close_tooltip"))
        self.language_section_label.setText(tr(self._lang, "language_label"))
        self.autostart_title_label.setText(tr(self._lang, "autostart_title"))
        self._apply_autostart_label(self._autostart_enabled, self._autostart_error)

        self.ai_mode_title_label.setText(tr(self._lang, "ai_mode_title"))
        sync_running = self._sync_worker is not None and self._sync_worker.isRunning()
        self.sync_now_btn.setText(tr(self._lang, "syncing_btn" if sync_running else "refresh_now_btn"))
        self._refresh_ai_stats_label()

        self.harsh_title_label.setText(tr(self._lang, "harsh_title"))
        self._update_harsh_desc_label(self.harsh_toggle.isChecked())

        self.cooldown_section_label.setText(tr(self._lang, "cooldown_label"))
        self.wake_delay_section_label.setText(tr(self._lang, "wake_delay_label"))
        sec_suffix = f" {tr(self._lang, 'sec_unit')}"
        self.cooldown_spin.setSuffix(sec_suffix)
        self.wake_delay_spin.setSuffix(sec_suffix)

        self.sticker_section_label.setText(tr(self._lang, "sticker_label"))
        self.choose_sticker_btn.setText(tr(self._lang, "choose_sticker_btn"))
        self.remove_sticker_btn.setText(tr(self._lang, "remove_sticker_btn"))
        self._refresh_sticker_status()

        is_loading = self._preview_worker is not None and self._preview_worker.isRunning()
        self.test_btn.setText(tr(self._lang, "loading_btn" if is_loading else "test_btn"))
        self.save_btn.setText(tr(self._lang, "save_btn"))

    def _on_sync_now_clicked(self) -> None:
        if self._sync_worker is not None and self._sync_worker.isRunning():
            return
        self.sync_now_btn.setEnabled(False)
        self.sync_now_btn.setText(tr(self._lang, "syncing_btn"))
        self._sync_worker = ManualSyncWorker(paths.DB_FILE, paths.QUOTES_FILE)
        self._sync_worker.completed.connect(self._on_sync_now_finished)
        self._sync_worker.start()

    def _on_sync_now_finished(self, ok: bool, added: int) -> None:
        self.sync_now_btn.setText(tr(self._lang, "refresh_now_btn"))
        self._refresh_ai_stats_label()
        if not ok:
            self._show_toast(tr(self._lang, "sync_failed_toast"), is_error=True)
        elif added > 0:
            self._show_toast(tr(self._lang, "sync_added_toast", count=added))
        else:
            self._show_toast(tr(self._lang, "sync_up_to_date_toast"))

    def _update_harsh_desc_label(self, enabled: bool) -> None:
        key = "harsh_desc_on" if enabled else "harsh_desc_off"
        self.harsh_desc_label.setText(tr(self._lang, key))

    def _on_harsh_toggled(self, checked: bool) -> None:
        self._update_harsh_desc_label(checked)
        self._refresh_ai_stats_label()

    def _load_state(self) -> None:
        config = paths.read_env_config()
        self._lang = normalize_language(config["APP_LANGUAGE"])
        self._ai_mode = parse_bool(config["AI_MODE"], default=True)
        self._ai_provider = paths.normalize_provider(config["AI_PROVIDER"])
        self._api_key = config["AI_API_KEY"]
        self._proxy_url = config["AI_PROXY_URL"]
        self.harsh_toggle.set_checked_instant(parse_bool(config["ALLOW_HARSH_QUOTES"], default=True))
        self.cooldown_spin.setValue(int(config["COOLDOWN_SEC"]))
        self.wake_delay_spin.setValue(int(config["WAKE_DELAY_SEC"]))
        self._apply_lang_button_styles()
        self.refresh_autostart_status()
        self._retranslate_ui()

    def refresh_autostart_status(self) -> None:
        enabled = win_platform.is_autostart_enabled()
        self.autostart_toggle.set_checked_instant(enabled)
        self._apply_autostart_label(enabled)

    def _apply_autostart_label(self, enabled: bool, error_msg: str = "") -> None:
        self._autostart_enabled = enabled
        self._autostart_error = error_msg

        if self._autostart_applying:
            self.autostart_dot.setStyleSheet(styles.status_dot_qss("#F59E0B"))
            self.autostart_status_label.setText(tr(self._lang, "autostart_applying"))
            self.autostart_status_label.setStyleSheet(styles.autostart_status_label_qss("#A1A1AA"))
            return

        if error_msg:
            self.autostart_dot.setStyleSheet(styles.status_dot_qss("#EF4444"))
            self.autostart_status_label.setText(error_msg)
            self.autostart_status_label.setStyleSheet(styles.autostart_status_label_qss("#EF4444"))
            return

        if enabled:
            self.autostart_dot.setStyleSheet(styles.status_dot_qss("#22C55E"))
            self.autostart_status_label.setText(tr(self._lang, "autostart_on"))
            self.autostart_status_label.setStyleSheet(styles.autostart_status_label_qss("#A1A1AA"))
        else:
            self.autostart_dot.setStyleSheet(styles.status_dot_qss("#71717A"))
            self.autostart_status_label.setText(tr(self._lang, "autostart_off"))
            self.autostart_status_label.setStyleSheet(styles.autostart_status_label_qss("#71717A"))

    def _on_autostart_toggled(self, checked: bool) -> None:
        if self._task_worker is not None and self._task_worker.isRunning():
            return
        self._autostart_applying = True
        self.autostart_toggle.setEnabled(False)
        self._apply_autostart_label(self._autostart_enabled)

        self._task_worker = win_platform.TaskToggleWorker(checked, lang=self._lang)
        self._task_worker.completed.connect(self._on_task_toggle_finished)
        self._task_worker.start()

    def _on_task_toggle_finished(self, actual_enabled: bool, error_msg: str) -> None:
        self._autostart_applying = False
        self.autostart_toggle.setEnabled(True)
        self.autostart_toggle.set_checked_instant(actual_enabled)
        self._apply_autostart_label(actual_enabled, error_msg)

    def _refresh_sticker_status(self) -> None:
        sticker = paths.get_current_sticker_path()
        if sticker is not None:
            self.sticker_name_label.setText(sticker.name)
            self.sticker_name_label.setStyleSheet(styles.STICKER_ACTIVE_LABEL_QSS)
            self.remove_sticker_btn.setEnabled(True)
        else:
            self.sticker_name_label.setText(tr(self._lang, "sticker_none"))
            self.sticker_name_label.setStyleSheet(styles.STICKER_LABEL_QSS)
            self.remove_sticker_btn.setEnabled(False)

    def _on_choose_sticker(self) -> None:
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            tr(self._lang, "sticker_dialog_title"),
            str(paths.BASE_DIR),
            tr(self._lang, "sticker_dialog_filter"),
        )
        if not file_path:
            return

        src = Path(file_path)
        if QPixmap(str(src)).isNull():
            self._show_toast(tr(self._lang, "sticker_err_invalid"), is_error=True)
            return

        ext = src.suffix.lower()
        target_name = "sticker.png" if ext == ".png" else "sticker.jpg"
        other_name = "sticker.jpg" if target_name == "sticker.png" else "sticker.png"
        target = paths.ASSETS_DIR / target_name

        try:
            paths.ASSETS_DIR.mkdir(parents=True, exist_ok=True)
            if src.resolve() == target.resolve():
                self._refresh_sticker_status()
                return
            shutil.copy2(src, target)
            other_path = paths.ASSETS_DIR / other_name
            if other_path.exists():
                other_path.unlink()
        except OSError:
            self._show_toast(tr(self._lang, "sticker_err_save"), is_error=True)
            return

        self._refresh_sticker_status()

    def _on_remove_sticker(self) -> None:
        try:
            for old_name in ("sticker.png", "sticker.jpg"):
                old_path = paths.ASSETS_DIR / old_name
                if old_path.exists():
                    old_path.unlink()
        except OSError:
            self._show_toast(tr(self._lang, "sticker_err_remove"), is_error=True)
            return
        self._refresh_sticker_status()

    def _on_save_clicked(self) -> None:
        try:
            paths.save_env_config(
                api_key=self._api_key,
                cooldown_sec=self.cooldown_spin.value(),
                wake_delay_sec=self.wake_delay_spin.value(),
                app_language=self._lang,
                allow_harsh_quotes=self.harsh_toggle.isChecked(),
                ai_mode=self._ai_mode,
                ai_provider=self._ai_provider,
                ai_proxy_url=self._proxy_url,
            )
        except OSError:
            self._show_toast(tr(self._lang, "save_err_toast"), is_error=True)
            return
        self._show_toast(tr(self._lang, "saved_toast"))

    def _show_toast(self, text: str, is_error: bool = False) -> None:
        color = "#EF4444" if is_error else "#22C55E"
        self.toast_label.setStyleSheet(styles.toast_label_qss(color))
        self.toast_label.setText(text)
        self.toast_label.show()
        self._toast_timer.start()

    def _hide_toast(self) -> None:
        self.toast_label.hide()

    def _on_test_window(self) -> None:
        if self._preview_worker is not None and self._preview_worker.isRunning():
            return

        api_key = self._api_key
        proxy_url = self._proxy_url
        ai_mode = self._ai_mode
        allow_harsh = self.harsh_toggle.isChecked()

        # Instant preview from SQLite when offline or no personal live API key/proxy is configured
        if not ai_mode or (not api_key and not proxy_url):
            store = QuoteStore(paths.DB_FILE, paths.QUOTES_FILE)
            store.import_builtin_quotes()
            record = store.next_quote(self._lang, ai_mode=ai_mode, allow_harsh=allow_harsh)
            stats = store.get_stats(self._lang, allow_harsh=allow_harsh)
            remote_updated = str(stats.get("remote_updated_at") or "")
            if record is not None:
                self._open_preview_window(record.text, record.source, remote_updated, store=store)
                self._refresh_ai_stats_label()
                return

        from focusquote import ai_client

        self.test_btn.setEnabled(False)
        self.test_btn.setText(tr(self._lang, "loading_btn"))
        self._preview_worker = ai_client.QuoteWorker(
            api_key=api_key,
            use_offline=not ai_mode,
            lang=self._lang,
            allow_harsh=allow_harsh,
            provider=self._ai_provider,
            proxy_url=proxy_url,
            db_path=paths.DB_FILE,
            quotes_file=paths.QUOTES_FILE,
            ai_mode=ai_mode,
        )
        self._preview_worker.quote_details_ready.connect(self._on_preview_quote_ready)
        self._preview_worker.finished.connect(self._on_preview_worker_finished)
        self._preview_worker.start()

    def _on_preview_worker_finished(self) -> None:
        self.test_btn.setEnabled(True)
        self.test_btn.setText(tr(self._lang, "test_btn"))
        self._refresh_ai_stats_label()

    def _open_preview_window(
        self,
        quote_text: str,
        source: str,
        remote_updated_at: str,
        *,
        store: QuoteStore | None = None,
    ) -> None:
        from focusquote.card_window import FocusQuoteWindow

        if self._preview_window is not None:
            self._preview_window.force_close()

        api_key = self._api_key
        proxy_url = self._proxy_url
        is_ai = source in ("shared_ai", "live_ai")
        self._preview_window = FocusQuoteWindow(
            initial_quote=quote_text,
            initial_is_ai=is_ai,
            api_key=api_key,
            use_offline=not self._ai_mode,
            cooldown_sec=float(self.cooldown_spin.value()),
            on_open_settings=self._focus_from_preview,
            lang=self._lang,
            allow_harsh=self.harsh_toggle.isChecked(),
            initial_source=source,
            remote_updated_at=remote_updated_at,
            ai_provider=self._ai_provider,
            proxy_url=proxy_url,
            ai_mode=self._ai_mode,
            store=store or QuoteStore(paths.DB_FILE, paths.QUOTES_FILE),
        )
        self._preview_window.show_with_fade()

    def _on_preview_quote_ready(self, quote_text: str, source: str, remote_updated_at: str) -> None:
        self._open_preview_window(quote_text, source, remote_updated_at)

    def _focus_from_preview(self) -> None:
        if self._preview_window is not None:
            self._preview_window.force_close()
            self._preview_window = None
        self.showNormal()
        self.raise_()
        self.activateWindow()
        self.setFocus()

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        if event.key() == Qt.Key.Key_Escape:
            self.close()
            event.accept()
            return
        super().keyPressEvent(event)

    def closeEvent(self, event) -> None:  # noqa: N802
        if self._task_worker is not None and self._task_worker.isRunning():
            self._show_toast(tr(self._lang, "autostart_wait_toast"), is_error=True)
            event.ignore()
            return

        self._toast_timer.stop()
        if self._fade_in_anim is not None:
            self._fade_in_anim.stop()
        if self._sync_worker is not None:
            try:
                self._sync_worker.completed.disconnect(self._on_sync_now_finished)
            except TypeError:
                pass
            if self._sync_worker.isRunning():
                self._sync_worker.wait(5500)
        if self._preview_worker is not None:
            try:
                self._preview_worker.quote_details_ready.disconnect(self._on_preview_quote_ready)
            except TypeError:
                pass
            try:
                self._preview_worker.finished.disconnect(self._on_preview_worker_finished)
            except TypeError:
                pass
            if self._preview_worker.isRunning():
                self._preview_worker.wait(5500)
        if self._preview_window is not None:
            self._preview_window.force_close()
            self._preview_window = None
        super().closeEvent(event)
