"""Unit and GUI tests for settings_window."""

from __future__ import annotations

import base64
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from PyQt6.QtGui import QColor, QImage
from PyQt6.QtWidgets import QFileDialog

import quote_store
import settings_window


# --------------------------------------------------------------------------- #
# _parse_int_clamped
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    ("raw", "default", "expected"),
    [
        ("5", 3, 5),
        ("-2", 3, 0),
        ("99", 3, 15),
        ("2.6", 3, 3),
        ("", 3, 3),
        (None, 3, 3),
        ("bad", 3, 3),
        ("inf", 3, 3),
        ("-inf", 3, 3),
        ("nan", 3, 3),
    ],
)
def test_parse_int_clamped(raw, default, expected):
    assert settings_window._parse_int_clamped(raw, default) == expected


# --------------------------------------------------------------------------- #
# read_env_config / save_env_config
# --------------------------------------------------------------------------- #
def test_save_and_read_env_config_preserves_comments_and_sanitizes(tmp_path, monkeypatch):
    env_file = tmp_path / ".env"
    env_file.write_text("# Keep this comment\nCUSTOM_KEY=keep_me\nCOOLDOWN_SEC=1\n", encoding="utf-8")
    monkeypatch.setattr(settings_window, "ENV_FILE", env_file)

    settings_window.save_env_config(
        "sk-abc\r\nFAKE=1",
        cooldown_sec=25,
        wake_delay_sec=-3,
        app_language="kk",
        allow_harsh_quotes=False,
        ai_mode=False,
        ai_provider="groq",
        ai_proxy_url="https://proxy.example.com\n",
    )

    content = env_file.read_text(encoding="utf-8")
    assert "# Keep this comment" in content
    assert "CUSTOM_KEY=keep_me" in content
    assert "\nFAKE=1" not in content
    assert "AI_API_KEY=sk-abcFAKE=1\n" in content
    assert "APP_LANGUAGE=kk\n" in content
    assert "AI_MODE=false\n" in content
    assert "ALLOW_HARSH_QUOTES=false\n" in content
    assert "AI_PROVIDER=groq\n" in content
    assert "AI_PROXY_URL=https://proxy.example.com\n" in content

    cfg = settings_window.read_env_config()
    assert cfg["APP_LANGUAGE"] == "kk"
    assert cfg["AI_MODE"] == "false"
    assert cfg["ALLOW_HARSH_QUOTES"] == "false"
    assert cfg["AI_PROVIDER"] == "groq"
    assert cfg["AI_API_KEY"] == "sk-abcFAKE=1"
    assert cfg["AI_PROXY_URL"] == "https://proxy.example.com"
    assert cfg["COOLDOWN_SEC"] == "15"
    assert cfg["WAKE_DELAY_SEC"] == "0"


