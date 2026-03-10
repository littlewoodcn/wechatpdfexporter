# -*- mode: python ; coding: utf-8 -*-
from __future__ import annotations

import os
from pathlib import Path

from PyInstaller.utils.hooks import collect_all


ROOT_DIR = Path(globals().get("SPECPATH", Path.cwd())).resolve().parent
TARGET_ARCH = os.environ.get("PYINSTALLER_TARGET_ARCH") or None

datas = []
binaries = []
hiddenimports = []

for module_name in (
    "bs4",
    "certifi",
    "charset_normalizer",
    "lxml",
    "PIL",
    "reportlab",
    "requests",
    "urllib3",
):
    tmp_datas, tmp_binaries, tmp_hiddenimports = collect_all(module_name)
    datas += tmp_datas
    binaries += tmp_binaries
    hiddenimports += tmp_hiddenimports


a = Analysis(
    [str(ROOT_DIR / "runtime_main.py")],
    pathex=[str(ROOT_DIR)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="WeChatPdfRuntime",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=TARGET_ARCH,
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
    name="WeChatPdfRuntime",
)
