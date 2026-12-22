# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for the ypso-keys desktop app.

Builds a windowed one-dir application. One-dir (not one-file) is deliberate: the GUI
re-launches its own executable as the isolated Frida worker for every extraction, and
one-file would unpack the whole bundle for each worker start.
"""

from __future__ import annotations

import sys
import tomllib
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, copy_metadata

APP_NAME = "ypso-keys"
# Placeholder reverse-DNS bundle identifier for the macOS .app and future code signing.
BUNDLE_IDENTIFIER = "io.github.ypso-keys"

ROOT = Path(SPECPATH).resolve().parent  # noqa: F821 - provided by PyInstaller
APP_VERSION = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"]
PACKAGE_DIR = ROOT / "src" / "ypso_keys"

# Only QtCore, QtGui and QtWidgets are needed by the GUI. Excluding every other Qt
# binding keeps PySide6-Essentials from pulling in QML, Quick, network/TLS, SQL, etc.
NEEDED_QT_MODULES = {
    "PySide6.QtCore",
    "PySide6.QtGui",
    "PySide6.QtWidgets",
}
EXCLUDED_QT_MODULES = [
    f"PySide6.{name}"
    for name in (
        "Qt3DAnimation",
        "Qt3DCore",
        "Qt3DExtras",
        "Qt3DInput",
        "Qt3DLogic",
        "Qt3DRender",
        "QtBluetooth",
        "QtCharts",
        "QtConcurrent",
        "QtDataVisualization",
        "QtDBus",
        "QtDesigner",
        "QtGraphs",
        "QtGraphsWidgets",
        "QtHelp",
        "QtHttpServer",
        "QtLabsStyleKit",
        "QtLocation",
        "QtMultimedia",
        "QtMultimediaWidgets",
        "QtNetwork",
        "QtNetworkAuth",
        "QtNfc",
        "QtOpenGL",
        "QtOpenGLWidgets",
        "QtPdf",
        "QtPdfWidgets",
        "QtPositioning",
        "QtPrintSupport",
        "QtQml",
        "QtQmlFeatures",
        "QtQuick",
        "QtQuick3D",
        "QtQuickControls2",
        "QtQuickTest",
        "QtQuickWidgets",
        "QtRemoteObjects",
        "QtScxml",
        "QtSensors",
        "QtSerialBus",
        "QtSerialPort",
        "QtSpatialAudio",
        "QtSql",
        "QtStateMachine",
        "QtSvg",
        "QtSvgWidgets",
        "QtTest",
        "QtTextToSpeech",
        "QtUiTools",
        "QtWebChannel",
        "QtWebEngineCore",
        "QtWebEngineQuick",
        "QtWebEngineWidgets",
        "QtWebSockets",
        "QtWebView",
        "QtXml",
    )
]

# agent.js and data/ (the built-in source profile and the shared error-code list) are
# package resources; agent.js and the profile are read at runtime via importlib.resources.
# User-supplied profiles are read from their own path, not the bundle.
datas = [
    (str(PACKAGE_DIR / "agent.js"), "ypso_keys"),
    (str(PACKAGE_DIR / "data"), "ypso_keys/data"),
    *copy_metadata("ypso-keys"),
    *collect_data_files("frida"),
]

# frida's native extension is imported by frida/__init__.py; list it explicitly as a
# hidden import so it is never left behind by analysis.
hiddenimports = [
    *sorted(NEEDED_QT_MODULES),
    "frida._frida",
]

a = Analysis(
    [str(ROOT / "packaging" / "launch.py")],
    pathex=[str(ROOT / "src")],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=EXCLUDED_QT_MODULES,
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name=APP_NAME,
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    # A traceback dialog could show secrets; failures are reported by the app itself.
    disable_windowed_traceback=True,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name=APP_NAME,
)

if sys.platform == "darwin":
    app = BUNDLE(
        coll,
        name=f"{APP_NAME}.app",
        icon=None,
        bundle_identifier=BUNDLE_IDENTIFIER,
        version=APP_VERSION,
        info_plist={
            "CFBundleShortVersionString": APP_VERSION,
            "CFBundleVersion": APP_VERSION,
            "NSHighResolutionCapable": True,
        },
    )