def test_read_env_config_deepseek_key_fallback_and_unknown_language(tmp_path, monkeypatch):
    env_file = tmp_path / ".env"
    env_file.write_text(
        "APP_LANGUAGE=de\nALLOW_HARSH_QUOTES=1\nDEEPSEEK_API_KEY=sk-legacy-ds\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(settings_window, "ENV_FILE", env_file)

    cfg = settings_window.read_env_config()
    assert cfg["APP_LANGUAGE"] == "ru"
    assert cfg["AI_MODE"] == "true"
    assert cfg["ALLOW_HARSH_QUOTES"] == "true"
    assert cfg["AI_API_KEY"] == "sk-legacy-ds"


# --------------------------------------------------------------------------- #
# PowerShell quoting & base64 encoding helpers
# --------------------------------------------------------------------------- #
def test_ps_quote_escapes_single_quotes():
    assert settings_window._ps_quote("C:\\O'Brien\\app.ps1") == "'C:\\O''Brien\\app.ps1'"


def test_ps_encoded_utf16le_roundtrip():
    script = "Write-Host 'Привет мир'"
    encoded = settings_window._ps_encoded(script)
    decoded = base64.b64decode(encoded).decode("utf-16-le")
    assert decoded == script


# --------------------------------------------------------------------------- #
# PowerShell BOM, parsing, subprocess decoding & Task Scheduler XML checks
# --------------------------------------------------------------------------- #
def test_powershell_scripts_have_utf8_bom():
    root = Path(__file__).resolve().parent.parent
    for name in ("install_task.ps1", "uninstall_task.ps1", "create_shortcut.ps1"):
        raw = (root / name).read_bytes()
        assert raw.startswith(b"\xef\xbb\xbf"), f"{name} is missing UTF-8 BOM"


def test_powershell_scripts_are_ascii_safe():
    root = Path(__file__).resolve().parent.parent
    for name in ("install_task.ps1", "uninstall_task.ps1", "create_shortcut.ps1", "build.ps1"):
        raw = (root / name).read_bytes()
        assert raw.decode("utf-8-sig").isascii(), f"{name} contains non-ASCII characters"


@pytest.mark.skipif(sys.platform != "win32", reason="Windows PowerShell 5.1 only")
def test_powershell_scripts_parse_cleanly_on_windows():
    root = Path(__file__).resolve().parent.parent
    for name in ("install_task.ps1", "uninstall_task.ps1", "create_shortcut.ps1", "build.ps1"):
        script_path = str(root / name)
        ps_cmd = (
            "$errs = $null; "
            f"[System.Management.Automation.Language.Parser]::ParseFile('{script_path}', [ref]$null, [ref]$errs) | Out-Null; "
            "if ($errs.Count -gt 0) { $errs | ForEach-Object { Write-Error $_.Message }; exit 1 }"
        )
        res = subprocess.run(
            ["powershell.exe", "-NoProfile", "-Command", ps_cmd],
            capture_output=True,
            timeout=10,
        )
        assert res.returncode == 0, (
            f"{name} failed Windows PowerShell parse: "
            f"{settings_window._decode_subprocess_output(res.stderr)}"
        )


def test_decode_subprocess_output_handles_utf8_utf16_and_cp866():
    assert settings_window._decode_subprocess_output("Ошибка доступа".encode()) == "Ошибка доступа"
    assert (
        settings_window._decode_subprocess_output(b"\xff\xfe" + "Ошибка".encode("utf-16-le"))
        == "Ошибка"
    )
    assert settings_window._decode_subprocess_output("Ошибка запуска".encode("cp866")) == "Ошибка запуска"


def _make_task_xml(command: str, arguments: str = "", enabled: str = "true") -> bytes:
    args_xml = f"<Arguments>{arguments}</Arguments>" if arguments else ""
    xml_str = (
        '<?xml version="1.0" encoding="UTF-16"?>\n'
        '<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">\n'
        f"  <Settings><Enabled>{enabled}</Enabled></Settings>\n"
        f"  <Actions><Exec><Command>{command}</Command>{args_xml}</Exec></Actions>\n"
        "</Task>\n"
    )
    return xml_str.encode("utf-8")


def test_is_task_xml_active_for_current_app(tmp_path, monkeypatch):
    fake_base = tmp_path / "app"
    fake_base.mkdir()
    script_file = fake_base / "focus_popup.py"
    script_file.write_text("# stub\n", encoding="utf-8")
    exe_file = fake_base / "FocusQuote.exe"
    exe_file.write_bytes(b"exe")
    other_exe = tmp_path / "other" / "FocusQuote.exe"
    other_exe.parent.mkdir()
    other_exe.write_bytes(b"old-exe")

    monkeypatch.setattr(settings_window, "BASE_DIR", fake_base)
    monkeypatch.setattr(sys, "frozen", False, raising=False)

    # Valid script task (with UTF-16 XML header in 8-bit UTF-8 bytes)
    valid_script_xml = _make_task_xml(sys.executable, f'"{script_file}"')
    assert settings_window._is_task_xml_active_for_current_app(valid_script_xml) is True

    # Disabled task in Task Scheduler
    disabled_xml = _make_task_xml(sys.executable, f'"{script_file}"', enabled="false")
    assert settings_window._is_task_xml_active_for_current_app(disabled_xml) is False

    # Missing executable path
    missing_exe_xml = _make_task_xml(str(tmp_path / "missing_pythonw.exe"), f'"{script_file}"')
    assert settings_window._is_task_xml_active_for_current_app(missing_exe_xml) is False

    # Moved or missing focus_popup.py in script mode
    moved_script_xml = _make_task_xml(sys.executable, f'"{tmp_path / "elsewhere" / "focus_popup.py"}"')
    assert settings_window._is_task_xml_active_for_current_app(moved_script_xml) is False

    # Frozen mode matching sys.executable vs pointing to an old executable
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(exe_file))
    assert settings_window._is_task_xml_active_for_current_app(_make_task_xml(f'"{exe_file}"')) is True
    assert settings_window._is_task_xml_active_for_current_app(_make_task_xml(f'"{other_exe}"')) is False


def test_is_autostart_enabled_uses_schtasks_xml(tmp_path, monkeypatch):
    fake_base = tmp_path / "app"
    fake_base.mkdir()
    script_file = fake_base / "focus_popup.py"
    script_file.write_text("# stub\n", encoding="utf-8")
    monkeypatch.setattr(settings_window, "BASE_DIR", fake_base)
    monkeypatch.setattr(sys, "frozen", False, raising=False)

    monkeypatch.setattr(
        settings_window.subprocess,
        "run",
        lambda *args, **kwargs: SimpleNamespace(returncode=1, stdout=b""),
    )
    assert settings_window.is_autostart_enabled() is False

    valid_xml = _make_task_xml(sys.executable, f'"{script_file}"')
    monkeypatch.setattr(
        settings_window.subprocess,
        "run",
        lambda *args, **kwargs: SimpleNamespace(returncode=0, stdout=valid_xml),
    )
    assert settings_window.is_autostart_enabled() is True


