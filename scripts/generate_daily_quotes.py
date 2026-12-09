"""Daily AI quote generator for FocusQuote's shared GitHub Pages library.

Runs in GitHub Actions (or locally) using DEEPSEEK_API_KEY and appends new,
validated, deduplicated quotes to docs/ai_quotes_db.json without overwriting
previously accumulated entries.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import random
import sys
import tempfile
import urllib.error
import urllib.request
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import text_utils  # noqa: E402

DEEPSEEK_API_URL = "https://api.deepseek.com/chat/completions"
DEEPSEEK_MODEL = "deepseek-chat"
DEFAULT_OUTPUT_FILE = ROOT_DIR / "docs" / "ai_quotes_db.json"
LEGACY_DAILY_FILE = ROOT_DIR / "docs" / "daily_quotes.json"
BUILTIN_QUOTES_FILE = ROOT_DIR / "quotes.json"

LANGUAGES: tuple[str, ...] = ("kk", "ru", "en")
MIN_NEW_QUOTES_PER_LANG = 5
MAX_QUOTES_PER_LANG = 1000
MAX_EXISTING_EXAMPLES = 40
REQUEST_TIMEOUT_SEC = 60

# Category quotas summing to 1.0 (25%, 15%, 20%, 20%, 20%)
CATEGORY_RATIOS: tuple[tuple[str, float], ...] = (
    ("question", 0.25),
    ("mantra", 0.15),
    ("study", 0.20),
    ("stoic", 0.20),
    ("harsh", 0.20),
)


def compute_category_counts(total: int) -> dict[str, int]:
    """Split total count across the 5 categories according to target quotas."""
    total = max(1, int(total))
    raw = [(cat, total * ratio) for cat, ratio in CATEGORY_RATIOS]
    counts = {cat: int(val) for cat, val in raw}
    remainder = total - sum(counts.values())
    by_fraction = sorted(raw, key=lambda item: item[1] - int(item[1]), reverse=True)
    for cat, _ in by_fraction[:remainder]:
        counts[cat] += 1
    return counts


def load_builtin_norms(quotes_file: Path = BUILTIN_QUOTES_FILE) -> dict[str, list[str]]:
    """Load normalized built-in quotes from quotes.json to prevent duplicates."""
    norms: dict[str, list[str]] = {lang: [] for lang in LANGUAGES}
    if not quotes_file.is_file():
        return norms
    try:
        raw = json.loads(quotes_file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return norms

    if not isinstance(raw, dict):
        return norms

    for lang in LANGUAGES:
        items = raw.get(lang, [])
        if not isinstance(items, list):
            continue
        for item in items:
            raw_text = item.get("text", "") if isinstance(item, dict) else str(item)
            norm = text_utils.normalize_text(raw_text)
            if norm:
                norms[lang].append(norm)
    return norms


def _sanitize_entry(raw_item: object, lang: str, fallback_date: str) -> dict[str, str] | None:
    if isinstance(raw_item, dict):
        raw_text = str(raw_item.get("text") or "")
        cat = str(raw_item.get("category") or "general").strip().lower()
        added_at = str(raw_item.get("added_at") or fallback_date).strip() or fallback_date
    elif isinstance(raw_item, str):
        raw_text = raw_item
        cat = "general"
        added_at = fallback_date
    else:
        return None

    cleaned = text_utils.clean_quote_text(raw_text)
    if not text_utils.validate_quote(cleaned, lang):
        return None
    if cat not in text_utils.VALID_CATEGORIES:
        cat = "general"
    return {
        "id": text_utils.make_quote_id(lang, cleaned),
        "text": cleaned,
        "category": cat,
        "added_at": added_at,
    }


def load_existing_db(
    db_path: Path,
    legacy_path: Path = LEGACY_DAILY_FILE,
    today: str | None = None,
) -> dict[str, list[dict[str, str]]]:
    """Load existing quotes from ai_quotes_db.json and migrate legacy daily_quotes.json if present."""
    today_str = today or dt.date.today().isoformat()
    buckets: dict[str, list[dict[str, str]]] = {lang: [] for lang in LANGUAGES}
    seen_ids: dict[str, set[str]] = {lang: set() for lang in LANGUAGES}
    seen_norms: dict[str, set[str]] = {lang: set() for lang in LANGUAGES}

    for source_path in (db_path, legacy_path):
        if not source_path.is_file():
            continue
        try:
            payload = json.loads(source_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue

        quotes_block = payload.get("quotes") if isinstance(payload, dict) else None
        if not isinstance(quotes_block, dict):
            quotes_block = payload if isinstance(payload, dict) else {}

        for lang in LANGUAGES:
            items = quotes_block.get(lang, [])
            if not isinstance(items, list):
                continue
            for item in items:
                entry = _sanitize_entry(item, lang, today_str)
                if entry is None:
                    continue
                norm = text_utils.normalize_text(entry["text"])
                if entry["id"] in seen_ids[lang] or norm in seen_norms[lang]:
                    continue
                seen_ids[lang].add(entry["id"])
                seen_norms[lang].add(norm)
                buckets[lang].append(entry)

    return buckets


def _pick_existing_sample(existing_texts: list[str], limit: int = MAX_EXISTING_EXAMPLES) -> list[str]:
    if len(existing_texts) <= limit:
        return list(existing_texts)
    recent_count = limit // 2
    recent = existing_texts[-recent_count:]
    earlier_pool = existing_texts[:-recent_count]
    random_pick = random.sample(earlier_pool, k=min(limit - len(recent), len(earlier_pool)))
    return random_pick + recent


def build_prompts(lang: str, count: int, existing_texts: list[str]) -> tuple[str, str]:
    """Build system and user prompts for a single language batch."""
    counts = compute_category_counts(count)
    avoid_lines = _pick_existing_sample(existing_texts)
    avoid_block = "\n".join(f"- {t}" for t in avoid_lines) if avoid_lines else "(none)"

    if lang == "kk":
        system_prompt = (
            "Сен экранды жаңа ғана қосқан немесе құлпын ашқан адамға арналған қысқа "
            "фокус-фразалар базасын толықтыратын авторсың. "
            "Жауапты ТЕК JSON форматында қайтар: "
            '{"quotes": [{"category": "question|mantra|study|stoic|harsh", "text": "..."}]}.'
        )
        user_prompt = (
            f"Қазақ тілінде дәл {count} жаңа, қайталанбайтын фраза жаса.\n"
            f"Санаттар бойынша саны:\n"
            f"- question: {counts['question']} дана (5–13 сөз) — жұмыс алдында бір нақты тапсырманы таңдататын сабырлы, іскерлік сұрақ.\n"
            f"- mantra: {counts['mantra']} дана (3–9 сөз) — іс бастар алдындағы өте қысқа, су мен пафоссыз нұсқау.\n"
            f"- study: {counts['study']} дана (10–20 сөз) — оқу мен есте сақтауға арналған нақты, тапқыр әдіс "
            "(белсенді еске түсіру, өз сөзіңмен түсіндіру, теориядан бұрын есеп шығару, қате талдау, тақырып алмастыру, өзін-өзі тексеру). "
            "«Су іш», «үзіліс жаса», «ұйқыңды қандыр» деген жаттанды сөздер БОЛМАСЫН.\n"
            f"- stoic: {counts['stoic']} дана (8–18 сөз) — заманауи практикалық стоицизм "
            "(тек өз әрекетіңді бақылау, уақыттың құны, қиындыққа сабырмен қарау, артық уайымды доғару). "
            "Философ аттарын атама, ескірген сөздерсіз жаз.\n"
            f"- harsh: {counts['harsh']} дана (5–14 сөз) — жалқаулық пен сылтауға қарсы өткір, тура, сөйлеу тіліндегі сергітетін сөз. "
            "Боқтық сөзсіз және жеке басты қорлаусыз.\n\n"
            "ҚАТАҢ ЕРЕЖЕЛЕР:\n"
            "- Адам экранды жаңа ғана ашты: «қазір скролл жасап отырсың» деп кінәлама.\n"
            "- Құрылғыларды (ноутбук, компьютер, телефон), әлеуметтік желілерді (TikTok, Instagram, YouTube, Reels, Shorts) "
            "және тәулік уақытын (таң, кеш) АТАМА.\n"
            "- Табиғи заманауи қазақ тілінде «сен» түрінде жаз, ә, і, ң, ғ, ү, ұ, қ, ө, һ әріптерін дұрыс қолдан, орыс сөздері мен калькасыз.\n"
            "- «Өзіңе сен», «сенің қолыңнан келеді», «жетістік күтіп тұр» сияқты клишелер ТЫЙЫМ.\n"
            "- Әр фраза: 2–22 сөз (<= 180 таңба), 1–2 қысқа сөйлем, тырнақшасыз, эмодзисіз, нөмірлеусіз, автор атынсыз.\n\n"
            f"Мына бар фразалардың мағынасы мен құрылымын ҚАЙТАЛАМА:\n{avoid_block}"
        )
    elif lang == "ru":
        system_prompt = (
            "Ты генерируешь свежие короткие фразы на русском языке для всплывающего окна FocusQuote, "
            "которое появляется в момент включения или разблокировки экрана. "
            "Верни ответ СТРОГО в JSON: "
            '{"quotes": [{"category": "question|mantra|study|stoic|harsh", "text": "..."}]}.'
        )
        user_prompt = (
            f"Сгенерируй ровно {count} новых уникальных фраз на русском языке.\n"
            f"Квоты категорий:\n"
            f"- question: {counts['question']} шт. (5–13 слов) — короткий точный вопрос для выбора одной конкретной задачи перед стартом. Спокойный, деловой тон.\n"
            f"- mantra: {counts['mantra']} шт. (3–9 слов) — очень короткая чёткая установка перед началом работы. Без воды и пафоса.\n"
            f"- study: {counts['study']} шт. (10–20 слов) — небанальный практический совет для учёбы/памяти: "
            "активное припоминание, пересказ своими словами, решение задачи до чтения теории, разбор ошибок, чередование тем, самотестирование. "
            "БЕЗ банальностей вроде «пей воду», «делай перерывы», «высыпайся».\n"
            f"- stoic: {counts['stoic']} шт. (8–18 слов) — короткая мысль в духе практического стоицизма: "
            "контроль только над своими действиями, ценность времени, спокойное отношение к трудности, отказ от лишней тревоги. "
            "Современным языком, без архаизмов, без имён философов и без «препятствие — это путь».\n"
            f"- harsh: {counts['harsh']} шт. (5–14 слов) — жёсткий, резкий, разговорный пинок против лени и отмазок. "
            "Допустимы грубоватые разговорные слова («фигня», «плевать», «тупить»), но БЕЗ мата и агрессивных оскорблений личности.\n\n"
            "ОБЩИЕ ПРАВИЛА:\n"
            "- Человек только что включил экран: НЕ обвиняй его в том, что он уже залипает/скроллит.\n"
            "- НЕ упоминай устройства (ноутбук, компьютер, телефон, смартфон), соцсети (TikTok, Instagram, YouTube, Reels, Shorts) и время суток (утро, вечер).\n"
            "- Пиши в нейтральном роде (подходит любому).\n"
            "- Запрещены клише («верь в себя», «ты сможешь», «успех ждёт»).\n"
            "- Ровно 1 законченная фраза (1–2 коротких предложения, 2–22 слова, <= 180 символов), без внешних кавычек, эмодзи, нумерации, имён авторов и пояснений.\n\n"
            f"НЕ повторяй смысл и конструкции этих существующих фраз:\n{avoid_block}"
        )
    else:
        system_prompt = (
            "You generate fresh, concise focus reminders in English for a desktop popup shown right "
            "when the user turns on or unlocks their screen. "
            "Return STRICTLY valid JSON: "
            '{"quotes": [{"category": "question|mantra|study|stoic|harsh", "text": "..."}]}.'
        )
        user_prompt = (
            f"Generate exactly {count} new, non-duplicate English phrases.\n"
            f"Category quotas:\n"
            f"- question: {counts['question']} items (5–13 words) — short, sharp question to pick one concrete task before starting. Calm, matter-of-fact tone.\n"
            f"- mantra: {counts['mantra']} items (3–9 words) — crisp starting directive before work begins. Zero fluff or melodrama.\n"
            f"- study: {counts['study']} items (10–20 words) — non-obvious practical advice for studying or retention: "
            "active recall, explaining in your own words, solving a problem before reading theory, error analysis, interleaving, self-testing. "
            "NO clichés like 'drink water', 'take breaks', or 'get enough sleep'.\n"
            f"- stoic: {counts['stoic']} items (8–18 words) — brief practical stoicism: controlling only your own actions, "
            "value of time, calm acceptance of difficulty, dropping needless anxiety. Modern plain English, no archaisms, "
            "no philosopher names, and never 'the obstacle is the way'.\n"
            f"- harsh: {counts['harsh']} items (5–14 words) — blunt, gritty, conversational wake-up call against laziness and excuses. "
            "Public-safe punchy language without profanity or personal insults.\n\n"
            "STRICT RULES:\n"
            "- The user just unlocked their screen: do NOT accuse them of already scrolling.\n"
            "- Do NOT mention devices (laptop, computer, phone, smartphone), social media (TikTok, Instagram, YouTube, Reels, Shorts), or time of day (morning, evening, tonight).\n"
            "- Ban hustle clichés ('believe in yourself', 'you got this', 'success awaits').\n"
            "- Exactly 1 complete phrase (1–2 short sentences, 2–22 words, <= 180 chars), no wrapping quotes, emojis, numbering, author names, or commentary.\n\n"
            f"Do NOT repeat the meaning or structure of these existing phrases:\n{avoid_block}"
        )

    return system_prompt, user_prompt


def call_deepseek(
    api_key: str,
    lang: str,
    count: int,
    existing_texts: list[str],
    *,
    timeout: int = REQUEST_TIMEOUT_SEC,
) -> list[dict[str, str]]:
    """Request a batch of quotes for one language from DeepSeek chat completions."""
    system_prompt, user_prompt = build_prompts(lang, count, existing_texts)
    payload = {
        "model": DEEPSEEK_MODEL,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "response_format": {"type": "json_object"},
        "temperature": 1.1,
        "max_tokens": min(4000, max(1200, count * 90)),
    }
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        DEEPSEEK_API_URL,
        data=data,
        method="POST",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "User-Agent": "FocusQuote-DailyGenerator/1.0",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw_body = resp.read().decode("utf-8")
    parsed = json.loads(raw_body)
    content = parsed["choices"][0]["message"]["content"]
    inner = json.loads(content)
    items = inner.get("quotes") if isinstance(inner, dict) else inner
    if not isinstance(items, list):
        raise ValueError("Response JSON does not contain a 'quotes' list")
    result: list[dict[str, str]] = []
    for item in items:
        if isinstance(item, dict):
            result.append(
                {
                    "text": str(item.get("text") or ""),
                    "category": str(item.get("category") or "general").strip().lower(),
                }
            )
        elif isinstance(item, str):
            result.append({"text": item, "category": "general"})
    return result


def filter_new_quotes(
    lang: str,
    candidates: list[dict[str, str]],
    existing_entries: list[dict[str, str]],
    builtin_norms: list[str],
    today_str: str,
) -> list[dict[str, str]]:
    """Clean, validate, and deduplicate newly generated quotes against existing and builtin pools."""
    known_ids = {item["id"] for item in existing_entries}
    known_norms = [text_utils.normalize_text(item["text"]) for item in existing_entries]
    known_norms.extend(builtin_norms)

    accepted: list[dict[str, str]] = []
    for item in candidates:
        cleaned = text_utils.clean_quote_text(str(item.get("text") or ""))
        if not text_utils.validate_quote(cleaned, lang):
            continue
        cat = str(item.get("category") or "general").strip().lower()
        if cat not in text_utils.VALID_CATEGORIES:
            cat = "general"

        qid = text_utils.make_quote_id(lang, cleaned)
        norm = text_utils.normalize_text(cleaned)
        if qid in known_ids:
            continue
        if text_utils.is_fuzzy_duplicate(norm, known_norms, already_normalized=True):
            continue

        known_ids.add(qid)
        known_norms.append(norm)
        accepted.append(
            {
                "id": qid,
                "text": cleaned,
                "category": cat,
                "added_at": today_str,
            }
        )
    return accepted


def write_json_atomic(path: Path, payload: dict[str, object]) -> None:
    """Write JSON atomically using a temporary file in the target directory."""
    path.parent.mkdir(parents=True, exist_ok=True)
    serialized = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.stem}_", suffix=".tmp", dir=path.parent)
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(serialized)
        os.replace(tmp_path, path)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise


def run_generation(
    *,
    api_key: str,
    output_path: Path = DEFAULT_OUTPUT_FILE,
    count_per_lang: int = 30,
    max_quotes_per_lang: int = MAX_QUOTES_PER_LANG,
    builtin_file: Path = BUILTIN_QUOTES_FILE,
    legacy_file: Path = LEGACY_DAILY_FILE,
    fetcher=call_deepseek,
) -> int:
    """Accumulate new DeepSeek quotes into output_path; never touches file without an API key."""
    if not api_key or not api_key.strip():
        print(
            "Error: DEEPSEEK_API_KEY is missing or empty. Leaving docs/ai_quotes_db.json untouched.",
            file=sys.stderr,
        )
        return 1

    today_str = dt.date.today().isoformat()
    existing = load_existing_db(output_path, legacy_path=legacy_file, today=today_str)
    builtin_norms = load_builtin_norms(builtin_file)

    updated: dict[str, list[dict[str, str]]] = {lang: list(existing[lang]) for lang in LANGUAGES}
    added_counts: dict[str, int] = {lang: 0 for lang in LANGUAGES}
    success_langs = 0

    for lang in LANGUAGES:
        existing_texts = [item["text"] for item in existing[lang]]
        try:
            raw_candidates = fetcher(api_key.strip(), lang, count_per_lang, existing_texts)
            new_entries = filter_new_quotes(
                lang=lang,
                candidates=raw_candidates,
                existing_entries=existing[lang],
                builtin_norms=builtin_norms[lang],
                today_str=today_str,
            )
            if len(new_entries) < MIN_NEW_QUOTES_PER_LANG:
                print(
                    f"[{lang}] Only {len(new_entries)} valid new quotes (< {MIN_NEW_QUOTES_PER_LANG}); "
                    "keeping existing entries unchanged.",
                    file=sys.stderr,
                )
                continue
            updated[lang].extend(new_entries)
            if max_quotes_per_lang > 0 and len(updated[lang]) > max_quotes_per_lang:
                updated[lang] = updated[lang][-max_quotes_per_lang:]
            added_counts[lang] = len(new_entries)
            success_langs += 1
            print(f"[{lang}] Added {len(new_entries)} new quotes (total: {len(updated[lang])}).")
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, KeyError, IndexError, ValueError) as exc:
            print(
                f"[{lang}] Generation failed ({exc}); keeping existing entries unchanged.",
                file=sys.stderr,
            )

    if success_langs == 0 and output_path.is_file():
        print(
            "Error: No language succeeded and target DB already exists; leaving file untouched.",
            file=sys.stderr,
        )
        return 1

    if max_quotes_per_lang > 0:
        for lang in LANGUAGES:
            if len(updated[lang]) > max_quotes_per_lang:
                updated[lang] = updated[lang][-max_quotes_per_lang:]

    payload = {
        "updated_at": today_str,
        "provider": "DeepSeek",
        "total": {lang: len(updated[lang]) for lang in LANGUAGES},
        "quotes": updated,
    }
    write_json_atomic(output_path, payload)
    print(f"Saved {output_path} (added: {added_counts}).")
    return 0 if success_langs > 0 else 1


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    default_count_raw = os.getenv("QUOTES_PER_LANG", "30").strip()
    try:
        default_count = max(5, int(default_count_raw))
    except ValueError:
        default_count = 30

    parser = argparse.ArgumentParser(description="Generate daily AI quotes for FocusQuote.")
    parser.add_argument(
        "--count",
        type=int,
        default=default_count,
        help="Target number of new quotes per language (default: QUOTES_PER_LANG or 30)",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT_FILE,
        help="Path to docs/ai_quotes_db.json",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    api_key = os.getenv("DEEPSEEK_API_KEY", "").strip()
    return run_generation(
        api_key=api_key,
        output_path=args.output,
        count_per_lang=max(5, args.count),
    )


if __name__ == "__main__":
    sys.exit(main())
