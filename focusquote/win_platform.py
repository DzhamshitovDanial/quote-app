"""Windows-specific utilities: single-instance mutex, Task Scheduler checks, and UAC autostart."""

from __future__ import annotations

import base64
import ctypes
import locale
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

from PyQt6.QtCore import QThread, pyqtSignal

from focusquote import paths
from i18n import DEFAULT_LANGUAGE, normalize_language, tr

ERROR_ALREADY_EXISTS = 183
MUTEX_NAME = "Local\\FocusQuoteSingleInstanceMutex"
SETTINGS_MUTEX_NAME = "Local\\FocusQuoteSettingsSingleInstanceMutex"

CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
ELEVATED_SUBPROCESS_TIMEOUT_SEC = 30


def _get_kernel32():
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
    kernel32.CreateMutexW.restype = wintypes.HANDLE
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL
    return kernel32


def try_acquire_single_instance_mutex(mutex_name: str = MUTEX_NAME) -> tuple[int | None, bool]:
    """Try acquiring a Windows named mutex without exiting on contention."""
    if sys.platform != "win32":
        return None, True
    kernel32 = _get_kernel32()
    ctypes.set_last_error(0)
    handle = kernel32.CreateMutexW(None, False, mutex_name)
    if not handle:
        return None, True
    if ctypes.get_last_error() == ERROR_ALREADY_EXISTS:
        kernel32.CloseHandle(handle)
        return None, False
    return int(handle), True


def acquire_single_instance_mutex(mutex_name: str = MUTEX_NAME) -> int | None:
    """Acquire a Windows named mutex to prevent overlapping windows."""
    handle, acquired = try_acquire_single_instance_mutex(mutex_name)
    if not acquired:
        sys.exit(0)
    return handle


def release_single_instance_mutex(handle: int | None) -> None:
    """Release the Windows named mutex handle on exit."""
    if handle and sys.platform == "win32":
        _get_kernel32().CloseHandle(handle)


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
            expected_script = (paths.BASE_DIR / "focus_popup.py").resolve()
            if os.path.normcase(str(arg_path.resolve())) != os.path.normcase(str(expected_script)):
                return False

    return True


def is_autostart_enabled() -> bool:
    """Check whether the FocusQuote task exists, is enabled, and points to this app."""
    try:
        result = subprocess.run(
            ["schtasks", "/Query", "/TN", paths.TASK_NAME, "/XML"],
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
    venv_pythonw = paths.BASE_DIR / ".venv" / "Scripts" / "pythonw.exe"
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
            script_path = paths.SCRIPTS_DIR / script_name
            if not script_path.is_file():
                script_path = paths.BASE_DIR / script_name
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

            # Retry with Windows UAC elevation using a private temp directory and runner script
            with tempfile.TemporaryDirectory(prefix="focusquote_task_") as tmp_dir:
                tmp_path = Path(tmp_dir)
                err_file = tmp_path / "error.txt"
                runner_ps1 = tmp_path / "run_elevated.ps1"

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
                runner_ps1.write_text(inner_ps, encoding="utf-8-sig")

                runner_arg = f'-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File "{runner_ps1}"'
                outer_ps = (
                    "Start-Process -FilePath 'powershell.exe' "
                    f"-ArgumentList {_ps_quote(runner_arg)} "
                    "-Verb RunAs -Wait -WindowStyle Hidden"
                )
                try:
                    elevated = subprocess.run(
                        [
                            "powershell.exe",
                            "-NoProfile",
                            "-WindowStyle",
                            "Hidden",
                            "-Command",
                            outer_ps,
                        ],
                        cwd=str(script_path.parent),
                        capture_output=True,
                        creationflags=CREATE_NO_WINDOW,
                        timeout=ELEVATED_SUBPROCESS_TIMEOUT_SEC,
                    )
                except subprocess.TimeoutExpired:
                    self.completed.emit(
                        is_autostart_enabled(),
                        tr(self._lang, "autostart_err_timeout"),
                    )
                    return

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
        except Exception as exc:
            msg = (
                str(exc).strip().splitlines()[0][:120]
                if str(exc).strip()
                else tr(self._lang, "autostart_err_failed")
            )
            self.completed.emit(is_autostart_enabled(), msg)
