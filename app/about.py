"""Hakkında bilgileri: güncelleme kontrolü ve hata bildirimi için sistem bilgisi.

Ağ çağrısı yalnızca kullanıcı "Check for updates" düğmesine bastığında yapılır.
Sistem bilgisinde API anahtarı, dosya yolu, kullanıcı adı veya toplantı içeriği yer almaz.
"""

from __future__ import annotations

import json
import platform
import re
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Callable

from . import DISPLAY_NAME, REPO_URL, __version__

_OWNER_REPO = REPO_URL.rstrip("/").split("github.com/", 1)[1]
RELEASES_API = f"https://api.github.com/repos/{_OWNER_REPO}/releases/latest"
RELEASES_URL = f"{REPO_URL}/releases"
ISSUES_NEW_URL = f"{REPO_URL}/issues/new"
LICENSE_URL = f"{REPO_URL}/blob/main/LICENSE"
NOTICES_URL = f"{REPO_URL}/blob/main/THIRD_PARTY_NOTICES.md"
CHANGELOG_URL = f"{REPO_URL}/blob/main/CHANGELOG.md"

PRIVACY_SUMMARY = (
    "Speech recognition runs on this computer; audio never leaves it. "
    "Only caption text is sent to Claude (Anthropic) for translation and answer suggestions, "
    "using your own API key. Transcripts, context files and settings stay on this computer. "
    "Meeting Copilot has no telemetry and does not contact any other server, except GitHub "
    "when you press “Check for updates”."
)


def parse_version(text: str) -> tuple[int, ...]:
    """'v0.3.0', '0.3', '1.2.0-beta' → (0, 3, 0) gibi; sayı olmayan son ekler yok sayılır."""
    m = re.match(r"\s*[vV]?(\d+(?:\.\d+)*)", text or "")
    if not m:
        return ()
    parts = [int(p) for p in m.group(1).split(".")]
    while len(parts) < 3:
        parts.append(0)
    return tuple(parts)


def is_newer(latest: str, current: str = __version__) -> bool:
    a, b = parse_version(latest), parse_version(current)
    return bool(a) and bool(b) and a > b


@dataclass
class UpdateResult:
    ok: bool
    message: str
    newer: bool = False
    latest: str = ""
    url: str = RELEASES_URL


def _http_get_json(url: str, timeout: float = 8.0) -> dict:
    req = urllib.request.Request(url, headers={
        "Accept": "application/vnd.github+json",
        "User-Agent": f"{DISPLAY_NAME.replace(' ', '')}/{__version__}",
    })
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 (sabit https adresi)
        return json.loads(resp.read().decode("utf-8"))


def check_for_updates(fetch: Callable[[str], dict] | None = None,
                      current: str = __version__) -> UpdateResult:
    """GitHub'daki son sürümü kontrol eder. Hata fırlatmaz; sonucu açıklayan bir mesaj döndürür."""
    fetch = fetch or _http_get_json
    try:
        data = fetch(RELEASES_API)
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return UpdateResult(True, "No releases have been published yet.")
        if exc.code in (403, 429):
            return UpdateResult(False, "GitHub is limiting requests right now. Please try again later.")
        return UpdateResult(False, f"Could not check for updates (HTTP {exc.code}).")
    except (urllib.error.URLError, TimeoutError, OSError):
        return UpdateResult(False, "Could not reach GitHub. Check your internet connection.")
    except Exception as exc:  # beklenmeyen yanıt biçimi vb.
        return UpdateResult(False, f"Could not check for updates ({type(exc).__name__}).")

    if not isinstance(data, dict):
        return UpdateResult(False, "Could not read the response from GitHub.")
    tag = str(data.get("tag_name") or data.get("name") or "").strip()
    url = str(data.get("html_url") or RELEASES_URL)
    if not url.startswith(REPO_URL):
        url = RELEASES_URL
    if not parse_version(tag):
        return UpdateResult(False, "Could not read the latest version number from GitHub.")
    latest = ".".join(str(n) for n in parse_version(tag))
    if is_newer(tag, current):
        return UpdateResult(True, f"Version {latest} is available (you have {current}).",
                            newer=True, latest=latest, url=url)
    return UpdateResult(True, f"You have the latest version ({current}).", latest=latest, url=url)


def _safe(value) -> str:
    """Model adı yerine yerel bir klasör yolu girilmişse yolu gizler (kullanıcı adı içerebilir)."""
    text = str(value)
    return "custom (local path)" if ("/" in text or "\\" in text or ":" in text) else text


def system_info(settings=None, asr_info: str = "") -> str:
    """Hata bildirimine yapıştırılacak, kişisel bilgi içermeyen özet."""
    from .paths import FROZEN, pip_gpu_libraries_present
    try:
        from PySide6 import __version__ as qt_version
    except Exception:
        qt_version = "?"
    try:
        from . import gpu_setup
        gpu_libs = "pip" if pip_gpu_libraries_present() else (
            "downloaded" if gpu_setup.libraries_present() else "none")
    except Exception:
        gpu_libs = "?"
    lines = [
        f"{DISPLAY_NAME} {__version__} ({'installer' if FROZEN else 'source'})",
        f"OS: {platform.system()} {platform.release()} ({platform.version()}, {platform.machine()})",
        f"Python: {sys.version.split()[0]}  PySide6: {qt_version}",
        f"Speech recognition: {_safe(asr_info) if asr_info else 'not loaded'}",
        f"GPU libraries: {gpu_libs}",
    ]
    if settings is not None:
        lines.append(f"Models: ASR {_safe(settings.model)} / CPU {_safe(settings.cpu_model)}, device {settings.device}; "
                     f"translation {settings.translation_model} ({settings.translation_effort}), answers {settings.answer_model} ({settings.answer_effort})")
        lines.append(f"Languages: them {settings.language}, me {settings.my_language}, "
                     f"translate to {settings.translate_to}")
        lines.append(f"Demo mode: {'on' if settings.demo_mode else 'off'}; "
                     f"mic {'on' if settings.capture_mic else 'off'}, "
                     f"system audio {'on' if settings.capture_system else 'off'}")
    return "\n".join(lines)


BUG_REPORT_TEMPLATE = """**What happened?**


**What did you expect?**


**Steps to reproduce**
1.

**System information** (copied by Meeting Copilot — no API key or personal data)
```
{info}
```
"""


def bug_report_text(settings=None, asr_info: str = "") -> str:
    return BUG_REPORT_TEMPLATE.format(info=system_info(settings, asr_info))
