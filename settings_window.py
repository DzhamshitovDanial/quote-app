"""Окно настроек FocusQuote в строгом тёмном минимализме."""

from __future__ import annotations

import base64
import ctypes
import locale
import math
import os
import re
import shlex
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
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
    AI_PROVIDERS,
    ASSETS_DIR,
    BASE_DIR,
    DB_FILE,
    DEFAULT_AI_PROVIDER,
    ENV_FILE,
    ICON_FILE,
    QUOTES_FILE,
    RESOURCE_DIR,
    format_short_date,
    normalize_provider,
)
from i18n import (
    DEFAULT_LANGUAGE,
    LANGUAGE_LABELS,
    SUPPORTED_LANGUAGES,
    normalize_language,
    parse_bool,
    tr,
)
from quote_store import QuoteStore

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
    ai_mode = parse_bool(raw.get("AI_MODE"), default=True)
    allow_harsh = parse_bool(raw.get("ALLOW_HARSH_QUOTES"), default=True)
    api_key = str(raw.get("AI_API_KEY") or raw.get("DEEPSEEK_API_KEY") or "").strip()
    return {
        "APP_LANGUAGE": normalize_language(raw.get("APP_LANGUAGE")),
        "AI_MODE": "true" if ai_mode else "false",
        "ALLOW_HARSH_QUOTES": "true" if allow_harsh else "false",
        "SYNC_INTERVAL_HOURS": str(
            _parse_int_clamped(raw.get("SYNC_INTERVAL_HOURS"), 12, minimum=1, maximum=168)
        ),
        "COOLDOWN_SEC": str(_parse_int_clamped(raw.get("COOLDOWN_SEC"), 3)),
        "WAKE_DELAY_SEC": str(_parse_int_clamped(raw.get("WAKE_DELAY_SEC"), 2)),
        "AI_PROVIDER": normalize_provider(raw.get("AI_PROVIDER")),
        "AI_API_KEY": api_key,
        "AI_PROXY_URL": str(raw.get("AI_PROXY_URL") or "").strip(),
    }


def save_env_config(
    api_key: str,
    cooldown_sec: int,
    wake_delay_sec: int,
    app_language: str = DEFAULT_LANGUAGE,
    allow_harsh_quotes: bool = True,
    *,
    ai_mode: bool = True,
    ai_provider: str = DEFAULT_AI_PROVIDER,
    ai_proxy_url: str = "",
    sync_interval_hours: int | None = None,
) -> None:
    """Update .env preserving comments/other keys, and sync os.environ."""
    sanitized_key = re.sub(r"[\r\n]+", "", api_key).strip()
    sanitized_proxy = re.sub(r"[\r\n]+", "", ai_proxy_url).strip()
    normalized_lang = normalize_language(app_language)
    normalized_provider = normalize_provider(ai_provider)

    updates = {
        "APP_LANGUAGE": normalized_lang,
        "AI_MODE": "true" if parse_bool(ai_mode, default=True) else "false",
        "ALLOW_HARSH_QUOTES": "true" if parse_bool(allow_harsh_quotes, default=True) else "false",
        "COOLDOWN_SEC": str(max(0, min(15, int(cooldown_sec)))),
        "WAKE_DELAY_SEC": str(max(0, min(15, int(wake_delay_sec)))),
        "AI_PROVIDER": normalized_provider,
        "AI_API_KEY": sanitized_key,
        "AI_PROXY_URL": sanitized_proxy,
    }
    if sync_interval_hours is not None:
        updates["SYNC_INTERVAL_HOURS"] = str(max(1, min(168, int(sync_interval_hours))))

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


def _decode_subprocess_output(raw: bytes | str | None) -> str:
    """Decode Windows console/XML subprocess output across UTF-16, UTF-8, and OEM/ANSI."""
    if raw is None:
        return ""
    if isinstance(raw, str):
        return raw
    if not raw:
        return ""
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")) or b"\x00" in raw[:64]:
        return raw.decode("utf-16", errors="replace")
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        pass

    preferred = locale.getpreferredencoding(False) or ""
    for enc in ("cp866", "cp1251", "mbcs", preferred):
        if not enc:
            continue
        try:
            return raw.decode(enc)
        except (UnicodeDecodeError, LookupError):
            continue
    return raw.decode("utf-8", errors="replace")


def _extract_first_arg(arguments: str) -> str:
    """Extract the first argument token from a Task Scheduler Arguments string."""
    stripped = arguments.strip()
    if not stripped:
        return ""
    try:
        parts = shlex.split(stripped, posix=False)
        if parts:
            return parts[0].strip().strip('"')
    except ValueError:
        pass
    if stripped.startswith('"'):
        end_idx = stripped.find('"', 1)
        if end_idx > 1:
            return stripped[1:end_idx]
        return stripped.lstrip('"')
    return stripped.split()[0]


