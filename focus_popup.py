"""FocusQuote — компактное всплывающее окно против прокрастинации для Windows 11."""

from __future__ import annotations

import argparse
import ctypes
import html
import json
import logging
import math
import os
import random
import re
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv
from PyQt6.QtCore import (
    QEasingCurve,
    QPoint,
    QPropertyAnimation,
    QRectF,
    QSize,
    Qt,
    QThread,
    QTimer,
    QVariantAnimation,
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
    QPainterPath,
    QPen,
    QPixmap,
)
from PyQt6.QtWidgets import (
    QApplication,
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

import text_utils
from i18n import DEFAULT_LANGUAGE, normalize_language, parse_bool, tr
from quote_store import QuoteStore

__version__ = "1.2.0"


def _resolve_resource_dir() -> Path:
    """Return directory containing bundled read-only resources (quotes.json, assets, scripts)."""
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
    return Path(__file__).resolve().parent


def _resolve_app_dir() -> Path:
    """Return the application directory (where the executable or script resides)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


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

QUOTES_FILE = RESOURCE_DIR / "quotes.json"
DB_FILE = CONFIG_DIR / "focusquote.db"
ASSETS_DIR = CONFIG_DIR / "assets"
RESOURCE_ASSETS_DIR = RESOURCE_DIR / "assets"
_bundled_icon = RESOURCE_ASSETS_DIR / "icon.ico"
ICON_FILE = _bundled_icon if _bundled_icon.is_file() else (ASSETS_DIR / "icon.ico")
ENV_FILE = CONFIG_DIR / ".env"
LAST_QUOTE_FILE = STATE_DIR / "last_quote.txt"

DEFAULT_AI_PROVIDER = "deepseek"
AI_PROVIDERS: dict[str, tuple[str, str, str]] = {
    "deepseek": ("DeepSeek", "https://api.deepseek.com/chat/completions", "deepseek-chat"),
    "openrouter": ("OpenRouter", "https://openrouter.ai/api/v1/chat/completions", "deepseek/deepseek-chat"),
    "groq": ("Groq", "https://api.groq.com/openai/v1/chat/completions", "llama-3.3-70b-versatile"),
}
AI_API_URL = AI_PROVIDERS[DEFAULT_AI_PROVIDER][1]
AI_MODEL = AI_PROVIDERS[DEFAULT_AI_PROVIDER][2]
API_TIMEOUT_SEC = 5.0
MAX_RESPONSE_BYTES = 5 * 1024 * 1024

_logger = logging.getLogger(__name__)

ERROR_ALREADY_EXISTS = 183
MUTEX_NAME = "Local\\FocusQuoteSingleInstanceMutex"
SETTINGS_MUTEX_NAME = "Local\\FocusQuoteSettingsSingleInstanceMutex"

EMERGENCY_QUOTES_BY_LANG: dict[str, list[str]] = {
    "kk": [
        "Жап. Істе. Кейін қарайсың.",
        "Қазір жасап жатырсың ба, әлде тұтынып отырсың ба?",
        "Арзан дофамин — қымбат өкініш.",
    ],
    "ru": [
        "Закрой. Сделай. Потом смотри.",
        "Ты сейчас создаёшь или потребляешь?",
        "Дешёвый дофамин = дорогое сожаление.",
    ],
    "en": [
        "Close the feed. Do the work. Watch later.",
        "Are you creating or just consuming right now?",
        "Cheap dopamine buys expensive regret.",
    ],
}
EMERGENCY_QUOTES = EMERGENCY_QUOTES_BY_LANG["ru"]

SYSTEM_PROMPTS: dict[str, str] = {
    "kk": (
        "Сен экранды қосқанда немесе құлпын ашқанда шығатын қалқымалы терезеге "
        "арналған қазақ тіліндегі бір қысқа фраза жазасың. "
        "Мақсат — бос уақыт жоғалтпай, ойды оқуға немесе жұмысқа бағыттау.\n"
        "Ережелер:\n"
        "- Тек 1 аяқталған сөйлем немесе 1–2 қысқа сөйлем жаз.\n"
        "- Адамды «қазір скролл жасап отырсың» деп кінәлама (ол экранды жаңа ғана ашты).\n"
        "- Ноутбук, компьютер, телефон, әлеуметтік желі және тәулік уақытын (таң/кеш) атама.\n"
        "- Жалпыға ортақ бейтарап түрде, табиғи қазақ тілінде жаз (калькасыз).\n"
        "- Бос мотивациялық клишелерді қолданба («өзіңе сен», «сенің қолыңнан келеді», "
        "«жетістік күтіп тұр», «арманыңа алғашқы қадам жаса»).\n"
        "- Тырнақшасыз, эмодзисіз, автор атынсыз, нөмірлеусіз және түсініктемесіз жаз."
    ),
    "ru": (
        "Ты пишешь одну короткую фразу на русском для всплывающего окна, "
        "которое появляется в момент включения или разблокировки экрана. "
        "Задача — включить голову на учёбу или работу, не тратя время впустую.\n"
        "Правила:\n"
        "- Выведи ровно 1 законченную фразу или 1–2 коротких предложения.\n"
        "- Не обвиняй человека в том, что он уже залипает или скроллит (он только открыл экран).\n"
        "- Не упоминай ноутбук, компьютер, телефон, соцсети и время суток (утро/вечер).\n"
        "- Пиши в нейтральном роде (подходит и парню, и девушке).\n"
        "- Запрещены инфоцыганские клише: «верь в себя», «ты сможешь», «успех ждёт», "
        "«твой фокус — твоя сила», «путь в тысячу ли», «сделай первый шаг к мечте».\n"
        "- Без кавычек вокруг ответа, без эмодзи, без имён авторов, без нумерации и пояснений."
    ),
    "en": (
        "You write one short line in English for a desktop popup shown right when "
        "the user logs in, unlocks, or wakes their screen. "
        "The goal is to snap into study or work without wasting time.\n"
        "Rules:\n"
        "- Output exactly 1 complete phrase or 1–2 short sentences.\n"
        "- Do not accuse the user of already scrolling (they just opened their screen).\n"
        "- Do not mention laptops, computers, phones, social media, or time of day (morning/evening).\n"
        "- Keep wording gender-neutral and natural.\n"
        "- Ban empty hustle clichés ('believe in yourself', 'you got this', 'success awaits', "
        "'a journey of a thousand miles', 'chase your dreams').\n"
        "- No wrapping quotes, no emojis, no author names, no numbering, and no explanations."
    ),
}
SYSTEM_PROMPT = SYSTEM_PROMPTS["ru"]

# Формат: (вес_вероятности, is_harsh, category, текст_промпта)
# Сумма весов = 100.
USER_PROMPT_VARIATIONS_BY_LANG: dict[str, list[tuple[int, bool, str, str]]] = {
    "kk": [
        (
            25,
            False,
            "question",
            "Істі бастамас бұрын бір нақты тапсырманы таңдауға көмектесетін қысқа, "
            "дәл сұрақ жаз (5–13 сөз). Сабырлы, іскерлік үнде.",
        ),
        (
            15,
            False,
            "mantra",
            "Жұмыс алдында ойды жинақтайтын өте қысқа, нақты нұсқау жаз (3–9 сөз). "
            "Артық пафоссыз және сусыз.",
        ),
        (
            20,
            False,
            "study",
            "Оқуға немесе есте сақтауға арналған бір нақты, пайдалы кеңес бер (10–20 сөз). "
            "Шынайы әдістерге сүйен: белсенді еске түсіру, өз сөзіңмен айтып беру, "
            "теориядан бұрын есеп шығару, қателерді талдау, тақырыптарды кезектестіру, өзін-өзі тексеру. "
            "«Үзіліс жаса», «су іш», «ұйқыңды қандыр» сияқты жаттанды кеңестер ЖАЗБА.",
        ),
        (
            20,
            False,
            "stoic",
            "Практикалық стоицизм рухындағы қысқа ой жаз (8–18 сөз): "
            "тек өз әрекетіңді бақылау, уақыттың өткіншілігі, қиындыққа сабырмен қарау "
            "немесе артық уайымнан бас тарту туралы. Заманауи табиғи тілмен, философтардың "
            "атын атамай жаз.",
        ),
        (
            20,
            True,
            "harsh",
            "Еріншектікті, сылтау іздеуді және созбалаңдықты тиятын өткір, тура, "
            "сөйлеу тіліндегі сергітетін сөз жаз (5–14 сөз). Жеке басты қорламай, "
            "қатаң айт. Үлгі үн: «Сылтауың ешкімге керек емес. Өзің үшін жаса.»",
        ),
    ],
    "ru": [
        (
            25,
            False,
            "question",
            "Напиши короткий точный вопрос (5–13 слов), который помогает сразу выбрать "
            "одну конкретную задачу перед стартом. Тон спокойный, деловой.",
        ),
        (
            15,
            False,
            "mantra",
            "Напиши очень короткую чёткую установку (3–9 слов) перед началом работы. "
            "Без воды и пафоса.",
        ),
        (
            20,
            False,
            "study",
            "Дай один небанальный, практический совет для учёбы или запоминания (10–20 слов). "
            "Опирайся на реальные техники: активное припоминание, пересказ своими словами, "
            "решение задачи до чтения теории, разбор ошибок, чередование тем, самотестирование. "
            "НЕ пиши банальности вроде «делай перерывы», «пей воду» или «высыпайся».",
        ),
        (
            20,
            False,
            "stoic",
            "Напиши короткую мысль в духе практического стоицизма (8–18 слов): "
            "про контроль только над своими действиями, быстротечность времени, "
            "спокойное отношение к трудности или отказ от лишней тревоги. "
            "Своими словами, современным языком, без архаизмов, без имён философов "
            "и без заезженной фразы «препятствие — это путь».",
        ),
        (
            20,
            True,
            "harsh",
            "Напиши жёсткий, резкий, разговорный пинок (5–14 слов), чтобы отбить желание "
            "лениться, ныть и придумывать отмазки. Допустимы грубоватые слова вроде "
            "«фигня», «плевать», «тупить», «хватит мяться», «чёрт», но без оскорблений "
            "личности. Пример тона: «Всем плевать на твои отмазки. Делай ради себя.»",
        ),
    ],
    "en": [
        (
            25,
            False,
            "question",
            "Write a short, sharp question (5–13 words) that helps pick one concrete task "
            "right before starting. Calm, matter-of-fact tone.",
        ),
        (
            15,
            False,
            "mantra",
            "Write a crisp, punchy starting directive (3–9 words) before work begins. "
            "No fluff or melodrama.",
        ),
        (
            20,
            False,
            "study",
            "Give one non-obvious, practical tip for studying or retention (10–20 words). "
            "Base it on real techniques: active recall, Feynman-style self-explanation, "
            "solving a problem before reading theory, error analysis, interleaving, self-testing. "
            "Do NOT write clichés like 'take breaks', 'drink water', or 'get enough sleep'.",
        ),
        (
            20,
            False,
            "stoic",
            "Write a brief thought in the spirit of practical stoicism (8–18 words): "
            "controlling only your own actions, the swift passing of time, calm acceptance "
            "of difficulty, or dropping needless anxiety. Modern plain English, no archaisms, "
            "no philosopher names, and not 'the obstacle is the way'.",
        ),
        (
            20,
            True,
            "harsh",
            "Write a blunt, gritty, conversational wake-up call (5–14 words) to shut down "
            "laziness and excuses. Direct punchy language is fine, without personal insults. "
            "Tone example: 'Nobody cares about your excuses. Do it for yourself.'",
        ),
    ],
}
USER_PROMPT_VARIATIONS = [(w, p) for w, _, _, p in USER_PROMPT_VARIATIONS_BY_LANG["ru"]]

_ANTI_REPEAT_PREFIX: dict[str, str] = {
    "kk": "Мына соңғы фразалардың мағынасы мен сөз тіркестерін қайталама:",
    "ru": "Не повторяй смысл и формулировки этих недавних фраз:",
    "en": "Do not repeat the meaning or phrasing of these recent lines:",
}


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


def format_short_date(iso_date: str | None) -> str:
    """Convert YYYY-MM-DD to DD.MM for compact display in the popup subtitle."""
    raw = str(iso_date or "").strip()
    if not raw:
        return ""
    match = re.match(r"^(\d{4})-(\d{2})-(\d{2})", raw)
    if match:
        return f"{match.group(3)}.{match.group(2)}"
    return raw[:10]


def pick_user_prompt_with_category(
    recent_quotes: list[str] | None = None,
    lang: str = DEFAULT_LANGUAGE,
    allow_harsh: bool = True,
) -> tuple[str, str]:
    """Pick a weighted (category, prompt) tuple for the given language."""
    code = normalize_language(lang)
    items = USER_PROMPT_VARIATIONS_BY_LANG.get(code, USER_PROMPT_VARIATIONS_BY_LANG[DEFAULT_LANGUAGE])
    if not allow_harsh:
        filtered = [item for item in items if not item[1]]
        if filtered:
            items = filtered

    weights = [w for w, _, _, _ in items]
    categories_and_prompts = [(cat, p) for _, _, cat, p in items]
    category, prompt = random.choices(categories_and_prompts, weights=weights, k=1)[0]

    if recent_quotes:
        tail = "\n".join(f"- {q}" for q in recent_quotes[-8:])
        prefix = _ANTI_REPEAT_PREFIX.get(code, _ANTI_REPEAT_PREFIX[DEFAULT_LANGUAGE])
        prompt += f"\n{prefix}\n{tail}"

    return category, prompt


def pick_user_prompt(
    recent_quotes: list[str] | None = None,
    lang: str = DEFAULT_LANGUAGE,
    allow_harsh: bool = True,
) -> str:
    """Pick a weighted user prompt for the given language, optionally excluding harsh prompts."""
    _, prompt = pick_user_prompt_with_category(
        recent_quotes=recent_quotes,
        lang=lang,
        allow_harsh=allow_harsh,
    )
    return prompt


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


def clean_ai_quote(raw_text: str) -> str | None:
    """Normalize and validate an AI-generated quote."""
    text = text_utils.clean_quote_text(raw_text)
    if not text or len(text) > text_utils.MAX_CHARS:
        return None
    return text


def validate_https_url(url: str) -> str | None:
    """Return stripped URL only when it is a valid https:// URL with a non-empty host."""
    if not isinstance(url, str):
        return None
    cleaned = url.strip()
    if not cleaned or any(ch.isspace() or ord(ch) < 32 for ch in cleaned):
        return None
    try:
        parsed = urllib.parse.urlsplit(cleaned)
    except ValueError:
        return None
    if parsed.scheme.lower() != "https" or not parsed.netloc:
        return None
    return cleaned


def _post_json(
    url: str,
    headers: dict[str, str],
    payload: dict[str, object],
    timeout: float = API_TIMEOUT_SEC,
) -> object:
    """Send a UTF-8 JSON POST request via urllib and decode the bounded JSON response."""
    validated_url = validate_https_url(url)
    if validated_url is None:
        raise ValueError("Only https:// URLs are allowed")
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(validated_url, data=body, method="POST", headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read(MAX_RESPONSE_BYTES + 1)
        if len(raw) > MAX_RESPONSE_BYTES:
            raise ValueError(f"HTTP response exceeded {MAX_RESPONSE_BYTES} bytes limit")
        return json.loads(raw.decode("utf-8"))


def _request_ai_quote(
    api_key: str,
    lang: str = DEFAULT_LANGUAGE,
    allow_harsh: bool = True,
    provider: str = DEFAULT_AI_PROVIDER,
    proxy_url: str = "",
    recent_quotes: list[str] | None = None,
) -> tuple[str, str] | None:
    """Fetch a single live quote + category from the configured AI API or proxy."""
    clean_key = (api_key or "").strip()
    clean_proxy = (proxy_url or "").strip()
    if not clean_key and not clean_proxy:
        return None
    if clean_key and not clean_key.isascii():
        return None

    validated_proxy = ""
    if clean_proxy:
        checked_proxy = validate_https_url(clean_proxy)
        if checked_proxy is None:
            _logger.warning("Ignoring non-HTTPS or malformed AI_PROXY_URL: %r", clean_proxy)
            return None
        validated_proxy = checked_proxy

    code = normalize_language(lang)
    provider_code = normalize_provider(provider)
    _, default_url, model_name = AI_PROVIDERS[provider_code]
    target_url = validated_proxy or default_url

    system_prompt = SYSTEM_PROMPTS.get(code, SYSTEM_PROMPTS[DEFAULT_LANGUAGE])
    category, user_prompt = pick_user_prompt_with_category(
        recent_quotes=recent_quotes,
        lang=code,
        allow_harsh=allow_harsh,
    )

    headers: dict[str, str] = {
        "Content-Type": "application/json",
        "User-Agent": "FocusQuote-Client/1.0",
    }
    if clean_key:
        headers["Authorization"] = f"Bearer {clean_key}"

    payload = {
        "model": model_name,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "temperature": 1.1,
        "max_tokens": 120,
    }

    try:
        data = _post_json(target_url, headers=headers, payload=payload, timeout=API_TIMEOUT_SEC)
        content = data["choices"][0]["message"]["content"]
        if not isinstance(content, str):
            return None
        cleaned = clean_ai_quote(content)
        if not cleaned or not text_utils.validate_quote(cleaned, code):
            return None
        return cleaned, category
    except (urllib.error.URLError, TimeoutError, KeyError, IndexError, TypeError, ValueError):
        return None


def fetch_ai_quote(
    api_key: str,
    lang: str = DEFAULT_LANGUAGE,
    allow_harsh: bool = True,
    provider: str = DEFAULT_AI_PROVIDER,
    proxy_url: str = "",
    recent_quotes: list[str] | None = None,
) -> str | None:
    """Fetch a single quote from the AI API with a 5.0s timeout."""
    result = _request_ai_quote(
        api_key=api_key,
        lang=lang,
        allow_harsh=allow_harsh,
        provider=provider,
        proxy_url=proxy_url,
        recent_quotes=recent_quotes,
    )
    return result[0] if result is not None else None


def _extract_quote_text(item: object) -> str:
    if isinstance(item, dict):
        return str(item.get("text") or "").strip()
    return str(item).strip()


def load_local_quotes(lang: str = DEFAULT_LANGUAGE) -> list[str]:
    """Load local fallback quotes from quotes.json for the requested language."""
    code = normalize_language(lang)
    try:
        raw = json.loads(QUOTES_FILE.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            selected = raw.get(code)
            if not isinstance(selected, list) or not selected:
                selected = raw.get(DEFAULT_LANGUAGE)
            if isinstance(selected, list):
                quotes = [_extract_quote_text(item) for item in selected]
                quotes = [q for q in quotes if q]
                if quotes:
                    return quotes
        elif isinstance(raw, list):
            quotes = [_extract_quote_text(item) for item in raw]
            quotes = [q for q in quotes if q]
            if quotes:
                return quotes
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        pass
    return list(EMERGENCY_QUOTES_BY_LANG.get(code, EMERGENCY_QUOTES))


def get_offline_quote(lang: str = DEFAULT_LANGUAGE) -> str:
    """Pick a random local quote without repeating the previous one."""
    quotes = load_local_quotes(lang)
    last_idx: int | None = None

    try:
        raw_idx = LAST_QUOTE_FILE.read_text(encoding="utf-8").strip()
        if raw_idx:
            parsed = int(raw_idx)
            if 0 <= parsed < len(quotes):
                last_idx = parsed
    except (OSError, ValueError):
        last_idx = None

    candidates = [idx for idx in range(len(quotes)) if idx != last_idx]
    chosen_idx = random.choice(candidates) if candidates else 0

    try:
        LAST_QUOTE_FILE.write_text(str(chosen_idx), encoding="utf-8")
    except OSError:
        pass

    return quotes[chosen_idx]


def get_quote(
    api_key: str,
    use_offline: bool = False,
    wake_delay: float = 0.0,
    lang: str = DEFAULT_LANGUAGE,
    allow_harsh: bool = True,
    provider: str = DEFAULT_AI_PROVIDER,
    proxy_url: str = "",
) -> tuple[str, bool]:
    """Return (quote_text, is_ai), falling back to local quotes on any failure."""
    code = normalize_language(lang)
    if not use_offline and (api_key or proxy_url):
        if wake_delay > 0:
            time.sleep(wake_delay)
        ai_quote = fetch_ai_quote(
            api_key,
            lang=code,
            allow_harsh=allow_harsh,
            provider=provider,
            proxy_url=proxy_url,
        )
        if ai_quote:
            return ai_quote, True
    return get_offline_quote(lang=code), False


def build_gear_icon(color: str = "#FAFAFA", size: int = 36) -> QIcon:
    """Render a crisp monochrome gear icon to avoid Windows color emoji fallback."""
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    cx = size / 2.0
    cy = size / 2.0
    ring_r = size * 0.25
    tooth_len = size * 0.11

    pen = QPen(QColor(color), max(2.2, size * 0.085), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawEllipse(QRectF(cx - ring_r, cy - ring_r, ring_r * 2, ring_r * 2))

    for i in range(8):
        angle = math.radians(i * 45.0)
        x1 = cx + math.cos(angle) * (ring_r + size * 0.03)
        y1 = cy + math.sin(angle) * (ring_r + size * 0.03)
        x2 = cx + math.cos(angle) * (ring_r + tooth_len)
        y2 = cy + math.sin(angle) * (ring_r + tooth_len)
        painter.drawLine(QPoint(round(x1), round(y1)), QPoint(round(x2), round(y2)))

    painter.end()
    return QIcon(pixmap)


def load_rounded_sticker(max_width: int = 424, max_height: int = 120, radius: int = 10) -> QPixmap | None:
    """Load optional assets/sticker.png or sticker.jpg with rounded corners."""
    search_dirs = [ASSETS_DIR]
    if RESOURCE_ASSETS_DIR != ASSETS_DIR:
        search_dirs.append(RESOURCE_ASSETS_DIR)

    for directory in search_dirs:
        for filename in ("sticker.png", "sticker.jpg"):
            path = directory / filename
            if not path.is_file():
                continue
            pixmap = QPixmap(str(path))
            if pixmap.isNull():
                continue

            scaled = pixmap.scaled(
                max_width,
                max_height,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            rounded = QPixmap(scaled.size())
            rounded.fill(Qt.GlobalColor.transparent)

            painter = QPainter(rounded)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            clip_path = QPainterPath()
            clip_path.addRoundedRect(0.0, 0.0, float(scaled.width()), float(scaled.height()), float(radius), float(radius))
            painter.setClipPath(clip_path)
            painter.drawPixmap(0, 0, scaled)
            painter.end()
            return rounded
    return None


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


class QuoteWorker(QThread):
    """Background worker for live AI quote generation with SQLite fallback."""

    quote_ready = pyqtSignal(str, bool)
    quote_details_ready = pyqtSignal(str, str, str)

    def __init__(
        self,
        api_key: str,
        use_offline: bool,
        lang: str = DEFAULT_LANGUAGE,
        allow_harsh: bool = True,
        provider: str = DEFAULT_AI_PROVIDER,
        proxy_url: str = "",
        db_path: Path | None = None,
        quotes_file: Path | None = None,
        ai_mode: bool = True,
    ) -> None:
        super().__init__()
        self._api_key = api_key
        self._use_offline = use_offline
        self._lang = normalize_language(lang)
        self._allow_harsh = allow_harsh
        self._provider = normalize_provider(provider)
        self._proxy_url = proxy_url
        self._db_path = Path(db_path) if db_path is not None else DB_FILE
        self._quotes_file = Path(quotes_file) if quotes_file is not None else QUOTES_FILE
        self._ai_mode = ai_mode

    def run(self) -> None:
        store = QuoteStore(self._db_path, self._quotes_file)
        store.import_builtin_quotes()
        recent_quotes = store.get_recent_quotes(self._lang, limit=8)

        if not self._use_offline and (self._api_key or self._proxy_url):
            live_result = _request_ai_quote(
                api_key=self._api_key,
                lang=self._lang,
                allow_harsh=self._allow_harsh,
                provider=self._provider,
                proxy_url=self._proxy_url,
                recent_quotes=recent_quotes,
            )
            if live_result is not None:
                text, category = live_result
                store.add_live_ai_quote(self._lang, text, category=category, mark_seen=True)
                self.quote_ready.emit(text, True)
                self.quote_details_ready.emit(text, "live_ai", "")
                return

        record = store.next_quote(
            self._lang,
            ai_mode=(self._ai_mode and not self._use_offline),
            allow_harsh=self._allow_harsh,
        )
        if record is not None:
            stats = store.get_stats(self._lang, allow_harsh=self._allow_harsh)
            remote_updated = str(stats.get("remote_updated_at") or "")
            is_ai = record.source in ("shared_ai", "live_ai")
            self.quote_ready.emit(record.text, is_ai)
            self.quote_details_ready.emit(record.text, record.source, remote_updated)
            return

        fallback = get_offline_quote(self._lang)
        self.quote_ready.emit(fallback, False)
        self.quote_details_ready.emit(fallback, "builtin", "")


class FocusQuoteWindow(QWidget):
    """Frameless dark-minimalist popup card centered on the active monitor."""

    SHADOW_MARGIN = 28
    CARD_WIDTH = 480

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
        ai_provider: str = DEFAULT_AI_PROVIDER,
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
        self._ai_provider = normalize_provider(ai_provider)
        self._proxy_url = proxy_url
        self._ai_mode = ai_mode
        self._store = store
        self._remote_updated_at = remote_updated_at
        self._opening_settings = False
        self._force_close = False
        self._can_close = self._cooldown_sec <= 0.0
        self._drag_offset: QPoint | None = None
        self._worker: QuoteWorker | None = None
        self._sync_worker: SyncWorker | None = None
        self._cooldown_start = time.monotonic()
        self._fade_in_anim: QPropertyAnimation | None = None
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
        self.card.setStyleSheet(
            "#card {"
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
        header_widget = QWidget(self.card)
        header_layout = QHBoxLayout(header_widget)
        header_layout.setContentsMargins(28, 18, 28, 18)
        header_layout.setSpacing(8)

        self.status_dot = QFrame(header_widget)
        self.status_dot.setFixedSize(8, 8)
        header_layout.addWidget(self.status_dot, 0, Qt.AlignmentFlag.AlignVCenter)

        self.status_label = QLabel(header_widget)
        self.status_label.setStyleSheet(
            "font-family: 'Segoe UI';"
            "font-size: 12px;"
            "font-weight: 600;"
            "letter-spacing: 1.2px;"
            "color: #A1A1AA;"
            "background: transparent;"
            "border: none;"
        )
        header_layout.addWidget(self.status_label, 0, Qt.AlignmentFlag.AlignVCenter)
        header_layout.addStretch(1)

        self.time_label = QLabel(header_widget)
        self.time_label.setStyleSheet(
            "font-family: 'Segoe UI';"
            "font-size: 14px;"
            "font-weight: 400;"
            "color: #71717A;"
            "background: transparent;"
            "border: none;"
        )
        header_layout.addWidget(self.time_label, 0, Qt.AlignmentFlag.AlignVCenter)
        card_layout.addWidget(header_widget)

        # 2. Divider
        divider = QFrame(self.card)
        divider.setFixedHeight(1)
        divider.setStyleSheet("background-color: #27272A; border: none;")
        card_layout.addWidget(divider)

        # 3. Main Body
        body_widget = QWidget(self.card)
        body_layout = QVBoxLayout(body_widget)
        body_layout.setContentsMargins(28, 28, 28, 24)
        body_layout.setSpacing(0)

        sticker_pixmap = load_rounded_sticker()
        self.sticker_label = QLabel(body_widget)
        self.sticker_label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.sticker_label.setStyleSheet("background: transparent; border: none;")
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
        self.quote_label.setStyleSheet(
            "font-family: 'Segoe UI';"
            "font-size: 26px;"
            "font-weight: 700;"
            "color: #FAFAFA;"
            "background: transparent;"
            "border: none;"
        )
        body_layout.addWidget(self.quote_label)
        body_layout.addSpacing(10)

        self.source_label = QLabel(body_widget)
        self.source_label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.source_label.setStyleSheet(
            "font-family: 'Segoe UI';"
            "font-size: 13px;"
            "font-weight: 400;"
            "color: #71717A;"
            "background: transparent;"
            "border: none;"
        )
        body_layout.addWidget(self.source_label)
        body_layout.addSpacing(24)

        # 4. Bottom Button Bar
        buttons_layout = QHBoxLayout()
        buttons_layout.setContentsMargins(0, 0, 0, 0)
        buttons_layout.setSpacing(8)

        icon_btn_style = (
            "QPushButton {"
            "  background-color: transparent;"
            "  border: 1px solid #2E2E32;"
            "  border-radius: 10px;"
            "  color: #FAFAFA;"
            "  font-family: 'Segoe UI';"
            "  font-size: 18px;"
            "}"
            "QPushButton:hover {"
            "  background-color: #27272A;"
            "}"
            "QPushButton:pressed {"
            "  background-color: #3F3F46;"
            "}"
            "QPushButton:disabled {"
            "  color: #52525B;"
            "  border-color: #27272A;"
            "}"
        )

        self.refresh_btn = QPushButton("↻", body_widget)
        self.refresh_btn.setFixedSize(44, 44)
        self.refresh_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.refresh_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.refresh_btn.setToolTip(tr(self._lang, "refresh_tooltip"))
        self.refresh_btn.setStyleSheet(icon_btn_style)
        self.refresh_btn.clicked.connect(self._on_refresh_clicked)
        buttons_layout.addWidget(self.refresh_btn, 0, Qt.AlignmentFlag.AlignVCenter)

        self.settings_btn = QPushButton(body_widget)
        self.settings_btn.setFixedSize(44, 44)
        self.settings_btn.setIcon(build_gear_icon("#FAFAFA"))
        self.settings_btn.setIconSize(QSize(18, 18))
        self.settings_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.settings_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.settings_btn.setToolTip(tr(self._lang, "settings_tooltip"))
        self.settings_btn.setStyleSheet(icon_btn_style)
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
        self.cooldown_row.setStyleSheet("background: transparent; border: none;")
        cooldown_outer = QHBoxLayout(self.cooldown_row)
        cooldown_outer.setContentsMargins(0, 16, 0, 0)
        cooldown_outer.setSpacing(8)
        cooldown_outer.addStretch(1)

        self.progress_bar = QProgressBar(self.cooldown_row)
        self.progress_bar.setTextVisible(False)
        self.progress_bar.setRange(0, 1000)
        self.progress_bar.setValue(0)
        self.progress_bar.setFixedSize(130, 4)
        self.progress_bar.setStyleSheet(
            "QProgressBar {"
            "  background-color: #27272A;"
            "  border: none;"
            "  border-radius: 2px;"
            "}"
            "QProgressBar::chunk {"
            "  background-color: #FAFAFA;"
            "  border-radius: 2px;"
            "}"
        )
        cooldown_outer.addWidget(self.progress_bar, 0, Qt.AlignmentFlag.AlignVCenter)

        self.cooldown_label = QLabel(self.cooldown_row)
        self.cooldown_label.setMinimumWidth(36)
        self.cooldown_label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.cooldown_label.setStyleSheet(
            "font-family: 'Segoe UI';"
            "font-size: 11px;"
            "color: #71717A;"
            "background: transparent;"
            "border: none;"
        )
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
            self.action_btn.setStyleSheet(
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
        else:
            self.action_btn.setEnabled(False)
            self.action_btn.setCursor(Qt.CursorShape.ArrowCursor)
            self.action_btn.setStyleSheet(
                "QPushButton {"
                "  background-color: #3F3F46;"
                "  color: #A1A1AA;"
                "  border: none;"
                "  border-radius: 22px;"
                "  padding: 0 24px;"
                "  font-family: 'Segoe UI';"
                "  font-size: 14px;"
                "  font-weight: 700;"
                "}"
            )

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
        self.progress_bar.setStyleSheet(
            "QProgressBar {"
            f"  background-color: rgba(39, 39, 42, {a});"
            "  border: none;"
            "  border-radius: 2px;"
            "}"
            "QProgressBar::chunk {"
            f"  background-color: rgba(250, 250, 250, {a});"
            "  border-radius: 2px;"
            "}"
        )
        self.cooldown_label.setStyleSheet(
            "font-family: 'Segoe UI';"
            "font-size: 11px;"
            f"color: rgba(113, 113, 122, {a});"
            "background: transparent;"
            "border: none;"
        )

    def _format_source_label(self, source: str, remote_updated_at: str = "") -> str:
        if source == "shared_ai":
            short_date = format_short_date(remote_updated_at or self._remote_updated_at)
            if short_date:
                return tr(self._lang, "source_ai_cached", date=short_date)
            return tr(self._lang, "source_ai_shared")
        if source == "live_ai":
            provider_name = get_provider_display_name(self._ai_provider)
            return tr(self._lang, "source_ai_provider", provider=provider_name)
        return tr(self._lang, "source_offline")

    def _apply_quote(self, quote_text: str, source: str, remote_updated_at: str = "") -> None:
        is_ai = source in ("shared_ai", "live_ai")
        dot_color = "#22C55E" if is_ai else "#F59E0B"
        status_text = tr(self._lang, "status_ai") if is_ai else tr(self._lang, "status_offline")
        source_text = self._format_source_label(source, remote_updated_at)

        self.status_dot.setStyleSheet(
            f"background-color: {dot_color}; border-radius: 4px; border: none;"
        )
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
            quotes_file=self._store.quotes_file or QUOTES_FILE,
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
        self._worker = QuoteWorker(
            self._api_key,
            self._use_offline,
            lang=self._lang,
            allow_harsh=self._allow_harsh,
            provider=self._ai_provider,
            proxy_url=self._proxy_url,
            db_path=self._store.db_path if self._store is not None else DB_FILE,
            quotes_file=(self._store.quotes_file if self._store is not None else QUOTES_FILE) or QUOTES_FILE,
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

        from settings_window import SettingsWindow

        settings_win = SettingsWindow()
        app = QApplication.instance()
        if app is not None:
            app._focusquote_settings_window = settings_win  # type: ignore[attr-defined]
        self._force_close = True
        self._opening_settings = True
        settings_win.show_with_fade()
        self.close()

    def center_on_active_monitor(self) -> None:
        """Adjust window size to content and center on the monitor under the cursor."""
        self.adjustSize()
        screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        if screen is None:
            return
        geometry = screen.availableGeometry()
        x = geometry.x() + (geometry.width() - self.width()) // 2
        y = geometry.y() + (geometry.height() - self.height()) // 2
        self.move(x, y)

    def show_with_fade(self) -> None:
        """Display the window with a smooth ~200ms fade-in animation."""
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

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._drag_offset is not None and (event.buttons() & Qt.MouseButton.LeftButton):
            self.move(event.globalPosition().toPoint() - self._drag_offset)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_offset = None
            event.accept()
            return
        super().mouseReleaseEvent(event)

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
    load_dotenv(ENV_FILE, override=False)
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
        if ICON_FILE.is_file():
            app.setWindowIcon(QIcon(str(ICON_FILE)))

        if args.settings:
            from settings_window import SettingsWindow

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

        store = QuoteStore(DB_FILE, QUOTES_FILE)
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
