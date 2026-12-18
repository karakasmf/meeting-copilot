"""CHANGELOG.md'den bir sürümün notlarını çıkarır (GitHub Release açıklaması için).

    python packaging/release_notes.py v0.4.0 > dist/RELEASE_NOTES.md

Sürüm CHANGELOG'da yoksa hata verir; böylece notu yazılmamış bir sürüm yayımlanmaz.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def section(changelog: str, version: str) -> str:
    version = version.strip().lstrip("vV")
    out: list[str] = []
    inside = False
    for line in changelog.splitlines():
        m = re.match(r"^## \[([^\]]+)\]", line)
        if m:
            if inside:
                break
            inside = m.group(1).strip() == version
            continue
        if inside:
            if re.match(r"^\[[^\]]+\]: https?://", line):   # alttaki bağlantı tanımları
                continue
            out.append(line)
    text = "\n".join(out).strip()
    if not text:
        raise SystemExit(f"CHANGELOG.md has no entry for version {version}")
    return text + "\n"


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__)
        return 2
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stdout.write(section((ROOT / "CHANGELOG.md").read_text(encoding="utf-8"), argv[1]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
