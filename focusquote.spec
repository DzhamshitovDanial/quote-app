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
    (str(ROOT / "LICENSE"), "."),
    (str(ROOT / "THIRD_PARTY_LICENSES.txt"), "."),
    (str(ROOT / "install_task.ps1"), "."),
    (str(ROOT / "uninstall_task.ps1"), "."),
    (str(ROOT / "create_shortcut.ps1"), "."),
]

# focusquote.settings_ui / settings_window are imported lazily inside functions,
# so make sure all focusquote submodules are discovered by PyInstaller.
hiddenimports = [
    "focusquote",
    "focusquote.paths",
    "focusquote.win_platform",
    "focusquote.ai_client",
    "focusquote.styles",
    "focusquote.ui_helpers",
    "focusquote.card_window",
    "focusquote.settings_ui",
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
    excludes=[
        "tkinter",
        "pytest",
        "PyQt6.QtWebEngineCore",
        "PyQt6.QtWebEngineWidgets",
        "PyQt6.QtNetwork",
        "PyQt6.QtQml",
        "PyQt6.QtQuick",
        "PyQt6.QtQuickWidgets",
        "PyQt6.QtSql",
        "PyQt6.QtSvg",
        "PyQt6.QtSvgWidgets",
        "PyQt6.QtPrintSupport",
        "PyQt6.QtOpenGL",
        "PyQt6.QtOpenGLWidgets",
        "PyQt6.QtMultimedia",
        "PyQt6.QtMultimediaWidgets",
        "PyQt6.QtWebSockets",
        "PyQt6.QtBluetooth",
        "PyQt6.QtNfc",
        "PyQt6.QtSensors",
        "PyQt6.QtPositioning",
        "PyQt6.QtSerialPort",
        "PyQt6.QtTest",
        "PyQt6.QtXml",
        "PyQt6.QtDBus",
        "unittest",
        "pydoc",
        "pdb",
        "doctest",
    ],
    noarchive=False,
)

# Trim unused Qt6 DLLs, plugins, and translation catalogs pulled in transitively
# by PyQt6 hooks while preserving Qt6Core/Gui/Widgets, SSL, SQLite, and needed plugins.
_EXCLUDED_BINARY_NAMES = {
    "opengl32sw.dll",
    "d3dcompiler_47.dll",
    "qt6network.dll",
    "qt6pdf.dll",
    "qt6svg.dll",
    "qt6opengl.dll",
    "qt6qml.dll",
    "qt6quick.dll",
    "qt6sql.dll",
    "qt6dbus.dll",
    "qt6printsupport.dll",
    "qt6multimedia.dll",
    "qt6virtualkeyboard.dll",
    # Unused Qt6 plugins (keep qwindows, qmodernwindowsstyle, qico, qjpeg)
    "qtuiotouchplugin.dll",
    "qsvgicon.dll",
    "qgif.dll",
    "qicns.dll",
    "qpdf.dll",
    "qsvg.dll",
    "qtga.dll",
    "qtiff.dll",
    "qwbmp.dll",
    "qwebp.dll",
    "qminimal.dll",
    "qoffscreen.dll",
    "qdirect2d.dll",
}


def _keep_binary(entry: tuple[str, str, str]) -> bool:
    dest_name = entry[0].replace("\\", "/").lower()
    basename = dest_name.rsplit("/", 1)[-1]
    if basename in _EXCLUDED_BINARY_NAMES:
        return False
    if "/qt6/plugins/" in dest_name:
        if "/plugins/platforms/" in dest_name:
            return basename == "qwindows.dll"
        if "/plugins/styles/" in dest_name:
            return basename in {"qmodernwindowsstyle.dll", "qwindowsvistastyle.dll"}
        if "/plugins/imageformats/" in dest_name:
            return basename in {"qico.dll", "qjpeg.dll", "qpng.dll"}
        return False
    return True


a.binaries = [b for b in a.binaries if _keep_binary(b)]
a.datas = [
    d
    for d in a.datas
    if "/qt6/translations/" not in d[0].replace("\\", "/").lower()
]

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
    upx=False,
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
    upx=False,
    upx_exclude=[],
    name="FocusQuote",
)
