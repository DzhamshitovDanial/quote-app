"""Compatibility re-exports for FocusQuote settings window and helpers."""

from __future__ import annotations

from focusquote.paths import (
    ASSETS_DIR,
    BASE_DIR,
    DB_FILE,
    ENV_FILE,
    SCRIPTS_DIR,
    _parse_int_clamped,
    get_current_sticker_path,
    read_env_config,
    save_env_config,
)
from focusquote.settings_ui import ManualSyncWorker, SettingsWindow, ToggleSwitch
from focusquote.win_platform import (
    ELEVATED_SUBPROCESS_TIMEOUT_SEC,
    TaskToggleWorker,
    _decode_subprocess_output,
    _is_task_xml_active_for_current_app,
    _ps_encoded,
    _ps_quote,
    is_autostart_enabled,
    subprocess,
)

__all__ = [
    "ASSETS_DIR",
    "BASE_DIR",
    "DB_FILE",
    "ELEVATED_SUBPROCESS_TIMEOUT_SEC",
    "ENV_FILE",
    "ManualSyncWorker",
    "SCRIPTS_DIR",
    "SettingsWindow",
    "TaskToggleWorker",
    "ToggleSwitch",
    "_decode_subprocess_output",
    "_is_task_xml_active_for_current_app",
    "_parse_int_clamped",
    "_ps_encoded",
    "_ps_quote",
    "get_current_sticker_path",
    "is_autostart_enabled",
    "read_env_config",
    "save_env_config",
    "subprocess",
]
