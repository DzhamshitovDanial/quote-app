<div align="center">

<img src="docs/assets/logo.png" alt="FocusQuote logo" width="88" />

# FocusQuote

**A zero-background-RAM anti-procrastination popup for Windows 10 & 11.**

Appears centered on your active monitor on sign-in, unlock, or wake — delivers one sharp focus prompt — and exits completely.

[![CI](https://github.com/DzhamshitovDanial/quote-app/actions/workflows/ci.yml/badge.svg)](https://github.com/DzhamshitovDanial/quote-app/actions/workflows/ci.yml)
[![Release](https://github.com/DzhamshitovDanial/quote-app/actions/workflows/release.yml/badge.svg)](https://github.com/DzhamshitovDanial/quote-app/actions/workflows/release.yml)
[![Latest Release](https://img.shields.io/github/v/release/DzhamshitovDanial/quote-app)](https://github.com/DzhamshitovDanial/quote-app/releases/latest)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-3776AB.svg)](https://www.python.org/downloads/)
[![Platform: Windows 10 & 11](https://img.shields.io/badge/platform-Windows%2010%20%26%2011-0078D6.svg)](#)
[![License: GPL v3](https://img.shields.io/badge/License-GPLv3-blue.svg)](LICENSE)

[Download Latest Release](https://github.com/DzhamshitovDanial/quote-app/releases/latest) · [Website](https://dzhamshitovdanial.github.io/quote-app/) · [Changelog](CHANGELOG.md) · [Report Bug](https://github.com/DzhamshitovDanial/quote-app/issues/new?template=bug_report.yml) · [Request Feature](https://github.com/DzhamshitovDanial/quote-app/issues/new?template=feature_request.yml)

</div>

---

## Preview

<div align="center">
<table>
  <tr>
    <td align="center" valign="bottom">
      <img src="docs/screenshots/card.png" alt="FocusQuote popup card" width="460" /><br />
      <sub><b>Focus Card</b> — frameless dark popup centered on your active display</sub>
    </td>
    <td align="center" valign="bottom">
      <img src="docs/screenshots/settings.png" alt="FocusQuote settings window" width="280" /><br />
      <sub><b>Settings</b> — language, autostart, library sync &amp; timers</sub>
    </td>
  </tr>
</table>
</div>

## Key Features

- **0 MB Background Footprint** — No tray icon or resident daemon. Windows Task Scheduler launches FocusQuote only when needed, and the process terminates completely as soon as you press `Back to work [Esc]`.
- **Wakes With Your PC** — Triggers on user sign-in (`AtLogOn`), screen unlock (`SessionUnlock`), Modern Standby `S0` wake (`Kernel-Power` Event IDs `507` & `107`), and classic `S3` sleep/hibernate resume (`Power-Troubleshooter` Event ID `1`), including on battery.
- **Offline-First + Free Daily Quotes** — Ships with **300 built-in prompts** stored in local SQLite (`focusquote.db`) using **deck-of-cards non-repeating selection**, and optionally syncs fresh daily lines from a shared library with no API key or account required.
- **Three Built-In Languages (`en`, `ru`, `kk`)** — Switch between **English**, **Русский**, and **Қазақша** directly in Settings; both the UI and active quote pool update immediately.
- **Anti-Autopilot Cooldown & Blunt Mode** — Configurable dismissal countdown (`COOLDOWN_SEC`, default `3 s`) with a progress bar prevents reflexively closing the card, while **Blunt quotes** lets you toggle sharp, direct nudges.
- **Dark-Minimalist Native UI** — Frameless `480 px` rounded card with smooth fade-in, cursor-aware multi-monitor centering, click-and-drag repositioning, and optional custom rounded stickers.

## Quick Start

### Option A: Standalone Windows `.exe` (Recommended)

No Python installation required (~57 MB uncompressed):

1. Open [**Releases**](https://github.com/DzhamshitovDanial/quote-app/releases/latest) and download `FocusQuote-vX.Y.Z-windows.zip`.
2. Extract it to a permanent folder (for example, `Documents\FocusQuote`).
3. Run `FocusQuote.exe`, click `⚙`, and toggle **Autostart** on.

> [!NOTE]
> Windows SmartScreen may show an *"Unknown publisher"* warning on first launch because open-source builds are not code-signed. Click **More info → Run anyway** to continue.

### Option B: Run From Source

```powershell
git clone https://github.com/DzhamshitovDanial/quote-app.git
cd quote-app
python -m pip install -r requirements.txt
powershell -ExecutionPolicy Bypass -File .\create_shortcut.ps1
```

Double-click the created **`FocusQuote.lnk`** (on your Desktop or in the repo root) to open Settings and enable **Autostart**.

## Architecture & Engineering Highlights

```mermaid
flowchart LR
    A["Windows Event<br/>(Logon / Unlock / S0 & S3 Wake)"] --> B["Task Scheduler<br/>(FocusQuote.exe or pythonw)"]
    B --> C["Win32 Single-Instance Mutex<br/>+ .env / %LOCALAPPDATA% Config"]
    C --> D["SQLite Deck<br/>(Non-repeating local selection)"]
    D --> E["PyQt6 Frameless Card<br/>(Cursor-aware monitor centering)"]
    E -.->|"Optional background sync<br/>(after WAKE_DELAY_SEC)"| F["GitHub Pages JSON<br/>(Updated daily via CI)"]
    E -->|"Dismiss [Esc]"| G["Process Exits<br/>(0 MB RAM)"]
```

- **Zero-Cost Daily AI Pipeline**: Instead of requiring every user to manage API keys or hosting a backend, [`.github/workflows/daily_quotes.yml`](.github/workflows/daily_quotes.yml) generates fresh daily prompts on a schedule and commits them to `docs/ai_quotes_db.json` (served via GitHub Pages). Clients fetch incremental updates into local SQLite.
- **Lean Runtime & Build (~57 MB)**: Uses only `PyQt6` and `python-dotenv` alongside Python's standard library (`urllib.request`, `sqlite3`). Replacing `requests` with `urllib.request` and pruning unused Qt6 modules, DLLs, plugins, and translation catalogs in [`focusquote.spec`](focusquote.spec) cut the uncompressed PyInstaller bundle from ~100 MB to ~57 MB without UPX.
- **Resilient Windows Integration**: Uses Win32 single-instance mutexes (with seamless handoff when opening Settings from the card), XML verification for registered Task Scheduler triggers, automatic `%LOCALAPPDATA%\FocusQuote` fallback for read-only install directories (e.g., `Program Files`), and pure-ASCII UTF-8 BOM PowerShell scripts for Windows PowerShell 5.1 compatibility.
- **Cross-Version CI Verification**: Every push and PR runs `ruff`, PowerShell AST + UTF-8 BOM checks, and `pytest` / `pytest-qt` (`QT_QPA_PLATFORM=offscreen`) across Python `3.10–3.13` on Windows.

## CLI Usage

```powershell
python focus_popup.py              # Show the focus card
python focus_popup.py --settings   # Open the Settings window
python focus_popup.py --offline    # Force offline mode (skip remote sync and live API calls)
python focus_popup.py --no-delay   # Skip WAKE_DELAY_SEC before background sync
python focus_popup.py --version    # Print installed version and exit
```

## Configuration & Advanced Options

Everyday options are managed through **Settings** (`⚙` on the card or `FocusQuote.lnk`) and saved to `.env` in the app folder (or `%LOCALAPPDATA%\FocusQuote` when read-only).

<details>
<summary><b>Environment variables (<code>.env</code>) &amp; optional live AI providers</b></summary>

See [`.env.example`](.env.example) for the full template:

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

</details>

<details>
<summary><b>Custom sticker, manual Task Scheduler scripts &amp; building the <code>.exe</code></b></summary>

- **Custom Sticker**: Pick any `.png` or `.jpg` in **Settings → Sticker**. It is copied to `assets/sticker.png` or `assets/sticker.jpg` in your writable config folder and rendered above the quote with rounded corners (up to `120 px` tall).
- **Manual Autostart (PowerShell)**:
  ```powershell
  powershell -ExecutionPolicy Bypass -File .\install_task.ps1
  powershell -ExecutionPolicy Bypass -File .\uninstall_task.ps1
  ```
  Both scripts auto-detect `FocusQuote.exe` or `pythonw.exe` (preferring `.venv\Scripts\pythonw.exe` when running from source).
- **Build Standalone Executable**:
  ```powershell
  powershell -ExecutionPolicy Bypass -File .\build.ps1
  ```
  Installs dev dependencies, runs `pytest`, and outputs `dist\FocusQuote\FocusQuote.exe` via [`focusquote.spec`](focusquote.spec).

</details>

## Development

```powershell
python -m pip install -r requirements-dev.txt
$env:QT_QPA_PLATFORM = "offscreen"; python -m pytest -q
python -m ruff check .
```

<details>
<summary><b>Project structure</b></summary>

```text
quote-app/
├── focus_popup.py              # CLI entry point & compatibility exports
├── settings_window.py          # Compatibility re-exports for Settings UI & Task Scheduler
├── quote_store.py              # SQLite storage, deck-of-cards selection & remote sync
├── i18n.py                     # Localization strings (kk, ru, en)
├── text_utils.py               # Text normalization, deduplication & validation helpers
├── quotes.json                 # 300 built-in offline prompts (100 per language)
├── focusquote/                 # Core application package
│   ├── paths.py                # Path resolution (%LOCALAPPDATA% fallback) & .env persistence
│   ├── win_platform.py         # Win32 mutex, Task Scheduler XML checks & UAC worker
│   ├── ai_client.py            # HTTPS-validated LLM client, prompts & offline fallback
│   ├── styles.py               # QSS stylesheets & dark theme constants
│   ├── ui_helpers.py           # Frameless draggable card base, gear icon & sticker loader
│   ├── card_window.py          # Main FocusQuoteWindow & background sync worker
│   └── settings_ui.py          # Frameless SettingsWindow & toggle controls
├── scripts/
│   └── generate_daily_quotes.py # CI script appending daily quotes to docs/ai_quotes_db.json
├── docs/                       # GitHub Pages landing page, shared quote DB & screenshots
├── tests/                      # Automated pytest & pytest-qt suite
├── install_task.ps1            # Register Windows Task Scheduler triggers
├── uninstall_task.ps1          # Remove Windows Task Scheduler triggers
├── create_shortcut.ps1         # Create FocusQuote.lnk shortcuts
├── focusquote.spec             # Trimmed PyInstaller build configuration
└── build.ps1                   # Test + PyInstaller build pipeline
```

</details>

## Contributing & License

Contributions, bug reports, and feature ideas are welcome! Please check [CONTRIBUTING.md](CONTRIBUTING.md), [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md), and [SECURITY.md](SECURITY.md) before opening a PR.

Licensed under the [GNU General Public License v3.0 or later (GPL-3.0-or-later)](LICENSE) (due to bundling PyQt6). See [THIRD_PARTY_LICENSES.txt](THIRD_PARTY_LICENSES.txt) for third-party notices.