def _find_xml_child(parent: ET.Element, local_name: str) -> ET.Element | None:
    """Return the first direct child matching local_name regardless of XML namespace."""
    for child in parent:
        if child.tag.split("}")[-1] == local_name:
            return child
    return None


def _is_task_xml_active_for_current_app(xml_bytes: bytes | str) -> bool:
    """Check that exported Task Scheduler XML is enabled and points to the current app."""
    text = _decode_subprocess_output(xml_bytes).strip()
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        return True

    settings_elem = _find_xml_child(root, "Settings")
    if settings_elem is not None:
        enabled_elem = _find_xml_child(settings_elem, "Enabled")
        if enabled_elem is not None and (enabled_elem.text or "").strip().lower() == "false":
            return False

    actions_elem = _find_xml_child(root, "Actions")
    exec_elem = _find_xml_child(actions_elem, "Exec") if actions_elem is not None else None
    cmd_elem = _find_xml_child(exec_elem, "Command") if exec_elem is not None else None
    if cmd_elem is None or not (cmd_elem.text or "").strip():
        return False

    cmd_raw = os.path.expandvars((cmd_elem.text or "").strip()).strip('"').strip()
    if not cmd_raw:
        return False

    cmd_path = Path(cmd_raw)
    if cmd_path.is_file():
        resolved_cmd = cmd_path.resolve()
    else:
        found_cmd = shutil.which(cmd_raw)
        if not found_cmd:
            return False
        resolved_cmd = Path(found_cmd).resolve()

    if getattr(sys, "frozen", False):
        return os.path.normcase(str(resolved_cmd)) == os.path.normcase(
            str(Path(sys.executable).resolve())
        )

    args_elem = _find_xml_child(exec_elem, "Arguments") if exec_elem is not None else None
    args_raw = (args_elem.text or "").strip() if args_elem is not None else ""
    if args_raw:
        first_arg = _extract_first_arg(args_raw)
        arg_expanded = os.path.expandvars(first_arg).strip('"').strip()
        if arg_expanded.lower().endswith(".py"):
            arg_path = Path(arg_expanded)
            if not arg_path.is_file():
                return False
            expected_script = (BASE_DIR / "focus_popup.py").resolve()
            if os.path.normcase(str(arg_path.resolve())) != os.path.normcase(str(expected_script)):
                return False

    return True


def is_autostart_enabled() -> bool:
    """Check whether the FocusQuote task exists, is enabled, and points to this app."""
    try:
        result = subprocess.run(
            ["schtasks", "/Query", "/TN", TASK_NAME, "/XML"],
            capture_output=True,
            creationflags=CREATE_NO_WINDOW,
            timeout=5,
        )
        if result.returncode != 0:
            return False
        return _is_task_xml_active_for_current_app(result.stdout)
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
    if sys.platform == "win32":
        try:
            secur32 = ctypes.WinDLL("secur32")
            size = ctypes.c_ulong(0)
            secur32.GetUserNameExW(2, None, ctypes.byref(size))
            if size.value > 0:
                buf = ctypes.create_unicode_buffer(size.value)
                if secur32.GetUserNameExW(2, buf, ctypes.byref(size)) and buf.value.strip():
                    return buf.value.strip()
        except (AttributeError, OSError, ValueError):
            pass

    username = os.environ.get("USERNAME", "").strip()
    domain = os.environ.get("USERDOMAIN", "").strip()
    if domain and username:
        return f"{domain}\\{username}"
    return username


