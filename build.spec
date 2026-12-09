# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller 打包配置：生成单文件 LifeNotes.exe（免 %TEMP% 解压）。"""

APP_NAME = "LifeNotes"

# 这些 Qt 模块本程序用不到，排除后可以显著减小体积
EXCLUDES = [
    "tkinter",
    "unittest",
    "pydoc_data",
    "PySide6.QtQml",
    "PySide6.QtQuick",
    "PySide6.QtQuickControls2",
    "PySide6.QtQuickWidgets",
    "PySide6.QtQuickTest",
    "PySide6.QtSql",
    "PySide6.QtTest",
    "PySide6.QtDesigner",
    "PySide6.QtHelp",
    "PySide6.QtUiTools",
    "PySide6.QtOpenGL",
    "PySide6.QtOpenGLWidgets",
    "PySide6.Qt3DCore",
    "PySide6.QtMultimedia",
    "PySide6.QtWebSockets",
    "PySide6.QtWebChannel",
    "PySide6.QtPositioning",
    "PySide6.QtLocation",
    "PySide6.QtSerialPort",
    "PySide6.QtBluetooth",
    "PySide6.QtCharts",
    "PySide6.QtDataVisualization",
    "PySide6.QtRemoteObjects",
    "PySide6.QtScxml",
    "PySide6.QtSensors",
    "PySide6.QtTextToSpeech",
    "PySide6.QtNfc",
]

a = Analysis(
    ["main.py"],
    pathex=["."],
    binaries=[],
    datas=[("assets/app.ico", "assets")],
    hiddenimports=["selftest"],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=EXCLUDES,
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name=APP_NAME,
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    # 关键：不要解压到 %TEMP%（部分机器/安全策略下不可写，会报
    # "could not create temporary directory"）。这里只新建 LocalAppData 下的一级目录，
    # 父目录 %LOCALAPPDATA% 一定存在；不要再套一层 LifeNotes\tmp，PyInstaller 的
    # bootloader 不会递归创建父目录，会报 "failed to create runtime-tmpdir path"。
    runtime_tmpdir=r"%LOCALAPPDATA%\LifeNotes_tmp",
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon="assets/app.ico",
    version="version_info.txt",
)
