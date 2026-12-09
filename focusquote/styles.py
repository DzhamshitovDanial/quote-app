"""QSS stylesheets and visual theme constants for FocusQuote."""

from __future__ import annotations

CARD_QSS = (
    "#card {"
    "  background-color: #18181B;"
    "  border: 1px solid #27272A;"
    "  border-radius: 16px;"
    "}"
)

SETTINGS_CARD_QSS = (
    "#settingsCard {"
    "  background-color: #18181B;"
    "  border: 1px solid #27272A;"
    "  border-radius: 16px;"
    "}"
)

DIVIDER_QSS = "background-color: #27272A; border: none;"
TRANSPARENT_QSS = "background: transparent; border: none;"

HEADER_LABEL_QSS = (
    "font-family: 'Segoe UI';"
    "font-size: 12px;"
    "font-weight: 600;"
    "letter-spacing: 1.2px;"
    "color: #A1A1AA;"
    "background: transparent;"
    "border: none;"
)

TIME_LABEL_QSS = (
    "font-family: 'Segoe UI';"
    "font-size: 14px;"
    "font-weight: 400;"
    "color: #71717A;"
    "background: transparent;"
    "border: none;"
)

QUOTE_LABEL_QSS = (
    "font-family: 'Segoe UI';"
    "font-size: 26px;"
    "font-weight: 700;"
    "color: #FAFAFA;"
    "background: transparent;"
    "border: none;"
)

SOURCE_LABEL_QSS = (
    "font-family: 'Segoe UI';"
    "font-size: 13px;"
    "font-weight: 400;"
    "color: #71717A;"
    "background: transparent;"
    "border: none;"
)

ICON_BTN_QSS = (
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

COOLDOWN_ROW_QSS = TRANSPARENT_QSS

COOLDOWN_PROGRESS_BAR_QSS = (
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

COOLDOWN_LABEL_QSS = (
    "font-family: 'Segoe UI';"
    "font-size: 11px;"
    "color: #71717A;"
    "background: transparent;"
    "border: none;"
)

PRIMARY_PILL_BTN_QSS = (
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

PRIMARY_PILL_BTN_DISABLED_QSS = (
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

SETTINGS_CLOSE_BTN_QSS = (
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

LANG_SWITCH_QSS = (
    "#langSwitch {"
    "  background-color: #18181B;"
    "  border: 1px solid #27272A;"
    "  border-radius: 10px;"
    "}"
)

CARD_TITLE_LABEL_QSS = (
    "font-family: 'Segoe UI';"
    "font-size: 14px;"
    "font-weight: 700;"
    "color: #FAFAFA;"
    "background: transparent;"
    "border: none;"
)

CARD_DESC_LABEL_QSS = (
    "font-family: 'Segoe UI';"
    "font-size: 12px;"
    "color: #A1A1AA;"
    "background: transparent;"
    "border: none;"
)

SECTION_LABEL_QSS = (
    "font-family: 'Segoe UI';"
    "font-size: 12px;"
    "font-weight: 600;"
    "color: #A1A1AA;"
    "background: transparent;"
    "border: none;"
)

SPINBOX_QSS = (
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

STICKER_LABEL_QSS = (
    "font-family: 'Segoe UI'; font-size: 13px; color: #71717A; background: transparent; border: none;"
)

STICKER_ACTIVE_LABEL_QSS = (
    "font-family: 'Segoe UI'; font-size: 13px; color: #FAFAFA; background: transparent; border: none;"
)

REMOVE_STICKER_BTN_QSS = (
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


def status_dot_qss(color: str) -> str:
    return f"background-color: {color}; border-radius: 4px; border: none;"


def cooldown_progress_bar_qss(alpha: int) -> str:
    return (
        "QProgressBar {"
        f"  background-color: rgba(39, 39, 42, {alpha});"
        "  border: none;"
        "  border-radius: 2px;"
        "}"
        "QProgressBar::chunk {"
        f"  background-color: rgba(250, 250, 250, {alpha});"
        "  border-radius: 2px;"
        "}"
    )


def cooldown_label_qss(alpha: int) -> str:
    return (
        "font-family: 'Segoe UI';"
        "font-size: 11px;"
        f"color: rgba(113, 113, 122, {alpha});"
        "background: transparent;"
        "border: none;"
    )


def settings_box_qss(object_name: str) -> str:
    return (
        f"#{object_name} {{"
        "  background-color: #1F1F23;"
        "  border: 1px solid #27272A;"
        "  border-radius: 12px;"
        "}"
    )


def secondary_btn_qss(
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


def segmented_btn_qss(is_active: bool) -> str:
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


def autostart_status_label_qss(color: str) -> str:
    return f"font-family: 'Segoe UI'; font-size: 12px; color: {color}; background: transparent; border: none;"


def toast_label_qss(color: str) -> str:
    return (
        "font-family: 'Segoe UI';"
        "font-size: 12px;"
        "font-weight: 600;"
        f"color: {color};"
        "background: transparent;"
        "border: none;"
    )
