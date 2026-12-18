"""Toplantı dökümünü Markdown dosyasına yazar (her satır anında diske)."""

from __future__ import annotations

import threading
from datetime import datetime
from pathlib import Path

SPEAKERS = {"them": "Them", "me": "Me"}


class TranscriptWriter:
    def __init__(self, folder: Path, source_desc: str = ""):
        folder.mkdir(parents=True, exist_ok=True)
        start = datetime.now()
        self.path = folder / f"meeting_{start:%Y-%m-%d_%H-%M-%S}.md"
        self._lock = threading.Lock()
        self.has_content = False
        with self.path.open("w", encoding="utf-8") as f:
            f.write(f"# Meeting transcript — {start:%Y-%m-%d %H:%M}\n\n")
            if source_desc:
                f.write(f"_Source: {source_desc}_\n\n")

    def add_translation(self, text: str, target: str) -> None:
        """Çeviri, ait olduğu cümlenin hemen altına gelmeyebilir (paralel istekler);
        bu yüzden alıntı biçiminde ve dil koduyla eklenir."""
        if not text:
            return
        with self._lock, self.path.open("a", encoding="utf-8") as f:
            f.write(f"> _{target}:_ {text}\n\n")

    def add(self, channel: str, text: str, wall_start: float, language: str = "") -> None:
        if not text:
            return
        from .languages import native_name
        t = datetime.fromtimestamp(wall_start).strftime("%H:%M:%S")
        speaker = SPEAKERS.get(channel, channel)
        if language:
            speaker += f" ({native_name(language)})"
        line = f"**[{t}] {speaker}:** {text}\n\n"
        self.has_content = True
        with self._lock, self.path.open("a", encoding="utf-8") as f:
            f.write(line)
