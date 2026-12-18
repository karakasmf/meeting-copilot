# -*- mode: python ; coding: utf-8 -*-
# PyInstaller tanımı:  pyinstaller packaging/meeting_copilot.spec --noconfirm
#
# Klasörlü (onedir) paket: Qt (LGPL) kütüphaneleri ayrı dosyalar olarak kalır ve
# kullanıcı tarafından değiştirilebilir. NVIDIA kütüphaneleri pakete KONMAZ
# (lisans + ~1 GB); uygulama içinden indirilir (Ayarlar → GPU).

import os
import sys
from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, collect_submodules

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))
sys.path.insert(0, ROOT)
from app import __version__  # noqa: E402

datas = [(os.path.join(ROOT, "app", "assets"), os.path.join("app", "assets"))]
datas += collect_data_files("faster_whisper")
binaries = collect_dynamic_libs("ctranslate2")
hiddenimports = collect_submodules("faster_whisper") + [
    "keyring.backends.Windows",
    "win32ctypes.core",
    "pynput.keyboard._win32",
    "pynput.mouse._win32",
    "PySide6.QtNetwork",
    "PySide6.QtSvg",
]
if sys.platform == "win32":
    binaries += collect_dynamic_libs("pyaudiowpatch")
    hiddenimports += ["pyaudiowpatch"]

a = Analysis(
    [os.path.join(SPECPATH, "launcher.py")],
    pathex=[ROOT],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=["nvidia", "onnxruntime", "tkinter", "matplotlib", "pytest", "IPython", "torch", "pandas", "PIL"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="MeetingCopilot",
    icon=os.path.join(ROOT, "app", "assets", "icon.ico"),
    console=False,
    disable_windowed_traceback=False,
)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="MeetingCopilot")
