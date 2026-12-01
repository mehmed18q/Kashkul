# Build with scripts/build_linux.py, which prepares build/licenses and the build record.
from pathlib import Path

root = Path(SPECPATH).parent
a = Analysis(
    [str(root / "main.py")],
    pathex=[str(root)],
    datas=[
        (str(root / "kashkul" / "web"), "kashkul/web"),
        (str(root / "build" / "licenses"), "licenses"),
        (str(root / "build" / "build-platform.json"), "."),
    ],
    # Imported lazily (interface processes, the keyring), so name them explicitly.
    hiddenimports=[
        "PySide6.QtWebChannel",
        "PySide6.QtWebEngineWidgets",
        "PySide6.QtNetwork",
        "secretstorage",
        "jeepney",
        "kashkul.ui.picker",
        "kashkul.ui.window",
    ],
    excludes=["tkinter", "unittest", "PySide6.QtQml", "PySide6.QtQuick", "PySide6.QtPdf"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Kashkul",
    debug=False,
    strip=False,
    upx=False,
    console=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name="Kashkul", strip=False, upx=False)
