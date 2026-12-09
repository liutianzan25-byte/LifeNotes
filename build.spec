# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller 鎵撳寘閰嶇疆锛氱敓鎴愬崟鏂囦欢 LifeNotes.exe锛堝厤 %TEMP% 瑙ｅ帇锛夈€?""

APP_NAME = "LifeNotes"

# 杩欎簺 Qt 妯″潡鏈▼搴忕敤涓嶅埌锛屾帓闄ゅ悗鍙互鏄捐憲鍑忓皬浣撶Н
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
    datas=[("assets/app.ico", "assets"), ("assets/check.png", "assets")],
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
    # 鍏抽敭锛氫笉瑕佽В鍘嬪埌 %TEMP%锛堥儴鍒嗘満鍣?瀹夊叏绛栫暐涓嬩笉鍙啓锛屼細鎶?    # "could not create temporary directory"锛夈€傝繖閲屽彧鏂板缓 LocalAppData 涓嬬殑涓€绾х洰褰曪紝
    # 鐖剁洰褰?%LOCALAPPDATA% 涓€瀹氬瓨鍦紱涓嶈鍐嶅涓€灞?LifeNotes\tmp锛孭yInstaller 鐨?    # bootloader 涓嶄細閫掑綊鍒涘缓鐖剁洰褰曪紝浼氭姤 "failed to create runtime-tmpdir path"銆?    runtime_tmpdir=r"%LOCALAPPDATA%\LifeNotes_tmp",
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon="assets/app.ico",
    version="version_info.txt",
)
