"""Bağlam dosyaları.

Klasör yapısı (varsayılan: Belgeler\\MeetingCopilot\\context):

    context\\
    ├── glossary.md        çeviri ve cevaplarda uyulacak terimler
    ├── _general\\          her zaman yüklenir (özgeçmiş, kendini tanıtma notu…)
    └── <profil>\\          ayarlardan seçilen profil (ör. client-meeting, project-x)

Desteklenen dosyalar: .md, .txt, .pdf, .docx. Alt klasörler de taranır.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger(__name__)

SUPPORTED = {".md", ".txt", ".pdf", ".docx"}
GENERAL = "_general"
OLD_GENERAL = "_genel"    # 0.4.0 ve öncesindeki adı; açılışta _general'e taşınır
MAX_CHARS = 240_000          # ~60K token; daha fazlası maliyeti ve gecikmeyi artırır
MAX_CHARS_PER_FILE = 80_000


@dataclass
class ContextFile:
    path: Path
    chars: int
    truncated: bool = False
    error: str = ""

    @property
    def tokens(self) -> int:
        return self.chars // 4


def migrate_general_folder(context_dir: Path) -> None:
    """Eski "_genel" klasörünü "_general" adıyla taşır. İkisi de varsa dosyaları tek tek taşır;
    aynı adlı bir dosya zaten varsa eskisine dokunmaz (o dosya eski klasörde kalır ve yine okunur)."""
    old, new = context_dir / OLD_GENERAL, context_dir / GENERAL
    if not old.is_dir():
        return
    try:
        if not new.exists():
            old.rename(new)
            log.info("Context folder renamed: %s -> %s", OLD_GENERAL, GENERAL)
            return
        for item in list(old.iterdir()):
            dest = new / item.name
            if dest.exists():
                log.warning("Context file kept in %s (same name exists in %s): %s", OLD_GENERAL, GENERAL, item.name)
                continue
            item.rename(dest)
        if not any(old.iterdir()):
            old.rmdir()
    except OSError as exc:   # ör. dosya Word'de açık; bir sonraki açılışta yeniden denenir
        log.warning("Could not move the %s context folder: %s", OLD_GENERAL, exc)


def general_folders(context_dir: Path) -> list[Path]:
    """Her toplantıda okunan klasörler: _general, taşınamamış dosya kaldıysa eski _genel de."""
    folders = [context_dir / GENERAL]
    if (context_dir / OLD_GENERAL).is_dir():
        folders.append(context_dir / OLD_GENERAL)
    return folders


def list_profiles(context_dir: Path) -> list[str]:
    if not context_dir.is_dir():
        return []
    return sorted(p.name for p in context_dir.iterdir() if p.is_dir() and p.name not in (GENERAL, OLD_GENERAL)
                  and not p.name.startswith("."))


def read_file(path: Path) -> str:
    ext = path.suffix.lower()
    if ext in (".md", ".txt"):
        return path.read_text(encoding="utf-8", errors="replace")
    if ext == ".pdf":
        from pypdf import PdfReader
        reader = PdfReader(str(path))
        return "\n".join((page.extract_text() or "") for page in reader.pages)
    if ext == ".docx":
        import docx
        d = docx.Document(str(path))
        parts = [p.text for p in d.paragraphs]
        for table in d.tables:
            for row in table.rows:
                parts.append(" | ".join(c.text for c in row.cells))
        return "\n".join(parts)
    raise ValueError(f"unsupported file type: {ext}")


def _files_in(folder: Path) -> list[Path]:
    if not folder.is_dir():
        return []
    return sorted(p for p in folder.rglob("*") if p.is_file() and p.suffix.lower() in SUPPORTED
                  and not p.name.startswith(("~$", ".")))


def load_context(context_dir: Path, profile: str = "") -> tuple[str, list[ContextFile]]:
    """Seçili profilin ve _general klasörünün dosyalarını tek bir metne birleştirir."""
    folders = general_folders(context_dir)
    if profile:
        folders.append(context_dir / profile)
    blocks: list[str] = []
    files: list[ContextFile] = []
    total = 0
    for folder in folders:
        for path in _files_in(folder):
            rel = path.relative_to(context_dir)
            try:
                text = read_file(path).strip()
            except Exception as exc:
                log.warning("Bağlam dosyası okunamadı %s: %s", path, exc)
                files.append(ContextFile(rel, 0, error=str(exc)[:120]))
                continue
            truncated = False
            if len(text) > MAX_CHARS_PER_FILE:
                text, truncated = text[:MAX_CHARS_PER_FILE], True
            if total + len(text) > MAX_CHARS:
                text, truncated = text[: max(0, MAX_CHARS - total)], True
            if not text:
                files.append(ContextFile(rel, 0, truncated=truncated))
                continue
            total += len(text)
            files.append(ContextFile(rel, len(text), truncated))
            blocks.append(f'<document path="{rel.as_posix()}">\n{text}\n</document>')
    return "\n\n".join(blocks), files
