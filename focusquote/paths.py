"""Centralized path resolution, provider metadata, and .env config persistence."""

from __future__ import annotations

import math
import os
import re
import sys
import tempfile
from pathlib import Path

from dotenv import dotenv_values

from i18n import DEFAULT_LANGUAGE, normalize_language, parse_bool


def _resolve_resource_dir() -> Path:
    """Return directory containing bundled read-only resources (quotes.json, assets, scripts)."""
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
    return Path(__file__).resolve().parent.parent


def _resolve_app_dir() -> Path:
    """Return the application directory (where the executable or script resides)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def _is_dir_writable(path: Path) -> bool:
    """Check whether files can be created inside the given directory."""
    try:
        path.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=path, prefix=".fq_probe_", delete=True):
            pass
        return True
    except OSError:
        return False


def _resolve_state_dir(fallback_dir: Path | None = None) -> Path:
    """Return a writable directory for runtime state.

    Uses %LOCALAPPDATA%\\FocusQuote on Windows so the app keeps working when
    installed into a read-only location such as Program Files. Falls back to
    the project directory for development or non-Windows platforms.
    """
    local_appdata = os.environ.get("LOCALAPPDATA", "").strip()
    if sys.platform == "win32" and local_appdata:
        state_dir = Path(local_appdata) / "FocusQuote"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            return state_dir
        except OSError:
            pass
    return fallback_dir if fallback_dir is not None else _resolve_app_dir()


def _resolve_config_dir(app_dir: Path, state_dir: Path) -> Path:
    """Return writable directory for .env, focusquote.db, and user stickers."""
    return app_dir if _is_dir_writable(app_dir) else state_dir


RESOURCE_DIR = _resolve_resource_dir()
APP_DIR = _resolve_app_dir()
BASE_DIR = APP_DIR
STATE_DIR = _resolve_state_dir(APP_DIR)
CONFIG_DIR = _resolve_config_dir(APP_DIR, STATE_DIR)
SCRIPTS_DIR = RESOURCE_DIR

QUOTES_FILE = RESOURCE_DIR / "quotes.json"
DB_FILE = CONFIG_DIR / "focusquote.db"
ASSETS_DIR = CONFIG_DIR / "assets"
RESOURCE_ASSETS_DIR = RESOURCE_DIR / "assets"
_bundled_icon = RESOURCE_ASSETS_DIR / "icon.ico"
ICON_FILE = _bundled_icon if _bundled_icon.is_file() else (ASSETS_DIR / "icon.ico")
ENV_FILE = CONFIG_DIR / ".env"
LAST_QUOTE_FILE = STATE_DIR / "last_quote.txt"

TASK_NAME = "FocusQuote"
ENV_KEY_RE = re.compile(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=")

DEFAULT_AI_PROVIDER = "deepseek"
AI_PROVIDERS: dict[str, tuple[str, str, str]] = {
    "deepseek": ("DeepSeek", "https://api.deepseek.com/chat/completions", "deepseek-chat"),
    "openrouter": ("OpenRouter", "https://openrouter.ai/api/v1/chat/completions", "deepseek/deepseek-chat"),
    "groq": ("Groq", "https://api.groq.com/openai/v1/chat/completions", "llama-3.3-70b-versatile"),
}
AI_API_URL = AI_PROVIDERS[DEFAULT_AI_PROVIDER][1]
AI_MODEL = AI_PROVIDERS[DEFAULT_AI_PROVIDER][2]


def normalize_provider(raw: str | None) -> str:
    """Normalize AI provider slug to one of ('deepseek', 'openrouter', 'groq')."""
    cleaned = str(raw or "").strip().lower()
    if cleaned in AI_PROVIDERS:
        return cleaned
    return DEFAULT_AI_PROVIDER


def get_provider_display_name(provider: str | None) -> str:
    """Return human-readable provider label."""
    code = normalize_provider(provider)
    return AI_PROVIDERS[code][0]


def get_api_key_from_env() -> str:
    """Read AI_API_KEY with backward-compatible fallback to DEEPSEEK_API_KEY."""
    return (os.getenv("AI_API_KEY") or os.getenv("DEEPSEEK_API_KEY") or "").strip()


def parse_non_negative_float(raw_value: str | None, default: float) -> float:
    """Parse a finite float environment setting and clamp it to >= 0."""
    if raw_value is None or not raw_value.strip():
        return default
    try:
        parsed = float(raw_value.strip())
    except ValueError:
        return default
    if not math.isfinite(parsed):
        return default
    return max(0.0, parsed)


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


def format_short_date(iso_date: str | None) -> str:
    """Convert YYYY-MM-DD to DD.MM for compact display in the popup subtitle."""
    raw = str(iso_date or "").strip()
    if not raw:
        return ""
    match = re.match(r"^(\d{4})-(\d{2})-(\d{2})", raw)
    if match:
        return f"{match.group(3)}.{match.group(2)}"
    return raw[:10]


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
