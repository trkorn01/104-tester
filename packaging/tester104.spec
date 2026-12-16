# PyInstaller tanımı: python -m PyInstaller packaging/tester104.spec --noconfirm
# Çıktı: dist/104Tester/104Tester.exe (tek klasör; kurulum programı bu klasörü paketler)
import re
from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules
from PyInstaller.utils.win32.versioninfo import (FixedFileInfo, StringFileInfo, StringStruct,
                                                 StringTable, VarFileInfo, VarStruct, VSVersionInfo)

ROOT = Path(SPECPATH).parent
VERSION = re.search(r'__version__ = "([^"]+)"', (ROOT / "tester104" / "__init__.py").read_text(encoding="utf-8")).group(1)
nums = tuple(int(x) for x in (VERSION.split(".") + ["0", "0", "0"])[:4])

version_info = VSVersionInfo(
    ffi=FixedFileInfo(filevers=nums, prodvers=nums),
    kids=[
        StringFileInfo([StringTable("041F04B0", [
            StringStruct("CompanyName", "104 Tester"),
            StringStruct("FileDescription", "104 Tester - IEC 60870-5-104 test aracı"),
            StringStruct("FileVersion", VERSION),
            StringStruct("InternalName", "104Tester"),
            StringStruct("OriginalFilename", "104Tester.exe"),
            StringStruct("ProductName", "104 Tester"),
            StringStruct("ProductVersion", VERSION),
            StringStruct("LegalCopyright", "MIT Lisansı"),
        ])]),
        VarFileInfo([VarStruct("Translation", [0x041F, 1200])]),
    ],
)

a = Analysis(
    [str(ROOT / "packaging" / "launcher.py")],
    pathex=[str(ROOT)],
    datas=[
        (str(ROOT / "tester104" / "web" / "static"), "tester104/web/static"),
        (str(ROOT / "tester104" / "assets"), "tester104/assets"),
    ],
    hiddenimports=collect_submodules("uvicorn") + ["pystray._win32"],
    excludes=["tkinter", "pytest", "IPython", "numpy"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="104Tester",
    icon=str(ROOT / "packaging" / "icon.ico"),
    version=version_info,
    console=False,
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name="104Tester", upx=False)
