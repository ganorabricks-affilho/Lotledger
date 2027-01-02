# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for the single-file Windows app.

The local database is left out on purpose: it holds API keys and sales data.
"""

from pathlib import Path

root = Path(SPECPATH).resolve().parent

a = Analysis(
    [str(root / "windows_app.py")],
    pathex=[str(root)],
    binaries=[],
    datas=[
        (str(root / "templates"), "templates"),
        (str(root / "static"), "static"),
    ],
    hiddenimports=[
        "clr",
        # Used by the page builder loaded from the website repository.
        "argparse",
        "http.server",
    ],
    excludes=[],
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="Ganorabricks",
    icon=str(root / "static" / "ganorabricks-logo.png"),
    console=False,
    upx=False,
)
