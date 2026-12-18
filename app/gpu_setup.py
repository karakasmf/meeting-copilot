"""GPU kütüphanelerini (cuBLAS, cuDNN) uygulama içinden indirme.

Setup.exe ile kurulan sürümde Python/pip yoktur. NVIDIA kütüphaneleri lisans ve
boyut (~1 GB) nedeniyle kurulum paketine konmaz; kullanıcı Ayarlar → GPU
bölümünden tek tıkla indirir. Dosyalar NVIDIA'nın PyPI'daki resmi paketlerinden
alınır ve yalnızca DLL'ler %LOCALAPPDATA%\\MeetingCopilot\\cuda klasörüne çıkarılır.
"""

from __future__ import annotations

import json
import logging
import shutil
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path
from typing import Callable

from .paths import cuda_dir

log = logging.getLogger(__name__)

PACKAGES = [
    # (PyPI paketi, sürüm ön eki — ctranslate2 4.x: CUDA 12 + cuDNN 9)
    ("nvidia-cublas-cu12", "12."),
    ("nvidia-cudnn-cu12", "9."),
]
PLATFORM_TAG = "win_amd64"

Progress = Callable[[str, float], None]   # (mesaj, 0..1)


def libraries_present() -> bool:
    d = cuda_dir()
    return d.is_dir() and any(d.glob("cublas64_*.dll")) and any(d.glob("cudnn*64_*.dll"))


def cuda_device_count() -> int:
    try:
        import ctranslate2
        return ctranslate2.get_cuda_device_count()
    except Exception:
        return 0


def _wheel_url(package: str, prefix: str, fetch=urllib.request.urlopen) -> tuple[str, int, str]:
    with fetch(f"https://pypi.org/pypi/{package}/json", timeout=30) as r:
        data = json.load(r)
    versions = [v for v in data["releases"] if v.startswith(prefix) and data["releases"][v]]

    def key(v):
        return tuple(int(p) if p.isdigit() else 0 for p in v.split("."))

    for version in sorted(versions, key=key, reverse=True):
        for f in data["releases"][version]:
            if f["filename"].endswith(".whl") and PLATFORM_TAG in f["filename"] and not f.get("yanked"):
                return f["url"], int(f.get("size") or 0), version
    raise RuntimeError(f"No Windows package found for {package} {prefix}x")


def download_libraries(progress: Progress = lambda m, p: None, fetch=urllib.request.urlopen,
                       target: Path | None = None) -> Path:
    """cuBLAS ve cuDNN DLL'lerini indirir. İptal/hata durumunda yarım dosya bırakmaz."""
    target = target or cuda_dir()
    staging = Path(tempfile.mkdtemp(prefix="mc-cuda-"))
    try:
        plans = [(pkg, *_wheel_url(pkg, prefix, fetch)) for pkg, prefix in PACKAGES]
        total = sum(size for _, _, size, _ in plans) or 1
        done = 0
        for pkg, url, _size, version in plans:
            wheel = staging / f"{pkg}.whl"
            progress(f"Downloading {pkg} {version}…", done / total)
            with fetch(url, timeout=60) as r, wheel.open("wb") as out:
                while True:
                    chunk = r.read(1 << 20)
                    if not chunk:
                        break
                    out.write(chunk)
                    done += len(chunk)
                    progress(f"Downloading {pkg} {version}… {done / 1e6:.0f} / {total / 1e6:.0f} MB",
                             min(done / total, 0.99))
            progress(f"Extracting {pkg}…", min(done / total, 0.99))
            with zipfile.ZipFile(wheel) as z:
                for name in z.namelist():
                    if name.lower().endswith(".dll") and "/bin/" in name:
                        dest = staging / "dlls" / Path(name).name
                        dest.parent.mkdir(parents=True, exist_ok=True)
                        with z.open(name) as src, dest.open("wb") as out:
                            shutil.copyfileobj(src, out)
            wheel.unlink()
        dlls = list((staging / "dlls").glob("*.dll"))
        if not dlls:
            raise RuntimeError("Downloaded packages contained no DLLs")
        target.mkdir(parents=True, exist_ok=True)
        for f in dlls:
            shutil.move(str(f), str(target / f.name))
        progress("GPU libraries installed. Restart Meeting Copilot to use the GPU.", 1.0)
        log.info("GPU kütüphaneleri kuruldu: %s (%d DLL)", target, len(dlls))
        return target
    finally:
        shutil.rmtree(staging, ignore_errors=True)


def gpu_supported_platform() -> bool:
    return sys.platform == "win32"
