# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [1.2.0] - 2026-12-09

### Changed

- Replaced `requests` with standard-library `urllib.request` (`_post_json`) in
  `focus_popup.py` and removed `requests` from `requirements.txt` and
  `pyproject.toml`.
- Changed the AI API request timeout from `(2.5, 4.0)` tuple to a unified `5.0`s
  float timeout (`API_TIMEOUT_SEC = 5.0`).
- Simplified the Settings window UI by removing advanced AI provider/key fields
  and technical jargon.
- Optimized `focusquote.spec`: expanded `excludes` (unused `PyQt6` submodules,
  `unittest`, `pydoc`, `pdb`, `doctest`) and filtered unused Qt6 DLLs
  (`opengl32sw.dll`, `Qt6Pdf.dll`, `Qt6Network.dll`, `Qt6Svg.dll`, etc.),
  unused plugins, and `.qm` translation catalogs; reduced `dist\FocusQuote`
  from ~100 MB (91.10 MB with `excludes` only) to **56.77 MB** uncompressed
  without UPX (removing `opengl32sw.dll` should be verified on GPU-less VMs
  before release).

### Fixed

- Restored `docs/index.html` with the FocusQuote landing page (replacing an
  erroneously committed quiz file) and updated its EN/RU copy without technical
  jargon.
- Restored UTF-8 BOM on `install_task.ps1`, `uninstall_task.ps1`, and
  `create_shortcut.ps1` for Windows PowerShell 5.1 and CI compatibility.

## [1.1.0] - 2026-12-08

### Added

- Multi-language UI and quote pools (Kazakh, Russian, English).
- Free shared daily AI quotes library synced into local SQLite storage with
  non-repeating deck-of-cards traversal.
- Optional personal AI provider selection (DeepSeek, OpenRouter, Groq) and
  harsh-quotes toggle.

### Fixed

- Standalone `FocusQuote.exe` frozen-build path resolution and Task Scheduler
  autostart support.
- Converted PowerShell helper scripts (`install_task.ps1`, `uninstall_task.ps1`,
  `create_shortcut.ps1`) to pure ASCII with UTF-8 BOM so Windows PowerShell 5.1
  never fails on CP1251/non-ASCII locales.
- Quoted Task Scheduler executable paths containing spaces and added
  `Kernel-Power` EventID `107` wake trigger.
- Validated registered Task Scheduler XML target/enabled state and Win32
  `GetUserNameExW` user resolution in `settings_window.py`.

## [1.0.0] - 2026-12-06

### Added

- Anti-procrastination popup card for Windows 11 with dark-minimalist design.
- Autostart via Windows Task Scheduler on login, screen unlock, Modern Standby
  (S0) and classic sleep (S3) wake.
- Offline quote database of 100 unique phrases with no-immediate-repeat logic.
- Optional AI-generated quotes via an external AI API.
- Settings window: autostart toggle, API key, cooldown timer, wake delay,
  sticker picker and live preview.
- Single-instance mutex protection and multi-monitor centering.
- `--version`, `--offline`, `--no-delay` and `--settings` CLI flags.
- PyInstaller build spec and `build.ps1` for producing a standalone `.exe`.
- Automated test suite (pytest) and linting (ruff).
- GitHub Actions CI (lint + test) and release workflow (build `.exe` on tag).
- Open-source community files: CONTRIBUTING, CODE_OF_CONDUCT, SECURITY.

### Fixed

- PowerShell helper scripts (`install_task.ps1`, `uninstall_task.ps1`) were
  saved without a UTF-8 BOM, causing Windows PowerShell 5.1 to fail parsing the
  Cyrillic text and breaking autostart install/uninstall. They are now saved as
  UTF-8 with BOM.
- Runtime state (`last_quote.txt`) is now written to `%LOCALAPPDATA%\FocusQuote`
  so the app works when installed in a read-only location such as Program Files.

[Unreleased]: https://github.com/DzhamshitovDanial/quote-app/compare/v1.2.0...HEAD
[1.2.0]: https://github.com/DzhamshitovDanial/quote-app/releases/tag/v1.2.0
[1.1.0]: https://github.com/DzhamshitovDanial/quote-app/releases/tag/v1.1.0
[1.0.0]: https://github.com/DzhamshitovDanial/quote-app/releases/tag/v1.0.0