# --------------------------------------------------------------------------- #
# GUI widget tests
# --------------------------------------------------------------------------- #
@pytest.mark.gui
def test_settings_window_no_advanced_or_ai_toggle_and_sticker_safety(qtbot, tmp_path, monkeypatch):
    assets_dir = tmp_path / "assets"
    assets_dir.mkdir()
    existing_sticker = assets_dir / "sticker.png"
    img = QImage(16, 16, QImage.Format.Format_RGBA8888)
    img.fill(QColor("#22C55E"))
    assert img.save(str(existing_sticker), "PNG")

    corrupt_file = tmp_path / "corrupt.png"
    corrupt_file.write_bytes(b"not-a-valid-png")

    env_file = tmp_path / ".env"
    monkeypatch.setattr(settings_window, "ASSETS_DIR", assets_dir)
    monkeypatch.setattr(settings_window, "ENV_FILE", env_file)
    monkeypatch.setattr(settings_window, "DB_FILE", tmp_path / "focusquote.db")
    monkeypatch.setattr(settings_window, "is_autostart_enabled", lambda: False)

    win = settings_window.SettingsWindow()
    qtbot.addWidget(win)
    win.show()

    # Advanced section and second AI toggle must not exist
    assert not hasattr(win, "advanced_panel")
    assert not hasattr(win, "advanced_toggle_btn")
    assert not hasattr(win, "ai_mode_toggle")
    assert not hasattr(win, "api_key_input")
    assert not hasattr(win, "proxy_url_input")

    # Selecting corrupt image must fail safely without deleting existing sticker
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *args, **kwargs: (str(corrupt_file), ""))
    win._on_choose_sticker()
    assert existing_sticker.is_file()
    assert win.toast_label.text() == "Некорректный файл изображения"

    # Selecting the already active sticker path must not delete it
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *args, **kwargs: (str(existing_sticker), ""))
    win._on_choose_sticker()
    assert existing_sticker.is_file()
    assert win.sticker_name_label.text() == "sticker.png"

    win.close()


@pytest.mark.gui
def test_settings_window_live_language_switching_and_save_preserves_env(qtbot, tmp_path, monkeypatch):
    env_file = tmp_path / ".env"
    env_file.write_text(
        "AI_API_KEY=sk-existing\nAI_PROVIDER=openrouter\nAI_PROXY_URL=https://proxy.example.com\n",
        encoding="utf-8",
    )
    db_file = tmp_path / "focusquote.db"
    monkeypatch.setattr(settings_window, "ENV_FILE", env_file)
    monkeypatch.setattr(settings_window, "DB_FILE", db_file)
    monkeypatch.setattr(settings_window, "ASSETS_DIR", tmp_path / "assets")
    monkeypatch.setattr(settings_window, "is_autostart_enabled", lambda: False)

    win = settings_window.SettingsWindow()
    qtbot.addWidget(win)
    win.show()

    # Default Russian labels
    assert win.ai_mode_title_label.text() == "База фраз"
    assert win.sync_now_btn.text() == "Обновить"
    assert win.sync_now_btn.isEnabled() is True

    # Switch to Kazakh
    win.lang_buttons["kk"].click()
    assert win.header_title_label.text() == "БАПТАУЛАР · FOCUSQUOTE"
    assert win.autostart_title_label.text() == "Автоіске қосу"
    assert win.ai_mode_title_label.text() == "Фразалар базасы"
    assert win.sync_now_btn.text() == "Жаңарту"
    assert win.harsh_title_label.text() == "Қатаң фразалар"
    assert win.cooldown_spin.suffix() == " с"
    assert win.test_btn.text() == "Терезені тексеру"
    assert win.save_btn.text() == "Сақтау"

    # Toggle harsh off and switch to English
    win.harsh_toggle.setChecked(False)
    win.lang_buttons["en"].click()
    assert win.header_title_label.text() == "SETTINGS · FOCUSQUOTE"
    assert win.autostart_title_label.text() == "Autostart"
    assert win.ai_mode_title_label.text() == "Quote library"
    assert win.sync_now_btn.text() == "Update"
    assert win.harsh_title_label.text() == "Blunt quotes"
    assert win.harsh_desc_label.text() == "Calm, neutral focus reminders only"
    assert win.cooldown_spin.suffix() == " s"
    assert win.test_btn.text() == "Preview card"
    assert win.save_btn.text() == "Save"

    # Save and verify existing .env credentials/provider are preserved
    win._on_save_clicked()
    assert win.toast_label.text() == "Saved"
    saved = settings_window.read_env_config()
    assert saved["APP_LANGUAGE"] == "en"
    assert saved["AI_MODE"] == "true"
    assert saved["ALLOW_HARSH_QUOTES"] == "false"
    assert saved["AI_API_KEY"] == "sk-existing"
    assert saved["AI_PROVIDER"] == "openrouter"
    assert saved["AI_PROXY_URL"] == "https://proxy.example.com"

    win.close()


