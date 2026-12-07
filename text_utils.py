"""Shared text normalization, hashing, fuzzy deduplication, and quote validation utilities."""

from __future__ import annotations

import difflib
import hashlib
import re
from collections.abc import Iterable

VALID_CATEGORIES: tuple[str, ...] = ("question", "mantra", "study", "stoic", "harsh")
KAZAKH_SPECIFIC_CHARS: frozenset[str] = frozenset("әіңғүұқөһ")
MIN_WORDS = 2
MAX_WORDS = 22
MAX_CHARS = 180

# Strip punctuation/symbols while preserving Unicode letters & digits (and replacing underscores).
_NON_WORD_RE = re.compile(r"[^\w\s]+", re.UNICODE)
_WHITESPACE_RE = re.compile(r"\s+")
_LEADING_NUMBERING_RE = re.compile(r"^\s*(?:\d+\s*[.)\-:]|[-•*—–])\s+")
_STRICT_NUMBERING_RE = re.compile(r"^\s*\d+[.)]\s*")
_EMOJI_RE = re.compile(
    r"[\U0001F300-\U0001FAFF\U00002600-\U000027BF\uFE0F\u200D]"
)

_CYRILLIC_RE = re.compile(r"[а-яёәіңғүұқөһ]", re.IGNORECASE)
_ASCII_LATIN_RE = re.compile(r"[a-z]", re.IGNORECASE)

# Whole-word stop-words using (?<!\w)...(?!\w) so words like "таңда", "таңдау",
# "кешігу", and "утроить" are NOT falsely rejected.
_STOP_WORDS: tuple[str, ...] = (
    # Devices (ru, en, kk)
    "ноутбук",
    "ноутбука",
    "ноутбуке",
    "ноутбуком",
    "ноутбукты",
    "ноутбукта",
    "ноут",
    "компьютер",
    "компьютера",
    "компьютере",
    "компьютерді",
    "компьютерде",
    "комп",
    "телефон",
    "телефона",
    "телефоне",
    "телефонды",
    "телефонда",
    "смартфон",
    "смартфона",
    "смартфонды",
    "laptop",
    "laptops",
    "computer",
    "computers",
    "phone",
    "phones",
    "smartphone",
    "smartphones",
    # Social media
    "tiktok",
    "instagram",
    "youtube",
    "reels",
    "shorts",
    "тикток",
    "инстаграм",
    "ютуб",
    "рилс",
    "шортс",
    # Time of day
    "утро",
    "утром",
    "вечер",
    "вечером",
    "morning",
    "evening",
    "tonight",
    "таң",
    "таңертең",
    "кеш",
    "кешке",
)

_STOP_WORDS_RE = re.compile(
    r"(?<!\w)(?:" + "|".join(re.escape(w) for w in _STOP_WORDS) + r")(?!\w)",
    re.IGNORECASE | re.UNICODE,
)

# Clichés (substring match on lowercased text with collapsed spaces).
_CLICHES: dict[str, tuple[str, ...]] = {
    "ru": (
        "верь в себя",
        "ты сможешь",
        "успех жд",
        "путь в тысячу ли",
        "сделай первый шаг к мечте",
        "твой фокус — твоя сила",
        "твой фокус - твоя сила",
        "препятствие — это путь",
        "препятствие - это путь",
        "пей воду",
        "делай перерыв",
        "высыпайся",
    ),
    "kk": (
        "өзіңе сен",
        "сенің қолыңнан келеді",
        "жетістік күтіп тұр",
        "арманыңа алғашқы қадам",
        "су іш",
        "үзіліс жаса",
        "ұйқыңды қандыр",
    ),
    "en": (
        "believe in yourself",
        "you got this",
        "you can do it",
        "success awaits",
        "journey of a thousand miles",
        "chase your dreams",
        "obstacle is the way",
        "drink water",
        "take breaks",
        "get enough sleep",
    ),
}

# Hard profanity / slurs (allow mild colloquial punch like "фигня", "плевать", "тупить").
_PROFANITY_RE = re.compile(
    r"(?<!\w)(?:"
    r"бля\w*|сук\w*|ху[йяеию]\w*|пизд\w*|еб[аиуоы]\w*|ёб\w*|наху\w*|поху\w*|"
    r"fuck\w*|shit\w*|bitch\w*|asshole\w*|cunt\w*|"
    r"сік\w*|қотақ\w*|шешең\w*"
    r")(?!\w)",
    re.IGNORECASE | re.UNICODE,
)


