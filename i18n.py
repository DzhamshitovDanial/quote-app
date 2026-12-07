"""Internationalization helpers and translations for FocusQuote (kk, ru, en)."""

from __future__ import annotations

SUPPORTED_LANGUAGES: tuple[str, ...] = ("kk", "ru", "en")
DEFAULT_LANGUAGE = "ru"

LANGUAGE_LABELS: dict[str, str] = {
    "kk": "Қазақша",
    "ru": "Русский",
    "en": "English",
}


def normalize_language(raw: str | None) -> str:
    """Normalize a language code to one of ('kk', 'ru', 'en'), falling back to 'ru'."""
    if raw is None:
        return DEFAULT_LANGUAGE
    cleaned = str(raw).strip().lower()
    if cleaned in SUPPORTED_LANGUAGES:
        return cleaned
    return DEFAULT_LANGUAGE


def parse_bool(raw: str | bool | None, default: bool = True) -> bool:
    """Parse a boolean setting from string/bool with safe fallback."""
    if isinstance(raw, bool):
        return raw
    if raw is None:
        return default
    cleaned = str(raw).strip().lower()
    if cleaned in ("true", "1", "yes", "on"):
        return True
    if cleaned in ("false", "0", "no", "off"):
        return False
    return default


TRANSLATIONS: dict[str, dict[str, str]] = {
    "kk": {
        "window_title": "FocusQuote",
        "status_ai": "ЖИ ФОКУС",
        "status_offline": "ФОКУС",
        "source_offline": "Кіріктірілген сөз",
        "source_ai_provider": "ЖИ · {provider}",
        "source_ai_cached": "ЖИ · жаңартылды {date}",
        "refresh_tooltip": "Басқа фраза",
        "settings_tooltip": "Баптаулар",
        "action_btn": "Жұмысқа [Esc]",
        "sec_unit": "с",
        "settings_window_title": "Баптаулар — FocusQuote",
        "settings_header": "БАПТАУЛАР · FOCUSQUOTE",
        "close_tooltip": "Жабу [Esc]",
        "language_label": "Тіл",
        "autostart_title": "Автоіске қосу",
        "autostart_on": "Қосулы — жүйеге кіргенде және ұйқыдан кейін",
        "autostart_off": "Өшірулі",
        "autostart_applying": "Қолданылуда...",
        "autostart_wait_toast": "Автоіске қосуды күтіңіз",
        "autostart_err_missing": "{script} файлы табылмады",
        "autostart_err_timeout": "Күту уақыты аяқталды",
        "autostart_err_cancelled": "Пайдаланушы бас тартты",
        "autostart_err_failed": "Жоспарлаушы тапсырмасын өзгерту мүмкін болмады",
        "daily_ai_title": "Күнделікті ЖИ-фразалар (тегін)",
        "refresh_cache_btn": "Жаңарту",
        "harsh_title": "Қатаң фразалар",
        "harsh_desc_on": "ЖИ-фразаларда өткір, сергітетін сөздер қосулы",
        "harsh_desc_off": "Тек сабырлы, бейтарап фокус-фразалар",
        "api_key_label": "Жеке API-кілт (міндетті емес)",
        "api_key_placeholder": "sk-... (бос болса — офлайн)",
        "show_key_btn": "Көрсету",
        "hide_key_btn": "Жасыру",
        "cooldown_label": "Кідіріс таймері (сек)",
        "wake_delay_label": "Ұйқыдан кейінгі кідіріс (сек)",
        "sticker_label": "Стикер",
        "sticker_none": "Таңдалмаған",
        "choose_sticker_btn": "Сурет таңдау",
        "remove_sticker_btn": "Өшіру",
        "sticker_dialog_title": "Стикер таңдау",
        "sticker_dialog_filter": "Суреттер (*.png *.jpg *.jpeg)",
        "sticker_err_invalid": "Жарамсыз сурет файлы",
        "sticker_err_save": "Стикерді сақтау мүмкін болмады",
        "sticker_err_remove": "Стикерді өшіру мүмкін болмады",
        "test_btn": "Терезені тексеру",
        "loading_btn": "Жүктелуде...",
        "save_btn": "Сақтау",
        "saved_toast": "Сақталды",
        "save_err_toast": "Сақтау мүмкін болмады",
    },
    "ru": {
        "window_title": "FocusQuote",
        "status_ai": "AI FOCUS",
        "status_offline": "FOCUS CHECK",
        "source_offline": "Встроенная фраза",
        "source_ai_provider": "ИИ · {provider}",
        "source_ai_cached": "ИИ · обновлено {date}",
        "refresh_tooltip": "Другая цитата",
        "settings_tooltip": "Настройки",
        "action_btn": "За работу [Esc]",
        "sec_unit": "с",
        "settings_window_title": "Настройки FocusQuote",
        "settings_header": "НАСТРОЙКИ · FOCUSQUOTE",
        "close_tooltip": "Закрыть [Esc]",
        "language_label": "Язык",
        "autostart_title": "Автозапуск",
        "autostart_on": "Включено — сработает при входе и после сна",
        "autostart_off": "Выключено",
        "autostart_applying": "Применение...",
        "autostart_wait_toast": "Дождитесь завершения автозапуска",
        "autostart_err_missing": "Не найден файл {script}",
        "autostart_err_timeout": "Превышено время ожидания",
        "autostart_err_cancelled": "Отменено пользователем",
        "autostart_err_failed": "Не удалось изменить задачу планировщика",
        "daily_ai_title": "Ежедневные ИИ-фразы (бесплатно)",
        "refresh_cache_btn": "Обновить",
        "harsh_title": "Жёсткие фразы",
        "harsh_desc_on": "Включены резкие разговорные фразы для ИИ",
        "harsh_desc_off": "Только спокойные, нейтральные фразы",
        "api_key_label": "Свой API-ключ (необязательно)",
        "api_key_placeholder": "sk-... (пусто = офлайн-режим)",
        "show_key_btn": "Показать",
        "hide_key_btn": "Скрыть",
        "cooldown_label": "Таймер-защита (сек)",
        "wake_delay_label": "Задержка после сна (сек)",
        "sticker_label": "Стикер",
        "sticker_none": "Не выбран",
        "choose_sticker_btn": "Выбрать картинку",
        "remove_sticker_btn": "Удалить",
        "sticker_dialog_title": "Выберите стикер",
        "sticker_dialog_filter": "Изображения (*.png *.jpg *.jpeg)",
        "sticker_err_invalid": "Некорректный файл изображения",
        "sticker_err_save": "Не удалось сохранить стикер",
        "sticker_err_remove": "Не удалось удалить стикер",
        "test_btn": "Проверить окно",
        "loading_btn": "Загрузка...",
        "save_btn": "Сохранить",
        "saved_toast": "Сохранено",
        "save_err_toast": "Не удалось сохранить",
    },
    "en": {
        "window_title": "FocusQuote",
        "status_ai": "AI FOCUS",
        "status_offline": "FOCUS CHECK",
        "source_offline": "Built-in quote",
        "source_ai_provider": "AI · {provider}",
        "source_ai_cached": "AI · updated {date}",
        "refresh_tooltip": "Another quote",
        "settings_tooltip": "Settings",
        "action_btn": "Back to work [Esc]",
        "sec_unit": "s",
        "settings_window_title": "FocusQuote Settings",
        "settings_header": "SETTINGS · FOCUSQUOTE",
        "close_tooltip": "Close [Esc]",
        "language_label": "Language",
        "autostart_title": "Autostart",
        "autostart_on": "Enabled — runs on login and wake",
        "autostart_off": "Disabled",
        "autostart_applying": "Applying...",
        "autostart_wait_toast": "Wait for autostart update",
        "autostart_err_missing": "File not found: {script}",
        "autostart_err_timeout": "Operation timed out",
        "autostart_err_cancelled": "Cancelled by user",
        "autostart_err_failed": "Failed to update Task Scheduler",
        "daily_ai_title": "Daily AI quotes (free)",
        "refresh_cache_btn": "Refresh",
        "harsh_title": "Blunt quotes",
        "harsh_desc_on": "Sharp, direct AI nudges enabled",
        "harsh_desc_off": "Calm, neutral focus reminders only",
        "api_key_label": "Personal API key (optional)",
        "api_key_placeholder": "sk-... (empty = offline mode)",
        "show_key_btn": "Show",
        "hide_key_btn": "Hide",
        "cooldown_label": "Cooldown timer (sec)",
        "wake_delay_label": "Wake delay (sec)",
        "sticker_label": "Sticker",
        "sticker_none": "Not selected",
        "choose_sticker_btn": "Choose image",
        "remove_sticker_btn": "Remove",
        "sticker_dialog_title": "Choose sticker",
        "sticker_dialog_filter": "Images (*.png *.jpg *.jpeg)",
        "sticker_err_invalid": "Invalid image file",
        "sticker_err_save": "Failed to save sticker",
        "sticker_err_remove": "Failed to remove sticker",
        "test_btn": "Preview card",
        "loading_btn": "Loading...",
        "save_btn": "Save",
        "saved_toast": "Saved",
        "save_err_toast": "Failed to save",
    },
}


def tr(lang: str | None, key: str, **kwargs: object) -> str:
    """Return localized string for key with safe fallback to Russian."""
    code = normalize_language(lang)
    table = TRANSLATIONS.get(code, TRANSLATIONS[DEFAULT_LANGUAGE])
    template = table.get(key) or TRANSLATIONS[DEFAULT_LANGUAGE].get(key, key)
    if kwargs:
        return template.format(**kwargs)
    return template
