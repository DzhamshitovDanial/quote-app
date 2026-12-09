# Contributing to FocusQuote

Thanks for your interest in improving FocusQuote! This document explains how to
set up a development environment, run the tests, and submit changes.

## Development setup

```powershell
git clone https://github.com/DzhamshitovDanial/quote-app.git
cd quote-app
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
```

## Running the app

```powershell
# Quote popup
python focus_popup.py

# Settings window
python focus_popup.py --settings

# Force offline mode
python focus_popup.py --offline
```

## Tests and linting

```powershell
python -m pytest -q
python -m ruff check .
```

Both must pass before a pull request is merged. CI runs them on every push and
pull request across Python 3.10–3.13.

## Building the executable

```powershell
powershell -ExecutionPolicy Bypass -File .\build.ps1
```

The output is written to `dist\FocusQuote\FocusQuote.exe`.

## PowerShell script encoding

The helper scripts (`install_task.ps1`, `uninstall_task.ps1`,
`create_shortcut.ps1`) are written in pure ASCII and **must be saved as UTF-8
with BOM** so Windows PowerShell 5.1 always reads them reliably across all
system locales. CI and tests verify that all scripts parse cleanly and retain
their UTF-8 BOM.

## Code style

- Line length: 120 characters (see `pyproject.toml`).
- Follow the existing dark-minimalist UI conventions.
- Keep functions small and typed; the project targets Python 3.10+.

## Submitting changes

1. Fork the repository and create a feature branch.
2. Make your changes and add tests where appropriate.
3. Ensure `pytest` and `ruff` pass.
4. Open a pull request describing the change and linking any related issue.

By contributing you agree that your contributions are licensed under the
[GNU General Public License v3.0 or later (GPL-3.0-or-later)](LICENSE).