def _ps_quote(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def _ps_encoded(script: str) -> str:
    return base64.b64encode(script.encode("utf-16-le")).decode("ascii")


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


class TaskToggleWorker(QThread):
    """Run install_task.ps1 / uninstall_task.ps1 cleanly (with UAC fallback if needed)."""

    completed = pyqtSignal(bool, str)

    def __init__(self, target_enabled: bool, lang: str = DEFAULT_LANGUAGE) -> None:
        super().__init__()
        self._target_enabled = target_enabled
        self._lang = normalize_language(lang)

    def run(self) -> None:
        try:
            script_name = "install_task.ps1" if self._target_enabled else "uninstall_task.ps1"
            script_path = SCRIPTS_DIR / script_name
            if not script_path.is_file():
                script_path = BASE_DIR / script_name
            if not script_path.is_file():
                self.completed.emit(
                    is_autostart_enabled(),
                    tr(self._lang, "autostart_err_missing", script=script_name),
                )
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
                    creationflags=CREATE_NO_WINDOW,
                    timeout=15,
                )
                non_elevated_stderr = _decode_subprocess_output(non_elevated.stderr).strip()
            except subprocess.TimeoutExpired:
                non_elevated_stderr = tr(self._lang, "autostart_err_timeout")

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
                    outer_err = _decode_subprocess_output(elevated.stderr).strip()
                    lower_outer = outer_err.lower()
                    if elevated.returncode != 0 and any(
                        token in lower_outer for token in ("1223", "cancel", "отмен")
                    ):
                        error_msg = tr(self._lang, "autostart_err_cancelled")
                    elif non_elevated_stderr:
                        error_msg = non_elevated_stderr.splitlines()[0][:120]
                    else:
                        error_msg = tr(self._lang, "autostart_err_failed")

                self.completed.emit(actual, error_msg)
            finally:
                try:
                    err_file.unlink(missing_ok=True)
                except OSError:
                    pass
        except Exception as exc:
            msg = (
                str(exc).strip().splitlines()[0][:120]
                if str(exc).strip()
                else tr(self._lang, "autostart_err_failed")
            )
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
        self._lang = DEFAULT_LANGUAGE
        self._ai_provider = DEFAULT_AI_PROVIDER
        self._autostart_enabled = False
        self._autostart_error = ""
        self._autostart_applying = False
        self._advanced_expanded = False
        self._drag_offset: QPoint | None = None
        self._task_worker: TaskToggleWorker | None = None
        self._sync_worker: ManualSyncWorker | None = None
        self._preview_worker = None
        self._preview_window = None
        self._fade_in_anim: QPropertyAnimation | None = None
        self.lang_buttons: dict[str, QPushButton] = {}
        self.provider_buttons: dict[str, QPushButton] = {}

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
        header_layout.setContentsMargins(28, 15, 20, 15)
        header_layout.setSpacing(8)

        header_dot = QFrame(header)
        header_dot.setFixedSize(8, 8)
        header_dot.setStyleSheet("background-color: #A1A1AA; border-radius: 4px; border: none;")
        header_layout.addWidget(header_dot, 0, Qt.AlignmentFlag.AlignVCenter)

        self.header_title_label = QLabel(tr(self._lang, "settings_header"), header)
        self.header_title_label.setStyleSheet(
            "font-family: 'Segoe UI';"
            "font-size: 12px;"
            "font-weight: 600;"
            "letter-spacing: 1.2px;"
            "color: #A1A1AA;"
            "background: transparent;"
            "border: none;"
        )
        header_layout.addWidget(self.header_title_label, 0, Qt.AlignmentFlag.AlignVCenter)
        header_layout.addStretch(1)

        self.close_btn = QPushButton("×", header)
        self.close_btn.setFixedSize(32, 32)
        self.close_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.close_btn.setToolTip(tr(self._lang, "close_tooltip"))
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
        body_layout.setContentsMargins(28, 16, 28, 20)
        body_layout.setSpacing(0)

        # Language segmented switch
        self.language_section_label = self._make_section_label(tr(self._lang, "language_label"), body)
        body_layout.addWidget(self.language_section_label)
        body_layout.addSpacing(6)

        lang_box = QFrame(body)
        lang_box.setObjectName("langSwitch")
        lang_box.setStyleSheet(
            "#langSwitch {"
            "  background-color: #18181B;"
            "  border: 1px solid #27272A;"
            "  border-radius: 10px;"
            "}"
        )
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
        autostart_card.setStyleSheet(
            "#autostartBox {"
            "  background-color: #1F1F23;"
            "  border: 1px solid #27272A;"
            "  border-radius: 12px;"
            "}"
        )
        autostart_layout = QHBoxLayout(autostart_card)
        autostart_layout.setContentsMargins(16, 11, 16, 11)
        autostart_layout.setSpacing(12)

        autostart_text_col = QVBoxLayout()
        autostart_text_col.setContentsMargins(0, 0, 0, 0)
        autostart_text_col.setSpacing(4)

        self.autostart_title_label = QLabel(tr(self._lang, "autostart_title"), autostart_card)
        self.autostart_title_label.setStyleSheet(
            "font-family: 'Segoe UI';"
            "font-size: 14px;"
            "font-weight: 700;"
            "color: #FAFAFA;"
            "background: transparent;"
            "border: none;"
        )
        autostart_text_col.addWidget(self.autostart_title_label)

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
        body_layout.addSpacing(10)

        # Free AI quotes card (AI_MODE + live SQLite stats + Update now button)
        ai_card = QFrame(body)
        ai_card.setObjectName("aiModeBox")
        ai_card.setStyleSheet(
            "#aiModeBox {"
            "  background-color: #1F1F23;"
            "  border: 1px solid #27272A;"
            "  border-radius: 12px;"
            "}"
        )
        ai_card_layout = QVBoxLayout(ai_card)
        ai_card_layout.setContentsMargins(16, 11, 16, 11)
        ai_card_layout.setSpacing(8)

        ai_top_row = QHBoxLayout()
        ai_top_row.setContentsMargins(0, 0, 0, 0)
        ai_top_row.setSpacing(12)

        self.ai_mode_title_label = QLabel(tr(self._lang, "ai_mode_title"), ai_card)
        self.ai_mode_title_label.setStyleSheet(
            "font-family: 'Segoe UI';"
            "font-size: 14px;"
            "font-weight: 700;"
            "color: #FAFAFA;"
            "background: transparent;"
            "border: none;"
        )
        ai_top_row.addWidget(self.ai_mode_title_label, 1, Qt.AlignmentFlag.AlignVCenter)

        self.ai_mode_toggle = ToggleSwitch(ai_card)
        self.ai_mode_toggle.toggled.connect(self._on_ai_mode_toggled)
        ai_top_row.addWidget(self.ai_mode_toggle, 0, Qt.AlignmentFlag.AlignVCenter)
        ai_card_layout.addLayout(ai_top_row)

        ai_bottom_row = QHBoxLayout()
        ai_bottom_row.setContentsMargins(0, 0, 0, 0)
        ai_bottom_row.setSpacing(10)

        self.ai_stats_label = QLabel(ai_card)
        self.ai_stats_label.setWordWrap(True)
        self.ai_stats_label.setStyleSheet(
            "font-family: 'Segoe UI';"
            "font-size: 12px;"
            "color: #A1A1AA;"
            "background: transparent;"
            "border: none;"
        )
        ai_bottom_row.addWidget(self.ai_stats_label, 1, Qt.AlignmentFlag.AlignVCenter)

        self.sync_now_btn = QPushButton(tr(self._lang, "refresh_now_btn"), ai_card)
        self.sync_now_btn.setFixedHeight(30)
        self.sync_now_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.sync_now_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.sync_now_btn.setStyleSheet(
            self._secondary_btn_style(padding="0 12px", radius=8, color="#FAFAFA", weight=600)
        )
        self.sync_now_btn.clicked.connect(self._on_sync_now_clicked)
        ai_bottom_row.addWidget(self.sync_now_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        ai_card_layout.addLayout(ai_bottom_row)

        body_layout.addWidget(ai_card)
        body_layout.addSpacing(10)

        # Harsh quotes toggle card
        harsh_card = QFrame(body)
        harsh_card.setObjectName("harshBox")
        harsh_card.setStyleSheet(
            "#harshBox {"
            "  background-color: #1F1F23;"
            "  border: 1px solid #27272A;"
            "  border-radius: 12px;"
            "}"
        )
        harsh_layout = QHBoxLayout(harsh_card)
        harsh_layout.setContentsMargins(16, 11, 16, 11)
        harsh_layout.setSpacing(12)

        harsh_text_col = QVBoxLayout()
        harsh_text_col.setContentsMargins(0, 0, 0, 0)
        harsh_text_col.setSpacing(3)

        self.harsh_title_label = QLabel(tr(self._lang, "harsh_title"), harsh_card)
        self.harsh_title_label.setStyleSheet(
            "font-family: 'Segoe UI';"
            "font-size: 14px;"
            "font-weight: 700;"
            "color: #FAFAFA;"
            "background: transparent;"
            "border: none;"
        )
        harsh_text_col.addWidget(self.harsh_title_label)

        self.harsh_desc_label = QLabel(tr(self._lang, "harsh_desc_on"), harsh_card)
        self.harsh_desc_label.setWordWrap(True)
        self.harsh_desc_label.setStyleSheet(
            "font-family: 'Segoe UI';"
            "font-size: 12px;"
            "color: #A1A1AA;"
            "background: transparent;"
            "border: none;"
        )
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
        self.sticker_name_label.setStyleSheet(
            "font-family: 'Segoe UI';"
            "font-size: 13px;"
            "color: #71717A;"
            "background: transparent;"
            "border: none;"
        )
        sticker_row.addWidget(self.sticker_name_label, 1)

        self.choose_sticker_btn = QPushButton(tr(self._lang, "choose_sticker_btn"), body)
        self.choose_sticker_btn.setFixedHeight(36)
        self.choose_sticker_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.choose_sticker_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.choose_sticker_btn.setStyleSheet(self._secondary_btn_style(padding="0 14px", radius=10, color="#FAFAFA"))
        self.choose_sticker_btn.clicked.connect(self._on_choose_sticker)
        sticker_row.addWidget(self.choose_sticker_btn)

        self.remove_sticker_btn = QPushButton(tr(self._lang, "remove_sticker_btn"), body)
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
        body_layout.addSpacing(12)

        # Collapsible "Advanced" section (collapsed by default)
        self.advanced_toggle_btn = QPushButton(body)
        self.advanced_toggle_btn.setCheckable(True)
        self.advanced_toggle_btn.setChecked(False)
        self.advanced_toggle_btn.setFixedHeight(32)
        self.advanced_toggle_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.advanced_toggle_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.advanced_toggle_btn.setStyleSheet(
            "QPushButton {"
            "  background-color: transparent;"
            "  border: none;"
            "  text-align: left;"
            "  padding: 0 2px;"
            "  color: #A1A1AA;"
            "  font-family: 'Segoe UI';"
            "  font-size: 12px;"
            "  font-weight: 600;"
            "}"
            "QPushButton:hover {"
            "  color: #FAFAFA;"
            "}"
        )
        self.advanced_toggle_btn.clicked.connect(self._on_toggle_advanced)
        body_layout.addWidget(self.advanced_toggle_btn)

        self.advanced_panel = QFrame(body)
        self.advanced_panel.setObjectName("advancedPanel")
        self.advanced_panel.setStyleSheet(
            "#advancedPanel {"
            "  background-color: #1F1F23;"
            "  border: 1px solid #27272A;"
            "  border-radius: 12px;"
            "}"
        )
        adv_layout = QVBoxLayout(self.advanced_panel)
        adv_layout.setContentsMargins(14, 12, 14, 14)
        adv_layout.setSpacing(0)

        # Provider selector
        self.provider_section_label = self._make_section_label(tr(self._lang, "ai_provider_label"), self.advanced_panel)
        adv_layout.addWidget(self.provider_section_label)
        adv_layout.addSpacing(6)

        provider_box = QFrame(self.advanced_panel)
        provider_box.setObjectName("providerSwitch")
        provider_box.setStyleSheet(
            "#providerSwitch {"
            "  background-color: #18181B;"
            "  border: 1px solid #27272A;"
            "  border-radius: 10px;"
            "}"
        )
        provider_layout = QHBoxLayout(provider_box)
        provider_layout.setContentsMargins(3, 3, 3, 3)
        provider_layout.setSpacing(4)

        for slug, (label, _url, _model) in AI_PROVIDERS.items():
            pbtn = QPushButton(label, provider_box)
            pbtn.setCheckable(True)
            pbtn.setFixedHeight(30)
            pbtn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            pbtn.setCursor(Qt.CursorShape.PointingHandCursor)
            pbtn.clicked.connect(lambda _checked=False, s=slug: self._set_provider(s))
            self.provider_buttons[slug] = pbtn
            provider_layout.addWidget(pbtn, 1)

        adv_layout.addWidget(provider_box)
        adv_layout.addSpacing(10)

        # Personal AI API Key
        self.api_key_section_label = self._make_section_label(tr(self._lang, "api_key_label"), self.advanced_panel)
        adv_layout.addWidget(self.api_key_section_label)
        adv_layout.addSpacing(6)

        api_row = QHBoxLayout()
        api_row.setContentsMargins(0, 0, 0, 0)
        api_row.setSpacing(8)

        self.api_key_input = QLineEdit(self.advanced_panel)
        self.api_key_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.api_key_input.setPlaceholderText(tr(self._lang, "api_key_placeholder"))
        self.api_key_input.setFixedHeight(38)
        self.api_key_input.setStyleSheet(self._line_edit_style())
        api_row.addWidget(self.api_key_input, 1)

        self.toggle_key_btn = QPushButton(tr(self._lang, "show_key_btn"), self.advanced_panel)
        self.toggle_key_btn.setFixedHeight(38)
        self.toggle_key_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.toggle_key_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.toggle_key_btn.setStyleSheet(self._secondary_btn_style(padding="0 12px", radius=10, color="#A1A1AA"))
        self.toggle_key_btn.clicked.connect(self._on_toggle_api_visibility)
        api_row.addWidget(self.toggle_key_btn)

        adv_layout.addLayout(api_row)
        adv_layout.addSpacing(10)

        # Optional Proxy URL
        self.proxy_url_section_label = self._make_section_label(tr(self._lang, "proxy_url_label"), self.advanced_panel)
        adv_layout.addWidget(self.proxy_url_section_label)
        adv_layout.addSpacing(6)

        self.proxy_url_input = QLineEdit(self.advanced_panel)
        self.proxy_url_input.setPlaceholderText(tr(self._lang, "proxy_url_placeholder"))
        self.proxy_url_input.setFixedHeight(38)
        self.proxy_url_input.setStyleSheet(self._line_edit_style())
        adv_layout.addWidget(self.proxy_url_input)

        self.advanced_panel.hide()
        body_layout.addWidget(self.advanced_panel)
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
            self._secondary_btn_style(padding="0 18px", radius=10, color="#FAFAFA", weight=600)
        )
        self.test_btn.clicked.connect(self._on_test_window)
        bottom_row.addWidget(self.test_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        bottom_row.addStretch(1)

        self.toast_label = QLabel(tr(self._lang, "saved_toast"), body)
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

        self.save_btn = QPushButton(tr(self._lang, "save_btn"), body)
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
        self._apply_lang_button_styles()
        self._apply_provider_button_styles()

    @staticmethod
    def _line_edit_style() -> str:
        return (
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
        spin.setSuffix(f" {tr(self._lang, 'sec_unit')}")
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

    @staticmethod
    def _segmented_btn_style(is_active: bool) -> str:
        if is_active:
            return (
                "QPushButton {"
                "  background-color: #27272D;"
                "  color: #FAFAFA;"
                "  border: none;"
                "  border-radius: 7px;"
                "  font-family: 'Segoe UI';"
                "  font-size: 13px;"
                "  font-weight: 600;"
                "}"
            )
        return (
            "QPushButton {"
            "  background-color: transparent;"
            "  color: #A1A1AA;"
            "  border: none;"
            "  border-radius: 7px;"
            "  font-family: 'Segoe UI';"
            "  font-size: 13px;"
            "  font-weight: 400;"
            "}"
            "QPushButton:hover {"
            "  background-color: #1F1F23;"
            "  color: #FAFAFA;"
            "}"
        )

    def _apply_lang_button_styles(self) -> None:
        for code, btn in self.lang_buttons.items():
            is_active = code == self._lang
            btn.setChecked(is_active)
            btn.setStyleSheet(self._segmented_btn_style(is_active))

    def _apply_provider_button_styles(self) -> None:
        for slug, btn in self.provider_buttons.items():
            is_active = slug == self._ai_provider
            btn.setChecked(is_active)
            btn.setStyleSheet(self._segmented_btn_style(is_active))

    def _set_provider(self, provider: str) -> None:
        self._ai_provider = normalize_provider(provider)
        self._apply_provider_button_styles()

    def set_language(self, lang: str) -> None:
        """Switch UI language immediately without restarting."""
        self._lang = normalize_language(lang)
        self._apply_lang_button_styles()
        self._retranslate_ui()
        self.adjustSize()

    def _refresh_ai_stats_label(self) -> None:
        if not self.ai_mode_toggle.isChecked():
            self.ai_stats_label.setText(tr(self._lang, "ai_mode_off_desc"))
            self.sync_now_btn.setEnabled(False)
            return

        sync_running = self._sync_worker is not None and self._sync_worker.isRunning()
        self.sync_now_btn.setEnabled(not sync_running)

        try:
            store = QuoteStore(DB_FILE, QUOTES_FILE)
            store.import_builtin_quotes()
            stats = store.get_stats(self._lang, allow_harsh=self.harsh_toggle.isChecked())
        except (OSError, sqlite3.Error):
            stats = {"total": 0, "unseen": 0, "remote_updated_at": ""}

        total = int(stats.get("total") or 0)
        unseen = int(stats.get("unseen") or 0)
        short_date = format_short_date(str(stats.get("remote_updated_at") or ""))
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

        arrow = "▾" if self._advanced_expanded else "▸"
        self.advanced_toggle_btn.setText(f"{arrow}  {tr(self._lang, 'advanced_toggle')}")
        self.provider_section_label.setText(tr(self._lang, "ai_provider_label"))
        self.api_key_section_label.setText(tr(self._lang, "api_key_label"))
        self.api_key_input.setPlaceholderText(tr(self._lang, "api_key_placeholder"))
        self.proxy_url_section_label.setText(tr(self._lang, "proxy_url_label"))
        self.proxy_url_input.setPlaceholderText(tr(self._lang, "proxy_url_placeholder"))
        is_hidden = self.api_key_input.echoMode() == QLineEdit.EchoMode.Password
        self.toggle_key_btn.setText(tr(self._lang, "show_key_btn" if is_hidden else "hide_key_btn"))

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

    def _on_toggle_advanced(self, checked: bool) -> None:
        self._advanced_expanded = bool(checked)
        self.advanced_panel.setVisible(self._advanced_expanded)
        arrow = "▾" if self._advanced_expanded else "▸"
        self.advanced_toggle_btn.setText(f"{arrow}  {tr(self._lang, 'advanced_toggle')}")
        self.adjustSize()

    def _on_ai_mode_toggled(self, _checked: bool) -> None:
        self._refresh_ai_stats_label()

    def _on_sync_now_clicked(self) -> None:
        if self._sync_worker is not None and self._sync_worker.isRunning():
            return
        self.sync_now_btn.setEnabled(False)
        self.sync_now_btn.setText(tr(self._lang, "syncing_btn"))
        self._sync_worker = ManualSyncWorker(DB_FILE, QUOTES_FILE)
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
        config = read_env_config()
        self._lang = normalize_language(config["APP_LANGUAGE"])
        self._ai_provider = normalize_provider(config["AI_PROVIDER"])
        self.ai_mode_toggle.set_checked_instant(parse_bool(config["AI_MODE"], default=True))
        self.harsh_toggle.set_checked_instant(parse_bool(config["ALLOW_HARSH_QUOTES"], default=True))
        self.api_key_input.setText(config["AI_API_KEY"])
        self.proxy_url_input.setText(config["AI_PROXY_URL"])
        self.cooldown_spin.setValue(int(config["COOLDOWN_SEC"]))
        self.wake_delay_spin.setValue(int(config["WAKE_DELAY_SEC"]))
        self._apply_lang_button_styles()
        self._apply_provider_button_styles()
        self.refresh_autostart_status()
        self._retranslate_ui()

    def refresh_autostart_status(self) -> None:
        enabled = is_autostart_enabled()
        self.autostart_toggle.set_checked_instant(enabled)
        self._apply_autostart_label(enabled)

    def _apply_autostart_label(self, enabled: bool, error_msg: str = "") -> None:
        self._autostart_enabled = enabled
        self._autostart_error = error_msg

        if self._autostart_applying:
            self.autostart_dot.setStyleSheet("background-color: #F59E0B; border-radius: 4px; border: none;")
            self.autostart_status_label.setText(tr(self._lang, "autostart_applying"))
            self.autostart_status_label.setStyleSheet(
                "font-family: 'Segoe UI'; font-size: 12px; color: #A1A1AA; background: transparent; border: none;"
            )
            return

        if error_msg:
            self.autostart_dot.setStyleSheet("background-color: #EF4444; border-radius: 4px; border: none;")
            self.autostart_status_label.setText(error_msg)
            self.autostart_status_label.setStyleSheet(
                "font-family: 'Segoe UI'; font-size: 12px; color: #EF4444; background: transparent; border: none;"
            )
            return

        if enabled:
            self.autostart_dot.setStyleSheet("background-color: #22C55E; border-radius: 4px; border: none;")
            self.autostart_status_label.setText(tr(self._lang, "autostart_on"))
            self.autostart_status_label.setStyleSheet(
                "font-family: 'Segoe UI'; font-size: 12px; color: #A1A1AA; background: transparent; border: none;"
            )
        else:
            self.autostart_dot.setStyleSheet("background-color: #71717A; border-radius: 4px; border: none;")
            self.autostart_status_label.setText(tr(self._lang, "autostart_off"))
            self.autostart_status_label.setStyleSheet(
                "font-family: 'Segoe UI'; font-size: 12px; color: #71717A; background: transparent; border: none;"
            )

    def _on_autostart_toggled(self, checked: bool) -> None:
        if self._task_worker is not None and self._task_worker.isRunning():
            return
        self._autostart_applying = True
        self.autostart_toggle.setEnabled(False)
        self._apply_autostart_label(self._autostart_enabled)

        self._task_worker = TaskToggleWorker(checked, lang=self._lang)
        self._task_worker.completed.connect(self._on_task_toggle_finished)
        self._task_worker.start()

    def _on_task_toggle_finished(self, actual_enabled: bool, error_msg: str) -> None:
        self._autostart_applying = False
        self.autostart_toggle.setEnabled(True)
        self.autostart_toggle.set_checked_instant(actual_enabled)
        self._apply_autostart_label(actual_enabled, error_msg)

    def _on_toggle_api_visibility(self) -> None:
        is_hidden = self.api_key_input.echoMode() == QLineEdit.EchoMode.Password
        if is_hidden:
            self.api_key_input.setEchoMode(QLineEdit.EchoMode.Normal)
            self.toggle_key_btn.setText(tr(self._lang, "hide_key_btn"))
        else:
            self.api_key_input.setEchoMode(QLineEdit.EchoMode.Password)
            self.toggle_key_btn.setText(tr(self._lang, "show_key_btn"))

    def _refresh_sticker_status(self) -> None:
        sticker = get_current_sticker_path()
        if sticker is not None:
            self.sticker_name_label.setText(sticker.name)
            self.sticker_name_label.setStyleSheet(
                "font-family: 'Segoe UI'; font-size: 13px; color: #FAFAFA; background: transparent; border: none;"
            )
            self.remove_sticker_btn.setEnabled(True)
        else:
            self.sticker_name_label.setText(tr(self._lang, "sticker_none"))
            self.sticker_name_label.setStyleSheet(
                "font-family: 'Segoe UI'; font-size: 13px; color: #71717A; background: transparent; border: none;"
            )
            self.remove_sticker_btn.setEnabled(False)

    def _on_choose_sticker(self) -> None:
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            tr(self._lang, "sticker_dialog_title"),
            str(BASE_DIR),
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
            self._show_toast(tr(self._lang, "sticker_err_save"), is_error=True)
            return

        self._refresh_sticker_status()

    def _on_remove_sticker(self) -> None:
        try:
            for old_name in ("sticker.png", "sticker.jpg"):
                old_path = ASSETS_DIR / old_name
                if old_path.exists():
                    old_path.unlink()
        except OSError:
            self._show_toast(tr(self._lang, "sticker_err_remove"), is_error=True)
            return
        self._refresh_sticker_status()

    def _on_save_clicked(self) -> None:
        try:
            save_env_config(
                api_key=self.api_key_input.text().strip(),
                cooldown_sec=self.cooldown_spin.value(),
                wake_delay_sec=self.wake_delay_spin.value(),
                app_language=self._lang,
                allow_harsh_quotes=self.harsh_toggle.isChecked(),
                ai_mode=self.ai_mode_toggle.isChecked(),
                ai_provider=self._ai_provider,
                ai_proxy_url=self.proxy_url_input.text().strip(),
            )
        except OSError:
            self._show_toast(tr(self._lang, "save_err_toast"), is_error=True)
            return
        self._show_toast(tr(self._lang, "saved_toast"))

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

        api_key = self.api_key_input.text().strip()
        proxy_url = self.proxy_url_input.text().strip()
        ai_mode = self.ai_mode_toggle.isChecked()
        allow_harsh = self.harsh_toggle.isChecked()

        # Instant preview from SQLite when no personal live API key/proxy is configured
        if not api_key and not proxy_url:
            store = QuoteStore(DB_FILE, QUOTES_FILE)
            store.import_builtin_quotes()
            record = store.next_quote(self._lang, ai_mode=ai_mode, allow_harsh=allow_harsh)
            stats = store.get_stats(self._lang, allow_harsh=allow_harsh)
            remote_updated = str(stats.get("remote_updated_at") or "")
            if record is not None:
                self._open_preview_window(record.text, record.source, remote_updated, store=store)
                self._refresh_ai_stats_label()
                return

        self.test_btn.setEnabled(False)
        self.test_btn.setText(tr(self._lang, "loading_btn"))
        self._preview_worker = focus_popup.QuoteWorker(
            api_key=api_key,
            use_offline=False,
            lang=self._lang,
            allow_harsh=allow_harsh,
            provider=self._ai_provider,
            proxy_url=proxy_url,
            db_path=DB_FILE,
            quotes_file=QUOTES_FILE,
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
        import focus_popup

        if self._preview_window is not None:
            self._preview_window.force_close()

        api_key = self.api_key_input.text().strip()
        proxy_url = self.proxy_url_input.text().strip()
        is_ai = source in ("shared_ai", "live_ai")
        self._preview_window = focus_popup.FocusQuoteWindow(
            initial_quote=quote_text,
            initial_is_ai=is_ai,
            api_key=api_key,
            use_offline=False,
            cooldown_sec=float(self.cooldown_spin.value()),
            on_open_settings=self._focus_from_preview,
            lang=self._lang,
            allow_harsh=self.harsh_toggle.isChecked(),
            initial_source=source,
            remote_updated_at=remote_updated_at,
            ai_provider=self._ai_provider,
            proxy_url=proxy_url,
            ai_mode=self.ai_mode_toggle.isChecked(),
            store=store or QuoteStore(DB_FILE, QUOTES_FILE),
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