@pytest.mark.gui
def test_settings_window_manual_sync_updates_stats(qtbot, tmp_path, monkeypatch):
    env_file = tmp_path / ".env"
    db_file = tmp_path / "focusquote.db"
    monkeypatch.setattr(settings_window, "ENV_FILE", env_file)
    monkeypatch.setattr(settings_window, "DB_FILE", db_file)
    monkeypatch.setattr(settings_window, "ASSETS_DIR", tmp_path / "assets")
    monkeypatch.setattr(settings_window, "is_autostart_enabled", lambda: False)
    monkeypatch.setattr(quote_store.QuoteStore, "sync_from_remote", lambda self, timeout=2.5: (True, 7))

    win = settings_window.SettingsWindow()
    qtbot.addWidget(win)
    win.show()

    win.sync_now_btn.click()
    qtbot.waitUntil(lambda: win.sync_now_btn.isEnabled(), timeout=3000)
    assert win.toast_label.text() == "+7"

    win.close()


@pytest.mark.gui
def test_settings_window_save_preserves_ai_mode_false(qtbot, tmp_path, monkeypatch):
    env_file = tmp_path / ".env"
    env_file.write_text("AI_MODE=false\nAPP_LANGUAGE=ru\n", encoding="utf-8")
    db_file = tmp_path / "focusquote.db"
    monkeypatch.setattr(settings_window, "ENV_FILE", env_file)
    monkeypatch.setattr(settings_window, "DB_FILE", db_file)
    monkeypatch.setattr(settings_window, "ASSETS_DIR", tmp_path / "assets")
    monkeypatch.setattr(settings_window, "is_autostart_enabled", lambda: False)

    win = settings_window.SettingsWindow()
    qtbot.addWidget(win)
    win.show()

    assert win._ai_mode is False
    win._on_save_clicked()
    saved = settings_window.read_env_config()
    assert saved["AI_MODE"] == "false"

    win.close()


def test_task_toggle_worker_uac_fallback_no_encoded_command_and_timeout(tmp_path, monkeypatch):
    script_file = tmp_path / "install_task.ps1"
    script_file.write_text("# stub\n", encoding="utf-8")
    monkeypatch.setattr(settings_window, "SCRIPTS_DIR", tmp_path)
    monkeypatch.setattr(settings_window, "BASE_DIR", tmp_path)
    monkeypatch.setattr(settings_window, "is_autostart_enabled", lambda: False)

    calls: list[dict[str, object]] = []

    def fake_run(cmd, **kwargs):
        calls.append({"cmd": cmd, "kwargs": kwargs})
        return SimpleNamespace(returncode=1, stdout=b"", stderr=b"")

    monkeypatch.setattr(settings_window.subprocess, "run", fake_run)
    worker = settings_window.TaskToggleWorker(True, lang="en")
    results: list[tuple[bool, str]] = []
    worker.completed.connect(lambda enabled, err: results.append((enabled, err)))
    worker.run()

    assert len(calls) == 2
    elevated_cmd = calls[1]["cmd"]
    elevated_kwargs = calls[1]["kwargs"]
    assert "-EncodedCommand" not in elevated_cmd
    assert elevated_kwargs["timeout"] == settings_window.ELEVATED_SUBPROCESS_TIMEOUT_SEC
    assert results == [(False, "Failed to update autostart")]

    # TimeoutExpired on the elevated call must emit localized timeout error cleanly
    calls.clear()
    results.clear()

    def fake_run_timeout(cmd, **kwargs):
        calls.append({"cmd": cmd, "kwargs": kwargs})
        if len(calls) == 2:
            raise settings_window.subprocess.TimeoutExpired(cmd=cmd, timeout=kwargs["timeout"])
        return SimpleNamespace(returncode=1, stdout=b"", stderr=b"")

    monkeypatch.setattr(settings_window.subprocess, "run", fake_run_timeout)
    worker2 = settings_window.TaskToggleWorker(True, lang="en")
    worker2.completed.connect(lambda enabled, err: results.append((enabled, err)))
    worker2.run()

    assert len(calls) == 2
    assert results == [(False, "Operation timed out")]
