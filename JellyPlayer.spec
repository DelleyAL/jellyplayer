# PyInstaller build, one-folder: dist\JellyPlayer\JellyPlayer.exe
# Build with scripts\build.ps1 (or: .venv\Scripts\pyinstaller --noconfirm JellyPlayer.spec)
from pathlib import Path

root = Path(SPECPATH)

a = Analysis(
    [str(root / "jellyplayer" / "__main__.py")],
    pathex=[str(root)],
    binaries=[
        (str(root / "vendor" / "libmpv-2.dll"), "vendor"),
        (str(root / "vendor" / "yt-dlp.exe"), "vendor"),  # trailers (YouTube)
    ],
    datas=[(str(root / "assets" / "jellyplayer.ico"), "assets")],
    hiddenimports=[],
    excludes=["tkinter", "pytest", "respx", "_pytest", "ruff"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="JellyPlayer",
    icon=str(root / "assets" / "jellyplayer.ico"),
    console=False,
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name="JellyPlayer", upx=False)
