"""Paketli (Setup.exe ile kurulmuş) ve geliştirme modunda dosya yolları."""

from __future__ import annotations

import sys
from pathlib import Path

from platformdirs import user_data_dir

from . import APP_NAME

FROZEN = bool(getattr(sys, "frozen", False))


def resource_path(*parts: str) -> Path:
    """Program içindeki bir dosya (simge vb.). PyInstaller'da _MEIPASS altındadır."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    return base.joinpath("app", *parts)


def local_data_dir() -> Path:
    """Büyük, yeniden indirilebilir dosyalar için (GPU kütüphaneleri): %LOCALAPPDATA%\\MeetingCopilot."""
    return Path(user_data_dir(APP_NAME, appauthor=False, roaming=False))


def cuda_dir() -> Path:
    """Uygulama içinden indirilen cuBLAS / cuDNN DLL'leri."""
    return local_data_dir() / "cuda"


def restart_command() -> tuple[str, list[str]]:
    """Programı yeniden başlatmak için (program, argümanlar)."""
    if FROZEN:
        return sys.executable, []
    exe = sys.executable
    if exe.lower().endswith("python.exe"):
        pyw = exe[:-10] + "pythonw.exe"
        if Path(pyw).exists():
            exe = pyw
    return exe, ["-m", "app"]


def pip_gpu_libraries_present() -> bool:
    import importlib.util
    try:
        return (importlib.util.find_spec("nvidia.cublas") is not None
                and importlib.util.find_spec("nvidia.cudnn") is not None)
    except (ImportError, ValueError):
        return False


def doc_path(name: str) -> Path | None:
    """README, LICENSE gibi belge dosyaları: kurulum klasöründe (Setup.exe) ya da depo kökünde."""
    candidates = []
    if FROZEN:
        candidates.append(Path(sys.executable).resolve().parent)
    candidates.append(Path(__file__).resolve().parent.parent)
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.append(Path(meipass))
    for base in candidates:
        p = base / name
        if p.is_file():
            return p
    return None
