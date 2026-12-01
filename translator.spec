# PyInstaller spec: one-folder, windowed app. Build with build.ps1.
from PyInstaller.utils.hooks import collect_data_files, collect_submodules

datas = collect_data_files("pykakasi") + [("translator/assets/translator.ico", "translator/assets")]
hiddenimports = collect_submodules("winrt")

a = Analysis(
    ["launcher.py"],
    pathex=["."],
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=["pytest"],
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Translator",
    console=False,
    icon="translator/assets/translator.ico",
)
coll = COLLECT(exe, a.binaries, a.datas, name="Translator")
