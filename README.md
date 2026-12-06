# FocusQuote

[![CI](https://github.com/DzhamshitovDanial/quote-app/actions/workflows/ci.yml/badge.svg)](https://github.com/DzhamshitovDanial/quote-app/actions/workflows/ci.yml)
[![Release](https://github.com/DzhamshitovDanial/quote-app/actions/workflows/release.yml/badge.svg)](https://github.com/DzhamshitovDanial/quote-app/actions/workflows/release.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/downloads/)
[![Platform: Windows 11](https://img.shields.io/badge/platform-Windows%2011-0078D6.svg)](#)

Лёгкое десктопное приложение для Windows 11 на Python (PyQt6), которое при
включении компьютера, разблокировке экрана или выходе из спящего режима
показывает по центру активного монитора компактную карточку с отрезвляющей
фразой против прокрастинации и бесконечного скролла — и **полностью завершает
процесс** после закрытия окна.

## Скачать

Готовый `.exe` не требует установки Python:

1. Откройте страницу [**Releases**](https://github.com/DzhamshitovDanial/quote-app/releases/latest).
2. Скачайте `FocusQuote-vX.Y.Z-windows.zip`.
3. Распакуйте архив, запустите `FocusQuote.exe`, нажмите `⚙` и включите **«Автозапуск»**.

> Первый запуск может показать предупреждение Windows SmartScreen
> («Неизвестный издатель»), так как сборка не подписана сертификатом. Нажмите
> **«Подробнее» → «Выполнить в любом случае»**.

## Скриншоты

| Карточка цитаты | Окно настроек |
| :---: | :---: |
| ![Карточка](docs/screenshots/card.png) | ![Настройки](docs/screenshots/settings.png) |

> Скриншоты находятся в `docs/screenshots/`. Добавьте `card.png` и
> `settings.png`, чтобы они отобразились здесь и на сайте.

## Возможности

- **Нулевое потребление ОЗУ в фоне**: приложение не висит в трее, а запускается
  по событиям Планировщика заданий Windows и закрывается сразу после нажатия
  `За работу [Esc]`.
- **Windows 11 Modern Standby (S0) и классический сон (S3)**: автозапуск
  срабатывает при входе в систему (`AtLogOn`), разблокировке экрана
  (`SessionUnlock`), выходе из Modern Standby (`Kernel-Power` Event ID `507`) и
  выходе из S3/гибернации (`Power-Troubleshooter` Event ID `1`), включая работу
  от батареи.
- **Офлайн-база и опциональный ИИ**: из коробки работает полностью офлайн на
  базе из 100 уникальных фраз (`quotes.json`) с защитой от повтора двух цитат
  подряд; при желании можно указать свой ключ DeepSeek API в настройках.
- **Окно настроек в один клик**: включение/отключение автозапуска тумблером,
  ввод API-ключа, настройка таймера-защиты (`COOLDOWN_SEC`) и задержки после сна
  (`WAKE_DELAY_SEC`), выбор стикера и кнопка `Проверить окно`.
- **Строгий тёмный минимализм**: карточка `480px` без системных рамок, плавное
  появление, поддержка нескольких мониторов, перетаскивание мышью и
  таймер-защита от случайного мгновенного закрытия.

## Быстрый старт (из исходников)

### 1. Клонирование и установка зависимостей

```powershell
git clone https://github.com/DzhamshitovDanial/quote-app.git
cd quote-app
python -m pip install -r requirements.txt
```

### 2. Создание ярлыка на рабочий стол (рекомендуется)

```powershell
powershell -ExecutionPolicy Bypass -File .\create_shortcut.ps1
```

После этого откройте **`FocusQuote.lnk`** двойным кликом, включите тумблер
**«Автозапуск»** и при желании задайте параметры.

## Конфигурация (`.env`)

Настройки можно менять через графическое окно (`⚙` на карточке или
`FocusQuote.lnk`) либо вручную в файле `.env` (образец — в `.env.example`):

```env
# Опциональный ключ DeepSeek API (оставьте пустым для офлайн-режима)
DEEPSEEK_API_KEY=

# Задержка в секундах перед тем, как карточку можно закрыть (0 — отключить)
COOLDOWN_SEC=3

# Пауза перед запросом к API после пробуждения, чтобы успел подключиться Wi-Fi
WAKE_DELAY_SEC=2
```

> При пустом `DEEPSEEK_API_KEY` или отсутствии `.env` приложение мгновенно
> использует локальные фразы из `quotes.json` без задержек и сетевых запросов.

## Опциональный стикер

Выберите `.png` или `.jpg` в окне настроек — файл скопируется в
`assets/sticker.png` или `assets/sticker.jpg` и отобразится над цитатой со
скруглёнными углами (до `120px` по высоте).

## Запуск из терминала

```powershell
# Окно настроек
python focus_popup.py --settings

# Показать карточку цитаты
python focus_popup.py

# Принудительный офлайн-режим без паузы
python focus_popup.py --offline

# Версия
python focus_popup.py --version
```

## Управление автозапуском вручную (PowerShell)

```powershell
powershell -ExecutionPolicy Bypass -File .\install_task.ps1
powershell -ExecutionPolicy Bypass -File .\uninstall_task.ps1
```

## Сборка исполняемого файла

```powershell
powershell -ExecutionPolicy Bypass -File .\build.ps1
```

Результат: `dist\FocusQuote\FocusQuote.exe`. Сборка автоматически запускает
тесты и использует [`focusquote.spec`](focusquote.spec).

## Разработка

```powershell
python -m pip install -r requirements-dev.txt
python -m pytest -q          # тесты
python -m ruff check .       # линтинг
```

Подробности — в [CONTRIBUTING.md](CONTRIBUTING.md).

## Структура проекта

- `focus_popup.py` — основная карточка цитаты и точка входа (`--settings`, `--offline`, `--no-delay`, `--version`)
- `settings_window.py` — графическое окно настроек
- `quotes.json` — 100 локальных фраз для офлайн-режима
- `install_task.ps1` / `uninstall_task.ps1` — регистрация и удаление задачи в Планировщике заданий Windows
- `create_shortcut.ps1` — создание ярлыков `FocusQuote.lnk` на рабочем столе и в папке проекта
- `focusquote.spec` / `build.ps1` — сборка `.exe` через PyInstaller
- `tests/` — автотесты (pytest)
- `docs/` — лендинг для GitHub Pages и скриншоты
- `assets/icon.ico` — иконка приложения
- `.env.example` — шаблон конфигурации

## Лицензия

Проект распространяется под лицензией [MIT](LICENSE).
