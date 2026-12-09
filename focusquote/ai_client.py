"""Live LLM client, prompt variations, local quote fallback, and QuoteWorker."""

from __future__ import annotations

import json
import logging
import random
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from PyQt6.QtCore import QThread, pyqtSignal

import text_utils
from focusquote import paths
from i18n import DEFAULT_LANGUAGE, normalize_language
from quote_store import QuoteStore

API_TIMEOUT_SEC = 5.0
MAX_RESPONSE_BYTES = 5 * 1024 * 1024

_logger = logging.getLogger(__name__)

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
    provider: str = paths.DEFAULT_AI_PROVIDER,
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
    provider_code = paths.normalize_provider(provider)
    _, default_url, model_name = paths.AI_PROVIDERS[provider_code]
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
    provider: str = paths.DEFAULT_AI_PROVIDER,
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
        raw = json.loads(paths.QUOTES_FILE.read_text(encoding="utf-8"))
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
        raw_idx = paths.LAST_QUOTE_FILE.read_text(encoding="utf-8").strip()
        if raw_idx:
            parsed = int(raw_idx)
            if 0 <= parsed < len(quotes):
                last_idx = parsed
    except (OSError, ValueError):
        last_idx = None

    candidates = [idx for idx in range(len(quotes)) if idx != last_idx]
    chosen_idx = random.choice(candidates) if candidates else 0

    try:
        paths.LAST_QUOTE_FILE.write_text(str(chosen_idx), encoding="utf-8")
    except OSError:
        pass

    return quotes[chosen_idx]


def get_quote(
    api_key: str,
    use_offline: bool = False,
    wake_delay: float = 0.0,
    lang: str = DEFAULT_LANGUAGE,
    allow_harsh: bool = True,
    provider: str = paths.DEFAULT_AI_PROVIDER,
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
        provider: str = paths.DEFAULT_AI_PROVIDER,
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
        self._provider = paths.normalize_provider(provider)
        self._proxy_url = proxy_url
        self._db_path = Path(db_path) if db_path is not None else paths.DB_FILE
        self._quotes_file = Path(quotes_file) if quotes_file is not None else paths.QUOTES_FILE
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
