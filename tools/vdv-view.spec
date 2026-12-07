# PyInstaller-Bauanleitung für VDV-View (Ordner-Variante, ohne Konsolenfenster).
# Bauen:  uv run pyinstaller --noconfirm --clean tools/vdv-view.spec
# Ergebnis: dist/VDV-View/VDV-View.exe (Windows) bzw. dist/VDV-View/VDV-View (Linux)
from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules

wurzel = Path(SPECPATH).parent
paket = wurzel / "src" / "vdv_view"

a = Analysis(
    [str(wurzel / "tools" / "exe_start.py")],
    pathex=[str(wurzel / "src")],
    datas=[
        (str(paket / "vorlagen"), "vdv_view/vorlagen"),
        (str(paket / "statisch"), "vdv_view/statisch"),
    ],
    hiddenimports=collect_submodules("uvicorn") + ["vdv_view.quellen"],
    excludes=["tkinter", "pytest", "mypy", "ruff", "playwright"],
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="VDV-View",
    console=False,  # eigenes Fenster, keine schwarze Konsole
    upx=False,      # UPX-gepackte Dateien lösen öfter Virenscanner aus
)
coll = COLLECT(exe, a.binaries, a.datas, name="VDV-View", upx=False)
