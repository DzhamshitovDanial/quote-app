"""Окно настроек FocusQuote в строгом тёмном минимализме."""

from __future__ import annotations

import base64
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from dotenv import dotenv_values
from PyQt6.QtCore import (
    QEasingCurve,
    QPoint,
    QPropertyAnimation,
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
    QCursor,
    QGuiApplication,
    QIcon,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPen,
    QPixmap,
)
from PyQt6.QtWidgets import (
    QAbstractButton,
    QFileDialog,
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from focus_popup import (
    ASSETS_DIR,
    BASE_DIR,
    ENV_FILE,
    ICON_FILE,
    RESOURCE_DIR,
)

SCRIPTS_DIR = RESOURCE_DIR
TASK_NAME = "FocusQuote"

CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
ENV_KEY_RE = re.compile(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=")


def _parse_int_clamped(raw: str | None, default: int, minimum: int = 0, maximum: int = 15) -> int:
    if raw is None or not str(raw).strip():
        return default
    try:
        fval = float(str(raw).strip())
        if not math.isfinite(fval):
            return default
        value = int(round(fval))
    except (ValueError, OverflowError):
        return default
    return max(minimum, min(maximum, value))


def read_env_config() -> dict[str, str]:
    """Read FocusQuote settings from .env with safe defaults."""
    raw = dotenv_values(ENV_FILE) if ENV_FILE.is_file() else {}
    return {
        "DEEPSEEK_API_KEY": str(raw.get("DEEPSEEK_API_KEY") or "").strip(),
        "COOLDOWN_SEC": str(_parse_int_clamped(raw.get("COOLDOWN_SEC"), 3)),
        "WAKE_DELAY_SEC": str(_parse_int_clamped(raw.get("WAKE_DELAY_SEC"), 2)),
    }


def save_env_config(api_key: str, cooldown_sec: int, wake_delay_sec: int) -> None:
    """Update .env preserving comments/other keys, and sync os.environ."""
    sanitized_key = re.sub(r"[\r\n]+", "", api_key).strip()
    updates = {
        "DEEPSEEK_API_KEY": sanitized_key,
        "COOLDOWN_SEC": str(max(0, min(15, int(cooldown_sec)))),
        "WAKE_DELAY_SEC": str(max(0, min(15, int(wake_delay_sec)))),
    }

    lines: list[str] = []
    if ENV_FILE.is_file():
        lines = ENV_FILE.read_text(encoding="utf-8").splitlines()

    seen: set[str] = set()
    new_lines: list[str] = []
    for line in lines:
        match = ENV_KEY_RE.match(line)
        if match:
            key = match.group(1)
            if key in updates:
                new_lines.append(f"{key}={updates[key]}")
                seen.add(key)
                continue
        new_lines.append(line)

    for key, value in updates.items():
        if key not in seen:
            new_lines.append(f"{key}={value}")

    content = "\n".join(new_lines) + "\n"
    ENV_FILE.parent.mkdir(parents=True, exist_ok=True)
    ENV_FILE.write_text(content, encoding="utf-8")

    for key, value in updates.items():
        os.environ[key] = value


def get_current_sticker_path() -> Path | None:
    """Return path to assets/sticker.png or assets/sticker.jpg if present."""
    for name in ("sticker.png", "sticker.jpg"):
        candidate = ASSETS_DIR / name
        if candidate.is_file():
            return candidate
    return None


def is_autostart_enabled() -> bool:
    """Check whether the FocusQuote task exists in Windows Task Scheduler."""
    try:
        result = subprocess.run(
            ["schtasks", "/Query", "/TN", TASK_NAME],
            capture_output=True,
            creationflags=CREATE_NO_WINDOW,
            timeout=5,
        )
        return result.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def _resolve_pythonw_for_task() -> str:
    """Resolve pythonw.exe sibling of the running Python interpreter if available."""
    venv_pythonw = BASE_DIR / ".venv" / "Scripts" / "pythonw.exe"
    if venv_pythonw.is_file():
        return str(venv_pythonw)

    sibling = Path(sys.executable).with_name("pythonw.exe")
    if sibling.is_file():
        return str(sibling)

    found = shutil.which("pythonw.exe")
    return found or ""


def _resolve_target_user() -> str:
    """Resolve DOMAIN\\Username for Task Scheduler registration."""
    username = os.environ.get("USERNAME", "").strip()
    domain = os.environ.get("USERDOMAIN", "").strip()
    if domain and username:
        return f"{domain}\\{username}"
    return username


def _ps_quote(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def _ps_encoded(script: str) -> str:
    return base64.b64encode(script.encode("utf-16-le")).decode("ascii")


class TaskToggleWorker(QThread):
    """Run install_task.ps1 / uninstall_task.ps1 cleanly (with UAC fallback if needed)."""

    completed = pyqtSignal(bool, str)

    def __init__(self, target_enabled: bool) -> None:
        super().__init__()
        self._target_enabled = target_enabled

    def run(self) -> None:
        try:
            script_name = "install_task.ps1" if self._target_enabled else "uninstall_task.ps1"
            script_path = SCRIPTS_DIR / script_name
            if not script_path.is_file():
                script_path = BASE_DIR / script_name
            if not script_path.is_file():
                self.completed.emit(is_autostart_enabled(), f"Не найден файл {script_name}")
                return

            is_frozen = bool(getattr(sys, "frozen", False))
            exe_path = sys.executable if is_frozen else ""
            pythonw_path = "" if is_frozen else _resolve_pythonw_for_task()
            target_user = _resolve_target_user()

            extra_args: list[str] = []
            if self._target_enabled:
                if exe_path:
                    extra_args.extend(["-ExePath", exe_path])
                elif pythonw_path:
                    extra_args.extend(["-PythonwPath", pythonw_path])
                if target_user:
                    extra_args.extend(["-TargetUser", target_user])

            non_elevated_stderr = ""
            try:
                non_elevated = subprocess.run(
                    [
                        "powershell.exe",
                        "-NoProfile",
                        "-WindowStyle",
                        "Hidden",
                        "-ExecutionPolicy",
                        "Bypass",
                        "-File",
                        str(script_path),
                        *extra_args,
                    ],
                    cwd=str(script_path.parent),
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    creationflags=CREATE_NO_WINDOW,
                    timeout=15,
                )
                non_elevated_stderr = (non_elevated.stderr or "").strip()
            except subprocess.TimeoutExpired:
                non_elevated_stderr = "Превышено время ожидания"

            actual = is_autostart_enabled()
            if actual == self._target_enabled:
                self.completed.emit(actual, "")
                return

            # Retry with Windows UAC elevation using UTF-16LE -EncodedCommand so paths with spaces are safe
            fd, err_file_str = tempfile.mkstemp(prefix="focusquote_task_", suffix=".txt")
            os.close(fd)
            err_file = Path(err_file_str)
            try:
                err_file.unlink(missing_ok=True)
                ps_params = ""
                if self._target_enabled:
                    if exe_path:
                        ps_params += f" -ExePath {_ps_quote(exe_path)}"
                    elif pythonw_path:
                        ps_params += f" -PythonwPath {_ps_quote(pythonw_path)}"
                    if target_user:
                        ps_params += f" -TargetUser {_ps_quote(target_user)}"

                inner_ps = (
                    "$ErrorActionPreference = 'Stop'\n"
                    "try {\n"
                    f"  & {_ps_quote(str(script_path))}{ps_params}\n"
                    "}\n"
                    "catch {\n"
                    f"  [System.IO.File]::WriteAllText({_ps_quote(str(err_file))}, $_.Exception.Message, [System.Text.Encoding]::UTF8)\n"
                    "  exit 1\n"
                    "}\n"
                )
                inner_b64 = _ps_encoded(inner_ps)

                outer_ps = (
                    "Start-Process -FilePath 'powershell.exe' "
                    f"-ArgumentList @('-NoProfile','-WindowStyle','Hidden','-ExecutionPolicy','Bypass','-EncodedCommand','{inner_b64}') "
                    "-Verb RunAs -Wait -WindowStyle Hidden"
                )
                elevated = subprocess.run(
                    [
                        "powershell.exe",
                        "-NoProfile",
                        "-WindowStyle",
                        "Hidden",
                        "-EncodedCommand",
                        _ps_encoded(outer_ps),
                    ],
                    cwd=str(script_path.parent),
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    creationflags=CREATE_NO_WINDOW,
                )

                actual = is_autostart_enabled()
                if actual == self._target_enabled:
                    self.completed.emit(actual, "")
                    return

                error_msg = ""
                if err_file.is_file():
                    file_err = err_file.read_text(encoding="utf-8", errors="replace").strip()
                    if file_err:
                        error_msg = file_err.splitlines()[0][:120]

                if not error_msg:
                    outer_err = (elevated.stderr or "").strip()
                    lower_outer = outer_err.lower()
                    if elevated.returncode != 0 and any(
                        token in lower_outer for token in ("1223", "cancel", "отмен")
                    ):
                        error_msg = "Отменено пользователем"
                    elif non_elevated_stderr:
                        error_msg = non_elevated_stderr.splitlines()[0][:120]
                    else:
                        error_msg = "Не удалось изменить задачу планировщика"

                self.completed.emit(actual, error_msg)
            finally:
                try:
                    err_file.unlink(missing_ok=True)
                except OSError:
                    pass
        except Exception as exc:
            msg = str(exc).strip().splitlines()[0][:120] if str(exc).strip() else "Ошибка применения автозапуска"
            self.completed.emit(is_autostart_enabled(), msg)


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


class SettingsWindow(QWidget):
    """Frameless dark-minimalist settings window for FocusQuote."""

    SHADOW_MARGIN = 28
    CARD_WIDTH = 480

    def __init__(self) -> None:
        super().__init__()
        self._drag_offset: QPoint | None = None
        self._task_worker: TaskToggleWorker | None = None
        self._preview_worker = None
        self._preview_window = None
        self._fade_in_anim: QPropertyAnimation | None = None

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
        self.setWindowTitle("Настройки FocusQuote")
        if ICON_FILE.is_file():
            self.setWindowIcon(QIcon(str(ICON_FILE)))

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
        self.card.setStyleSheet(
            "#settingsCard {"
            "  background-color: #18181B;"
            "  border: 1px solid #27272A;"
            "  border-radius: 16px;"
            "}"
        )

        shadow = QGraphicsDropShadowEffect(self.card)
        shadow.setBlurRadius(36)
        shadow.setOffset(0, 12)
        shadow.setColor(QColor(0, 0, 0, 150))
        self.card.setGraphicsEffect(shadow)
        outer_layout.addWidget(self.card)

        card_layout = QVBoxLayout(self.card)
        card_layout.setContentsMargins(0, 0, 0, 0)
        card_layout.setSpacing(0)

        # 1. Header
        header = QWidget(self.card)
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(28, 16, 20, 16)
        header_layout.setSpacing(8)

        header_dot = QFrame(header)
        header_dot.setFixedSize(8, 8)
        header_dot.setStyleSheet("background-color: #A1A1AA; border-radius: 4px; border: none;")
        header_layout.addWidget(header_dot, 0, Qt.AlignmentFlag.AlignVCenter)

        header_title = QLabel("НАСТРОЙКИ · FOCUSQUOTE", header)
        header_title.setStyleSheet(
            "font-family: 'Segoe UI';"
            "font-size: 12px;"
            "font-weight: 600;"
            "letter-spacing: 1.2px;"
            "color: #A1A1AA;"
            "background: transparent;"
            "border: none;"
        )
        header_layout.addWidget(header_title, 0, Qt.AlignmentFlag.AlignVCenter)
        header_layout.addStretch(1)

        self.close_btn = QPushButton("×", header)
        self.close_btn.setFixedSize(32, 32)
        self.close_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.close_btn.setToolTip("Закрыть [Esc]")
        self.close_btn.setStyleSheet(
            "QPushButton {"
            "  background-color: transparent;"
            "  border: none;"
            "  border-radius: 8px;"
            "  color: #71717A;"
            "  font-family: 'Segoe UI';"
            "  font-size: 20px;"
            "  padding-bottom: 2px;"
            "}"
            "QPushButton:hover {"
            "  background-color: #27272A;"
            "  color: #FAFAFA;"
            "}"
            "QPushButton:pressed {"
            "  background-color: #3F3F46;"
            "}"
        )
        self.close_btn.clicked.connect(self.close)
        header_layout.addWidget(self.close_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        card_layout.addWidget(header)

        # 2. Divider
        divider = QFrame(self.card)
        divider.setFixedHeight(1)
        divider.setStyleSheet("background-color: #27272A; border: none;")
        card_layout.addWidget(divider)

        # 3. Body
        body = QWidget(self.card)
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(28, 22, 28, 24)
        body_layout.setSpacing(0)

        # Autostart card
        autostart_card = QFrame(body)
        autostart_card.setObjectName("autostartBox")
        autostart_card.setStyleSheet(
            "#autostartBox {"
            "  background-color: #1F1F23;"
            "  border: 1px solid #27272A;"
            "  border-radius: 12px;"
            "}"
        )
        autostart_layout = QHBoxLayout(autostart_card)
        autostart_layout.setContentsMargins(16, 14, 16, 14)
        autostart_layout.setSpacing(12)

        autostart_text_col = QVBoxLayout()
        autostart_text_col.setContentsMargins(0, 0, 0, 0)
        autostart_text_col.setSpacing(4)

        autostart_title = QLabel("Автозапуск", autostart_card)
        autostart_title.setStyleSheet(
            "font-family: 'Segoe UI';"
            "font-size: 14px;"
            "font-weight: 700;"
            "color: #FAFAFA;"
            "background: transparent;"
            "border: none;"
        )
        autostart_text_col.addWidget(autostart_title)

        status_row = QHBoxLayout()
        status_row.setContentsMargins(0, 0, 0, 0)
        status_row.setSpacing(7)

        self.autostart_dot = QFrame(autostart_card)
        self.autostart_dot.setFixedSize(8, 8)
        status_row.addWidget(self.autostart_dot, 0, Qt.AlignmentFlag.AlignVCenter)

        self.autostart_status_label = QLabel(autostart_card)
        self.autostart_status_label.setWordWrap(True)
        self.autostart_status_label.setStyleSheet(
            "font-family: 'Segoe UI';"
            "font-size: 12px;"
            "color: #A1A1AA;"
            "background: transparent;"
            "border: none;"
        )
        status_row.addWidget(self.autostart_status_label, 1, Qt.AlignmentFlag.AlignVCenter)
        autostart_text_col.addLayout(status_row)

        autostart_layout.addLayout(autostart_text_col, 1)

        self.autostart_toggle = ToggleSwitch(autostart_card)
        self.autostart_toggle.toggled.connect(self._on_autostart_toggled)
        autostart_layout.addWidget(self.autostart_toggle, 0, Qt.AlignmentFlag.AlignVCenter)

        body_layout.addWidget(autostart_card)
        body_layout.addSpacing(18)

        # DeepSeek API Key
        body_layout.addWidget(self._make_section_label("DeepSeek API Key", body))
        body_layout.addSpacing(6)

        api_row = QHBoxLayout()
        api_row.setContentsMargins(0, 0, 0, 0)
        api_row.setSpacing(8)

        self.api_key_input = QLineEdit(body)
        self.api_key_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.api_key_input.setPlaceholderText("sk-... (пусто = офлайн-режим)")
        self.api_key_input.setFixedHeight(40)
        self.api_key_input.setStyleSheet(
            "QLineEdit {"
            "  background-color: #111113;"
            "  border: 1px solid #27272A;"
            "  border-radius: 10px;"
            "  padding: 0 12px;"
            "  color: #FAFAFA;"
            "  font-family: 'Segoe UI';"
            "  font-size: 13px;"
            "}"
            "QLineEdit:focus {"
            "  border-color: #52525B;"
            "}"
        )
        api_row.addWidget(self.api_key_input, 1)

        self.toggle_key_btn = QPushButton("Показать", body)
        self.toggle_key_btn.setFixedHeight(40)
        self.toggle_key_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.toggle_key_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.toggle_key_btn.setStyleSheet(self._secondary_btn_style(padding="0 12px", radius=10, color="#A1A1AA"))
        self.toggle_key_btn.clicked.connect(self._on_toggle_api_visibility)
        api_row.addWidget(self.toggle_key_btn)

        body_layout.addLayout(api_row)
        body_layout.addSpacing(16)

        # Timers (2 columns)
        timers_row = QHBoxLayout()
        timers_row.setContentsMargins(0, 0, 0, 0)
        timers_row.setSpacing(12)

        cooldown_col = QVBoxLayout()
        cooldown_col.setContentsMargins(0, 0, 0, 0)
        cooldown_col.setSpacing(6)
        cooldown_col.addWidget(self._make_section_label("Таймер-защита (сек)", body))
        self.cooldown_spin = self._make_spinbox(body)
        cooldown_col.addWidget(self.cooldown_spin)

        wake_col = QVBoxLayout()
        wake_col.setContentsMargins(0, 0, 0, 0)
        wake_col.setSpacing(6)
        wake_col.addWidget(self._make_section_label("Задержка после сна (сек)", body))
        self.wake_delay_spin = self._make_spinbox(body)
        wake_col.addWidget(self.wake_delay_spin)

        timers_row.addLayout(cooldown_col, 1)
        timers_row.addLayout(wake_col, 1)
        body_layout.addLayout(timers_row)
        body_layout.addSpacing(16)

        # Sticker picker
        body_layout.addWidget(self._make_section_label("Стикер", body))
        body_layout.addSpacing(6)

        sticker_row = QHBoxLayout()
        sticker_row.setContentsMargins(0, 0, 0, 0)
        sticker_row.setSpacing(8)

        self.sticker_name_label = QLabel(body)
        self.sticker_name_label.setStyleSheet(
            "font-family: 'Segoe UI';"
            "font-size: 13px;"
            "color: #71717A;"
            "background: transparent;"
            "border: none;"
        )
        sticker_row.addWidget(self.sticker_name_label, 1)

        self.choose_sticker_btn = QPushButton("Выбрать картинку", body)
        self.choose_sticker_btn.setFixedHeight(36)
        self.choose_sticker_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.choose_sticker_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.choose_sticker_btn.setStyleSheet(self._secondary_btn_style(padding="0 14px", radius=10, color="#FAFAFA"))
        self.choose_sticker_btn.clicked.connect(self._on_choose_sticker)
        sticker_row.addWidget(self.choose_sticker_btn)

        self.remove_sticker_btn = QPushButton("Удалить", body)
        self.remove_sticker_btn.setFixedHeight(36)
        self.remove_sticker_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.remove_sticker_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.remove_sticker_btn.setStyleSheet(
            "QPushButton {"
            "  background-color: transparent;"
            "  border: 1px solid #2E2E32;"
            "  border-radius: 10px;"
            "  padding: 0 12px;"
            "  color: #A1A1AA;"
            "  font-family: 'Segoe UI';"
            "  font-size: 13px;"
            "}"
            "QPushButton:hover {"
            "  background-color: #27272A;"
            "  color: #EF4444;"
            "}"
            "QPushButton:pressed {"
            "  background-color: #3F3F46;"
            "}"
            "QPushButton:disabled {"
            "  color: #52525B;"
            "  border-color: #27272A;"
            "}"
        )
        self.remove_sticker_btn.clicked.connect(self._on_remove_sticker)
        sticker_row.addWidget(self.remove_sticker_btn)

        body_layout.addLayout(sticker_row)
        body_layout.addSpacing(24)

        # Bottom action bar
        bottom_row = QHBoxLayout()
        bottom_row.setContentsMargins(0, 0, 0, 0)
        bottom_row.setSpacing(10)

        self.test_btn = QPushButton("Проверить окно", body)
        self.test_btn.setFixedHeight(44)
        self.test_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.test_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.test_btn.setStyleSheet(
            self._secondary_btn_style(padding="0 18px", radius=10, color="#FAFAFA", weight=600)
        )
        self.test_btn.clicked.connect(self._on_test_window)
        bottom_row.addWidget(self.test_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        bottom_row.addStretch(1)

        self.toast_label = QLabel("Сохранено", body)
        self.toast_label.setStyleSheet(
            "font-family: 'Segoe UI';"
            "font-size: 12px;"
            "font-weight: 600;"
            "color: #22C55E;"
            "background: transparent;"
            "border: none;"
        )
        self.toast_label.hide()
        bottom_row.addWidget(self.toast_label, 0, Qt.AlignmentFlag.AlignVCenter)

        self.save_btn = QPushButton("Сохранить", body)
        self.save_btn.setFixedHeight(44)
        self.save_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.save_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.save_btn.setStyleSheet(
            "QPushButton {"
            "  background-color: #FAFAFA;"
            "  color: #09090B;"
            "  border: none;"
            "  border-radius: 22px;"
            "  padding: 0 24px;"
            "  font-family: 'Segoe UI';"
            "  font-size: 14px;"
            "  font-weight: 700;"
            "}"
            "QPushButton:hover {"
            "  background-color: #E4E4E7;"
            "}"
            "QPushButton:pressed {"
            "  background-color: #D4D4D8;"
            "}"
        )
        self.save_btn.clicked.connect(self._on_save_clicked)
        bottom_row.addWidget(self.save_btn, 0, Qt.AlignmentFlag.AlignVCenter)

        body_layout.addLayout(bottom_row)
        card_layout.addWidget(body)

    def _make_section_label(self, text: str, parent: QWidget) -> QLabel:
        label = QLabel(text, parent)
        label.setStyleSheet(
            "font-family: 'Segoe UI';"
            "font-size: 12px;"
            "font-weight: 600;"
            "color: #A1A1AA;"
            "background: transparent;"
            "border: none;"
        )
        return label

    def _make_spinbox(self, parent: QWidget) -> QSpinBox:
        spin = QSpinBox(parent)
        spin.setRange(0, 15)
        spin.setSuffix(" с")
        spin.setFixedHeight(40)
        spin.setStyleSheet(
            "QSpinBox {"
            "  background-color: #111113;"
            "  border: 1px solid #27272A;"
            "  border-radius: 10px;"
            "  padding: 0 12px;"
            "  color: #FAFAFA;"
            "  font-family: 'Segoe UI';"
            "  font-size: 13px;"
            "}"
            "QSpinBox:focus {"
            "  border-color: #52525B;"
            "}"
            "QSpinBox::up-button, QSpinBox::down-button {"
            "  background: transparent;"
            "  border: none;"
            "  width: 20px;"
            "}"
        )
        return spin

    @staticmethod
    def _secondary_btn_style(
        padding: str,
        radius: int,
        color: str,
        weight: int = 400,
    ) -> str:
        return (
            "QPushButton {"
            "  background-color: transparent;"
            "  border: 1px solid #2E2E32;"
            f"  border-radius: {radius}px;"
            f"  padding: {padding};"
            f"  color: {color};"
            "  font-family: 'Segoe UI';"
            "  font-size: 13px;"
            f"  font-weight: {weight};"
            "}"
            "QPushButton:hover {"
            "  background-color: #27272A;"
            "  color: #FAFAFA;"
            "}"
            "QPushButton:pressed {"
            "  background-color: #3F3F46;"
            "}"
            "QPushButton:disabled {"
            "  color: #52525B;"
            "  border-color: #27272A;"
            "}"
        )

    def _load_state(self) -> None:
        config = read_env_config()
        self.api_key_input.setText(config["DEEPSEEK_API_KEY"])
        self.cooldown_spin.setValue(int(config["COOLDOWN_SEC"]))
        self.wake_delay_spin.setValue(int(config["WAKE_DELAY_SEC"]))
        self._refresh_sticker_status()
        self.refresh_autostart_status()

    def refresh_autostart_status(self) -> None:
        enabled = is_autostart_enabled()
        self.autostart_toggle.set_checked_instant(enabled)
        self._apply_autostart_label(enabled)

    def _apply_autostart_label(self, enabled: bool, error_msg: str = "") -> None:
        if error_msg:
            self.autostart_dot.setStyleSheet("background-color: #EF4444; border-radius: 4px; border: none;")
            self.autostart_status_label.setText(error_msg)
            self.autostart_status_label.setStyleSheet(
                "font-family: 'Segoe UI'; font-size: 12px; color: #EF4444; background: transparent; border: none;"
            )
            return

        if enabled:
            self.autostart_dot.setStyleSheet("background-color: #22C55E; border-radius: 4px; border: none;")
            self.autostart_status_label.setText("Включено — сработает при входе и после сна")
            self.autostart_status_label.setStyleSheet(
                "font-family: 'Segoe UI'; font-size: 12px; color: #A1A1AA; background: transparent; border: none;"
            )
        else:
            self.autostart_dot.setStyleSheet("background-color: #71717A; border-radius: 4px; border: none;")
            self.autostart_status_label.setText("Выключено")
            self.autostart_status_label.setStyleSheet(
                "font-family: 'Segoe UI'; font-size: 12px; color: #71717A; background: transparent; border: none;"
            )

    def _on_autostart_toggled(self, checked: bool) -> None:
        if self._task_worker is not None and self._task_worker.isRunning():
            return
        self.autostart_toggle.setEnabled(False)
        self.autostart_dot.setStyleSheet("background-color: #F59E0B; border-radius: 4px; border: none;")
        self.autostart_status_label.setText("Применение...")
        self.autostart_status_label.setStyleSheet(
            "font-family: 'Segoe UI'; font-size: 12px; color: #A1A1AA; background: transparent; border: none;"
        )

        self._task_worker = TaskToggleWorker(checked)
        self._task_worker.completed.connect(self._on_task_toggle_finished)
        self._task_worker.start()

    def _on_task_toggle_finished(self, actual_enabled: bool, error_msg: str) -> None:
        self.autostart_toggle.setEnabled(True)
        self.autostart_toggle.set_checked_instant(actual_enabled)
        self._apply_autostart_label(actual_enabled, error_msg)

    def _on_toggle_api_visibility(self) -> None:
        is_hidden = self.api_key_input.echoMode() == QLineEdit.EchoMode.Password
        if is_hidden:
            self.api_key_input.setEchoMode(QLineEdit.EchoMode.Normal)
            self.toggle_key_btn.setText("Скрыть")
        else:
            self.api_key_input.setEchoMode(QLineEdit.EchoMode.Password)
            self.toggle_key_btn.setText("Показать")

    def _refresh_sticker_status(self) -> None:
        sticker = get_current_sticker_path()
        if sticker is not None:
            self.sticker_name_label.setText(sticker.name)
            self.sticker_name_label.setStyleSheet(
                "font-family: 'Segoe UI'; font-size: 13px; color: #FAFAFA; background: transparent; border: none;"
            )
            self.remove_sticker_btn.setEnabled(True)
        else:
            self.sticker_name_label.setText("Не выбран")
            self.sticker_name_label.setStyleSheet(
                "font-family: 'Segoe UI'; font-size: 13px; color: #71717A; background: transparent; border: none;"
            )
            self.remove_sticker_btn.setEnabled(False)

    def _on_choose_sticker(self) -> None:
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "Выберите стикер",
            str(BASE_DIR),
            "Изображения (*.png *.jpg *.jpeg)",
        )
        if not file_path:
            return

        src = Path(file_path)
        if QPixmap(str(src)).isNull():
            self._show_toast("Некорректный файл изображения", is_error=True)
            return

        ext = src.suffix.lower()
        target_name = "sticker.png" if ext == ".png" else "sticker.jpg"
        other_name = "sticker.jpg" if target_name == "sticker.png" else "sticker.png"
        target = ASSETS_DIR / target_name

        try:
            ASSETS_DIR.mkdir(parents=True, exist_ok=True)
            if src.resolve() == target.resolve():
                self._refresh_sticker_status()
                return
            shutil.copy2(src, target)
            other_path = ASSETS_DIR / other_name
            if other_path.exists():
                other_path.unlink()
        except OSError:
            self._show_toast("Не удалось сохранить стикер", is_error=True)
            return

        self._refresh_sticker_status()

    def _on_remove_sticker(self) -> None:
        try:
            for old_name in ("sticker.png", "sticker.jpg"):
                old_path = ASSETS_DIR / old_name
                if old_path.exists():
                    old_path.unlink()
        except OSError:
            self._show_toast("Не удалось удалить стикер", is_error=True)
            return
        self._refresh_sticker_status()

    def _on_save_clicked(self) -> None:
        try:
            save_env_config(
                api_key=self.api_key_input.text().strip(),
                cooldown_sec=self.cooldown_spin.value(),
                wake_delay_sec=self.wake_delay_spin.value(),
            )
        except OSError:
            self._show_toast("Не удалось сохранить настройки", is_error=True)
            return
        self._show_toast("Сохранено")

    def _show_toast(self, text: str, is_error: bool = False) -> None:
        color = "#EF4444" if is_error else "#22C55E"
        self.toast_label.setStyleSheet(
            "font-family: 'Segoe UI';"
            "font-size: 12px;"
            "font-weight: 600;"
            f"color: {color};"
            "background: transparent;"
            "border: none;"
        )
        self.toast_label.setText(text)
        self.toast_label.show()
        self._toast_timer.start()

    def _hide_toast(self) -> None:
        self.toast_label.hide()

    def _on_test_window(self) -> None:
        if self._preview_worker is not None and self._preview_worker.isRunning():
            return

        import focus_popup

        self.test_btn.setEnabled(False)
        self.test_btn.setText("Загрузка...")
        api_key = self.api_key_input.text().strip()
        self._preview_worker = focus_popup.QuoteWorker(api_key=api_key, use_offline=(not api_key))
        self._preview_worker.quote_ready.connect(self._on_preview_quote_ready)
        self._preview_worker.finished.connect(self._on_preview_worker_finished)
        self._preview_worker.start()

    def _on_preview_worker_finished(self) -> None:
        self.test_btn.setEnabled(True)
        self.test_btn.setText("Проверить окно")

    def _on_preview_quote_ready(self, quote_text: str, is_ai: bool) -> None:
        import focus_popup

        if self._preview_window is not None:
            self._preview_window.force_close()

        api_key = self.api_key_input.text().strip()
        self._preview_window = focus_popup.FocusQuoteWindow(
            initial_quote=quote_text,
            initial_is_ai=is_ai,
            api_key=api_key,
            use_offline=(not api_key),
            cooldown_sec=float(self.cooldown_spin.value()),
            on_open_settings=self._focus_from_preview,
        )
        self._preview_window.show_with_fade()

    def _focus_from_preview(self) -> None:
        if self._preview_window is not None:
            self._preview_window.force_close()
            self._preview_window = None
        self.showNormal()
        self.raise_()
        self.activateWindow()
        self.setFocus()

    def center_on_active_monitor(self) -> None:
        """Center settings card on the monitor under the cursor."""
        self.adjustSize()
        screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        if screen is None:
            return
        geometry = screen.availableGeometry()
        x = geometry.x() + (geometry.width() - self.width()) // 2
        y = geometry.y() + (geometry.height() - self.height()) // 2
        self.move(x, y)

    def show_with_fade(self) -> None:
        """Show the settings window with a smooth ~200ms fade-in."""
        self.setWindowOpacity(0.0)
        self.show()
        self.raise_()
        self.activateWindow()
        self.setFocus()

        self._fade_in_anim = QPropertyAnimation(self, b"windowOpacity", self)
        self._fade_in_anim.setDuration(200)
        self._fade_in_anim.setStartValue(0.0)
        self._fade_in_anim.setEndValue(1.0)
        self._fade_in_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._fade_in_anim.start()

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        if event.key() == Qt.Key.Key_Escape:
            self.close()
            event.accept()
            return
        super().keyPressEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if self._drag_offset is not None and (event.buttons() & Qt.MouseButton.LeftButton):
            self.move(event.globalPosition().toPoint() - self._drag_offset)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_offset = None
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def closeEvent(self, event) -> None:  # noqa: N802
        if self._task_worker is not None and self._task_worker.isRunning():
            self._show_toast("Дождитесь завершения автозапуска", is_error=True)
            event.ignore()
            return

        self._toast_timer.stop()
        if self._fade_in_anim is not None:
            self._fade_in_anim.stop()
        if self._preview_worker is not None:
            try:
                self._preview_worker.quote_ready.disconnect(self._on_preview_quote_ready)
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