def normalize_text(text: str) -> str:
    """Normalize text: lowercase, ё->е, strip punctuation/underscores, collapse spaces."""
    if not isinstance(text, str):
        return ""
    lowered = text.lower().replace("ё", "е")
    no_punct = _NON_WORD_RE.sub(" ", lowered).replace("_", " ")
    return _WHITESPACE_RE.sub(" ", no_punct).strip()


def make_quote_id(lang: str, text: str) -> str:
    """Return deterministic 12-character SHA-1 ID for (lang, normalized_text)."""
    norm = normalize_text(text)
    lang_code = str(lang or "").strip().lower()
    digest = hashlib.sha1(f"{lang_code}:{norm}".encode()).hexdigest()
    return digest[:12]


def is_fuzzy_duplicate(
    candidate: str,
    existing_norms: Iterable[str],
    *,
    seq_threshold: float = 0.72,
    jaccard_threshold: float = 0.65,
    already_normalized: bool = False,
) -> bool:
    """Return True if candidate matches or is near-duplicate of any existing phrase."""
    cand_norm = candidate.strip() if already_normalized else normalize_text(candidate)
    if not cand_norm:
        return True
    cand_words = set(cand_norm.split())

    for item in existing_norms:
        other_norm = item if already_normalized else normalize_text(item)
        if not other_norm:
            continue
        if cand_norm == other_norm:
            return True
        if difflib.SequenceMatcher(None, cand_norm, other_norm).ratio() >= seq_threshold:
            return True
        if cand_words:
            other_words = set(other_norm.split())
            if other_words:
                union_len = len(cand_words | other_words)
                if union_len > 0 and (len(cand_words & other_words) / union_len) >= jaccard_threshold:
                    return True
    return False


def clean_quote_text(raw_text: str) -> str:
    """Clean raw AI output by stripping numbering, markdown, wrapping quotes, and excess whitespace."""
    if not isinstance(raw_text, str):
        return ""
    text = _WHITESPACE_RE.sub(" ", raw_text).strip()
    text = _LEADING_NUMBERING_RE.sub("", text)
    text = text.strip("\"'«»„“”`*•—–- ")
    return _WHITESPACE_RE.sub(" ", text).strip()


def get_validation_error(text: str, lang: str) -> str | None:
    """Return a short error code if quote violates rules, or None when valid."""
    if not isinstance(text, str):
        return "not_a_string"
    if "\n" in text or "\r" in text:
        return "contains_newline"

    stripped = text.strip()
    if not stripped:
        return "empty"
    if len(stripped) > MAX_CHARS:
        return "too_long_chars"
    if _STRICT_NUMBERING_RE.match(stripped):
        return "contains_numbering"
    if _EMOJI_RE.search(stripped):
        return "contains_emoji"

    words = stripped.split()
    if len(words) < MIN_WORDS:
        return "too_few_words"
    if len(words) > MAX_WORDS:
        return "too_many_words"

    if _STOP_WORDS_RE.search(stripped):
        return "contains_stop_word"
    if _PROFANITY_RE.search(stripped):
        return "contains_profanity"

    lang_code = str(lang or "").strip().lower()
    lowered = _WHITESPACE_RE.sub(" ", stripped.lower()).replace("ё", "е")
    for cliche in _CLICHES.get(lang_code, ()):
        if cliche in lowered:
            return "contains_cliche"

    alpha_chars = [ch for ch in stripped if ch.isalpha()]
    if not alpha_chars:
        return "no_alpha"
    alpha_count = len(alpha_chars)
    cyrillic_count = len(_CYRILLIC_RE.findall(stripped))
    latin_count = len(_ASCII_LATIN_RE.findall(stripped))
    kazakh_count = sum(1 for ch in stripped.lower() if ch in KAZAKH_SPECIFIC_CHARS)

    if lang_code == "en":
        if cyrillic_count > 0:
            return "unexpected_cyrillic"
        if (latin_count / alpha_count) < 0.70:
            return "insufficient_latin"
    elif lang_code == "ru":
        if kazakh_count > 0:
            return "unexpected_kazakh_chars"
        if (cyrillic_count / alpha_count) < 0.70:
            return "insufficient_cyrillic"
    elif lang_code == "kk":
        if (cyrillic_count / alpha_count) < 0.70:
            return "insufficient_cyrillic"
        if kazakh_count == 0 or (kazakh_count / alpha_count) < 0.04:
            return "insufficient_kazakh_chars"

    return None


def validate_quote(text: str, lang: str) -> bool:
    """Return True if the quote passes all formatting, stop-word, and language checks."""
    return get_validation_error(text, lang) is None
