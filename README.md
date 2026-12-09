# FocusQuote

[![CI](https://github.com/DzhamshitovDanial/quote-app/actions/workflows/ci.yml/badge.svg)](https://github.com/DzhamshitovDanial/quote-app/actions/workflows/ci.yml)
[![Release](https://github.com/DzhamshitovDanial/quote-app/actions/workflows/release.yml/badge.svg)](https://github.com/DzhamshitovDanial/quote-app/actions/workflows/release.yml)
[![Daily AI Quotes](https://github.com/DzhamshitovDanial/quote-app/actions/workflows/daily_quotes.yml/badge.svg)](https://github.com/DzhamshitovDanial/quote-app/actions/workflows/daily_quotes.yml)
[![Latest Release](https://img.shields.io/github/v/release/DzhamshitovDanial/quote-app)](https://github.com/DzhamshitovDanial/quote-app/releases/latest)
[![License: GPL v3](https://img.shields.io/badge/License-GPLv3-blue.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/downloads/)
[![Platform: Windows 10 & 11](https://img.shields.io/badge/platform-Windows%2010%20%26%2011-0078D6.svg)](#)

A lightweight Windows 10 & 11 desktop popup built with Python (`PyQt6`) that appears centered on your active monitor whenever you sign in, unlock your screen, or wake your PC from sleep — delivering one sharp anti-procrastination prompt before **exiting completely** so it uses **0 MB RAM** in the background.

[Website](https://dzhamshitovdanial.github.io/quote-app/) · [Download v1.2.0](https://github.com/DzhamshitovDanial/quote-app/releases/latest) · [Changelog](CHANGELOG.md)

## Screenshots

| Focus Card | Settings Window |
| :---: | :---: |
| ![FocusQuote card](docs/screenshots/card.png) | ![FocusQuote settings](docs/screenshots/settings.png) |

## Download (Windows `.exe`)

No Python installation is required. The standalone Windows bundle is ~57 MB uncompressed:

1. Open [**Releases**](https://github.com/DzhamshitovDanial/quote-app/releases/latest).
2. Download `FocusQuote-vX.Y.Z-windows.zip`.
3. Extract the archive to a permanent folder (for example, `Documents\FocusQuote`), run `FocusQuote.exe`, click `⚙`, and toggle **Autostart** on.

> Windows SmartScreen may show an *"Unknown publisher"* prompt on first launch because open-source builds are not code-signed. Click **More info → Run anyway** to proceed.

## Features

- **Zero background memory usage**: No tray icon or resident background daemon. Windows Task Scheduler starts FocusQuote only when needed, and the process terminates completely as soon as you press `Back to work [Esc]`.
- **Windows 10 & 11 sleep, lock, and login triggers**: Triggers on user sign-in (`AtLogOn`), screen unlock (`SessionUnlock`), Modern Standby S0 wake (`Kernel-Power` Event IDs `507` and `107`), and classic S3 sleep/hibernate resume (`Power-Troubleshooter` Event ID `1`), including while on battery power.
- **Three built-in languages (`en`, `ru`, `kk`)**: Switch between **English**, **Русский**, and **Қазақша** directly in Settings — both the interface and the active quote pool update immediately.
- **Offline-first SQLite library + free daily quotes**: Ships with **300 built-in prompts** (100 per language in `quotes.json`) stored in a local SQLite database (`focusquote.db`) using **deck-of-cards non-repeating selection**. When online, FocusQuote syncs fresh daily lines from the shared library (`docs/ai_quotes_db.json`, updated daily by GitHub Actions) — no account or API key required.
- **Blunt quotes & cooldown guard**: Toggle sharp, direct nudges on or off (`ALLOW_HARSH_QUOTES`), and use the configurable cooldown timer (`COOLDOWN_SEC`, default `3 s`) with a progress bar so you read the prompt instead of dismissing it on autopilot.
- **Streamlined Settings window**: Toggle **Autostart** in one click (with Windows Task Scheduler XML validation), view live **Quote library** counts and trigger a manual **Update**, switch **Blunt quotes**, adjust cooldown and wake delays, pick a custom sticker, and test with **Preview card**.
- **Dark-minimalist native UI**: Frameless `480 px` rounded card with smooth fade-in animation, cursor-aware multi-monitor centering, click-and-drag repositioning, and single-instance Windows mutex protection.
- **Lean runtime footprint**: Uses only `PyQt6` and `python-dotenv` alongside Python's standard library (`urllib.request`, `sqlite3`) — zero heavy HTTP client dependencies.

## Quick Start (From Source)

### 1. Clone and install dependencies

```powershell
git clone https://github.com/DzhamshitovDanial/quote-app.git
cd quote-app
python -m pip install -r requirements.txt
```

### 2. Create a Settings shortcut (recommended)

```powershell
powershell -ExecutionPolicy Bypass -File .\create_shortcut.ps1
```

This creates `FocusQuote.lnk` on your Desktop and in the project root. Double-click **`FocusQuote.lnk`** to open Settings and turn on **Autostart**.

## CLI Usage

```powershell
# Show the focus card
python focus_popup.py

# Open the Settings window
python focus_popup.py --settings

# Force offline mode (skip remote library sync and live API requests)
python focus_popup.py --offline

# Skip WAKE_DELAY_SEC before background sync
python focus_popup.py --no-delay

# Print version and exit (FocusQuote 1.2.0)
python focus_popup.py --version
```

## Configuration (`.env`)

All everyday settings can be configured through the Settings window (`⚙` on the card or via `FocusQuote.lnk`). Preferences are saved to `.env` in the application folder (or `%LOCALAPPDATA%\FocusQuote` when installed in a read-only location such as `Program Files`). See [`.env.example`](.env.example) for the full template:

```env
# Interface and quote language: kk (Қазақша), ru (Русский), en (English)
APP_LANGUAGE=ru

# Sync free daily quotes from the shared online library (true/false)
AI_MODE=true

# Allow sharp, direct nudges (true/false)
ALLOW_HARSH_QUOTES=true

# Background sync interval for the shared quote library (hours)
SYNC_INTERVAL_HOURS=12

# Delay in seconds before the card can be dismissed (0 = disable cooldown)
COOLDOWN_SEC=3

# Delay in seconds after wake before syncing (gives Wi-Fi time to reconnect)
WAKE_DELAY_SEC=2

# Optional advanced overrides (.env only): personal live AI generation
# Providers: deepseek | openrouter | groq
AI_PROVIDER=deepseek
AI_API_KEY=
AI_PROXY_URL=
```

> When `AI_MODE=false` (or `--offline` is passed) and `AI_API_KEY` is empty, FocusQuote stays strictly offline and draws from your local SQLite quote deck with zero network requests.

## Custom Sticker

Choose any `.png` or `.jpg` image in **Settings → Sticker**. The image is copied to `assets/sticker.png` or `assets/sticker.jpg` inside your writable config folder and displayed above the quote with rounded corners (up to `120 px` tall).

## Managing Autostart Manually (PowerShell)

```powershell
powershell -ExecutionPolicy Bypass -File .\install_task.ps1
powershell -ExecutionPolicy Bypass -File .\uninstall_task.ps1
```

Both scripts automatically detect `FocusQuote.exe` or `pythonw.exe` (preferring `.venv\Scripts\pythonw.exe` when running from source) and are saved as UTF-8 with BOM for Windows PowerShell 5.1 compatibility.

## Building the Standalone Executable

```powershell
powershell -ExecutionPolicy Bypass -File .\build.ps1
```

The script installs dev dependencies, runs the `pytest` suite, and builds `dist\FocusQuote\FocusQuote.exe` using [`focusquote.spec`](focusquote.spec) (with unused Qt6 modules, DLLs, plugins, and translation catalogs stripped out).

## Development

```powershell
python -m pip install -r requirements-dev.txt
$env:QT_QPA_PLATFORM = "offscreen"; python -m pytest -q   # run test suite
python -m ruff check .                                   # lint
```

See [CONTRIBUTING.md](CONTRIBUTING.md), [SECURITY.md](SECURITY.md), and [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md) for guidelines.

## Project Structure

- `focus_popup.py` — CLI entry point (`--settings`, `--offline`, `--no-delay`, `--version`) and compatibility exports
- `settings_window.py` — compatibility re-export module for the Settings UI and Task Scheduler helpers
- `focusquote/` — internal application package:
  - `paths.py` — path resolution (`%LOCALAPPDATA%\FocusQuote` fallback), provider config, and `.env` persistence
  - `win_platform.py` — single-instance Windows mutex, Task Scheduler XML verification, and UAC autostart worker
  - `ai_client.py` — HTTPS-validated LLM requests, response size guards, prompts, and offline fallback
  - `styles.py` — QSS stylesheets and visual theme constants
  - `ui_helpers.py` — shared frameless draggable card base class, gear icon, and rounded sticker loader
  - `card_window.py` — main FocusCard PyQt6 widget and background sync worker
  - `settings_ui.py` — frameless SettingsWindow PyQt6 widget and toggle controls
- `quote_store.py` — SQLite storage (`focusquote.db`), deck-of-cards non-repeating selection, and shared library sync
- `i18n.py` — UI localization strings for `kk`, `ru`, and `en`
- `text_utils.py` — text normalization, deduplication, and quote validation helpers
- `quotes.json` — 300 built-in offline quotes (100 each in `kk`, `ru`, and `en`)
- `scripts/generate_daily_quotes.py` — CI script that appends daily AI quotes to `docs/ai_quotes_db.json`
- `install_task.ps1` / `uninstall_task.ps1` — register and remove the Windows Task Scheduler triggers
- `create_shortcut.ps1` — create `FocusQuote.lnk` shortcuts on the Desktop and in the app folder
- `focusquote.spec` / `build.ps1` — trimmed PyInstaller build configuration and build script
- `tests/` — automated `pytest` & `pytest-qt` test suite
- `docs/` — GitHub Pages landing page, shared daily quote database (`ai_quotes_db.json`), and screenshots
- `assets/icon.ico` — application icon
- `.env.example` — configuration template

## License

This project is licensed under the [GNU General Public License v3.0 or later (GPL-3.0-or-later)](LICENSE) (due to bundling PyQt6). See [THIRD_PARTY_LICENSES.txt](THIRD_PARTY_LICENSES.txt) for third-party component license notices.
