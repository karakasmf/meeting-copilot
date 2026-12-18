"""NVIDIA kütüphanelerinin (cuBLAS, cuDNN) DLL klasörlerini arama yoluna ekler.
ctranslate2 import edilmeden ÖNCE çağrılmalı.

İki kaynak:
1. Geliştirme kurulumu: pip ile kurulan nvidia-cublas-cu12 / nvidia-cudnn-cu12 paketleri.
2. Setup.exe kurulumu: Ayarlar → GPU bölümünden indirilen DLL'ler
   (%LOCALAPPDATA%\\MeetingCopilot\\cuda). Lisans ve boyut nedeniyle kurulum paketine konmaz.

Böylece kullanıcının ayrıca CUDA Toolkit kurmasına gerek kalmaz; güncel bir NVIDIA sürücüsü yeterlidir.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path


def _add(path: Path, added: list[str]) -> None:
    try:
        os.add_dll_directory(str(path))
        os.environ["PATH"] = str(path) + os.pathsep + os.environ.get("PATH", "")
        added.append(str(path))
    except (OSError, AttributeError):
        pass


def add_nvidia_dll_dirs() -> list[str]:
    if sys.platform != "win32":
        return []
    added: list[str] = []
    try:
        import nvidia  # type: ignore  # nvidia-cublas-cu12 / nvidia-cudnn-cu12 paketleri
        for base in getattr(nvidia, "__path__", []):
            for sub in Path(base).iterdir():
                if (sub / "bin").is_dir():
                    _add(sub / "bin", added)
    except ImportError:
        pass
    from .paths import cuda_dir
    if cuda_dir().is_dir() and any(cuda_dir().glob("*.dll")):
        _add(cuda_dir(), added)
    return added
