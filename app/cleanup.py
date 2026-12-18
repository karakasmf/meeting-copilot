"""Kaldırma sırasında kişisel verileri isteğe bağlı silme.

Kaldırıcı (Setup.exe ile kurulan sürüm) programı ``--uninstall-dialog`` ile çalıştırır;
kullanıcı silinecekleri onay kutularıyla seçer. Varsayılan olarak hiçbir şey silinmez.

Yalnızca Meeting Copilot'un kendi oluşturduğu klasör ve dosyalar silinir. Kullanıcının
Ayarlar'dan seçtiği özel bir bağlam klasörü asla silinmez.
"""

from __future__ import annotations

import logging
import shutil
from dataclasses import dataclass, field
from pathlib import Path

log = logging.getLogger(__name__)


@dataclass
class CleanupItem:
    key: str
    label: str
    paths: list[Path] = field(default_factory=list)
    note: str = ""
    available: bool = True        # silinecek bir şey var mı
    size: int = 0                 # bayt
    files: int = 0
    is_api_key: bool = False

    @property
    def summary(self) -> str:
        if self.is_api_key:
            return "stored" if self.available else "not stored"
        if not self.available:
            return "nothing to delete"
        parts = [human_size(self.size)]
        if self.files:
            parts.insert(0, f"{self.files} file{'s' if self.files != 1 else ''}")
        return ", ".join(parts)


def human_size(n: int) -> str:
    size = float(n)
    for unit in ("bytes", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{int(size)} {unit}" if unit == "bytes" else f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} GB"


def _measure(paths: list[Path]) -> tuple[int, int]:
    total = count = 0
    for p in paths:
        try:
            if p.is_file():
                total += p.stat().st_size
                count += 1
            elif p.is_dir():
                for f in p.rglob("*"):
                    if f.is_file():
                        try:
                            total += f.stat().st_size
                            count += 1
                        except OSError:
                            pass
        except OSError:
            pass
    return total, count


def collect_items(settings, key_present: bool | None = None) -> list[CleanupItem]:
    from .config import CONFIG_FILE
    from .paths import cuda_dir
    if key_present is None:
        from .ai.keys import stored_key_present
        key_present = stored_key_present()

    data = Path(settings.data_dir)
    items = [
        CleanupItem("transcripts", "Meeting transcripts", [settings.transcripts_dir]),
        CleanupItem("context", "Context files and glossary", [data / "context"]),
        CleanupItem("models", "Downloaded speech models", [settings.models_dir],
                    note="Downloaded again automatically if you reinstall."),
        CleanupItem("gpu", "GPU libraries", [cuda_dir()],
                    note="Downloaded again from Settings if you reinstall."),
        CleanupItem("settings", "Settings, spending history and logs",
                    [CONFIG_FILE, settings.usage_file, data / "logs"]),
        CleanupItem("api_key", "Claude API key", note="Stored in Windows Credential Manager.",
                    is_api_key=True, available=bool(key_present)),
    ]
    if settings.context_folder:
        items[1].note = (f"Only the default folder is deleted. Your own context folder ({settings.context_folder}) "
                         "is never deleted.")
    for it in items:
        if it.is_api_key:
            continue
        it.size, it.files = _measure(it.paths)
        it.available = any(p.exists() for p in it.paths)
        if it.key in ("models", "gpu"):
            it.files = 0          # yüzlerce iç dosya sayısı kullanıcıya bir şey anlatmaz
    return items


def _remove_path(p: Path) -> None:
    if p.is_dir() and not p.is_symlink():
        shutil.rmtree(p)
    elif p.exists() or p.is_symlink():
        p.unlink()


def remove_items(items: list[CleanupItem], selected: set[str], settings) -> list[str]:
    """Seçilenleri siler; silinemeyenleri (açık dosya vb.) açıklamalarla döndürür."""
    from .config import CONFIG_DIR
    from .paths import cuda_dir, local_data_dir
    errors: list[str] = []
    for it in items:
        if it.key not in selected or not it.available:
            continue
        if it.is_api_key:
            from .ai.keys import set_api_key
            if not set_api_key(""):
                errors.append(f"{it.label}: could not be removed")
            continue
        for p in it.paths:
            try:
                _remove_path(p)
                log.info("Silindi: %s", p)
            except OSError as exc:
                errors.append(f"{it.label}: {p} ({exc.strerror or exc})")
    # Boş kalan üst klasörleri kaldır (içinde başka bir şey varsa dokunulmaz)
    for parent in (Path(settings.data_dir), cuda_dir().parent, CONFIG_DIR, local_data_dir()):
        try:
            parent.rmdir()
        except OSError:
            pass
    return errors
