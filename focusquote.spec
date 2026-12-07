# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller build spec for FocusQuote.

Build a single-folder, windowed (no console) Windows executable that bundles
the local quotes database, the app icon and the PowerShell helper scripts.

Usage:
    pyinstaller focusquote.spec --noconfirm
"""

from pathlib import Path

ROOT = Path(SPECPATH).resolve()

# Data files bundled next to the executable.
datas = [
    (str(ROOT / "quotes.json"), "."),
    (str(ROOT / "assets" / "icon.ico"), "assets"),
    (str(ROOT / ".env.example"), "."),
    (str(ROOT / "install_task.ps1"), "."),
    (str(ROOT / "uninstall_task.ps1"), "."),
    (str(ROOT / "create_shortcut.ps1"), "."),
]

# settings_window is imported lazily inside functions, so make sure it is
# discovered by the analysis phase without pulling unused Qt submodules.
hiddenimports = [
    "settings_window",
    "i18n",
    "quote_store",
    "text_utils",
    "PyQt6.QtCore",
    "PyQt6.QtGui",
    "PyQt6.QtWidgets",
    "PyQt6.sip",
]

a = Analysis(
    ["focus_popup.py"],
    pathex=[str(ROOT)],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "pytest", "PyQt6.QtWebEngineCore", "PyQt6.QtWebEngineWidgets"],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="FocusQuote",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(ROOT / "assets" / "icon.ico"),
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name="FocusQuote",
)
