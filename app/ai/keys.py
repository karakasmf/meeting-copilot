"""Claude API anahtarının saklanması.

Anahtar Windows Kimlik Bilgisi Yöneticisi'nde (keyring) tutulur; düz bir
dosyaya yazılmaz. Öncelik sırası:
1. ANTHROPIC_API_KEY ortam değişkeni (geliştirme/test için)
2. keyring
"""

from __future__ import annotations

import logging
import os

from .. import APP_NAME

log = logging.getLogger(__name__)
_SERVICE = APP_NAME
_USER = "anthropic_api_key"


def get_api_key() -> str:
    env = os.environ.get("ANTHROPIC_API_KEY", "").strip()
    if env:
        return env
    try:
        import keyring
        return (keyring.get_password(_SERVICE, _USER) or "").strip()
    except Exception as exc:
        log.warning("API anahtarı okunamadı: %s", exc)
        return ""


def set_api_key(key: str) -> bool:
    try:
        import keyring
        if key:
            keyring.set_password(_SERVICE, _USER, key.strip())
        else:
            try:
                keyring.delete_password(_SERVICE, _USER)
            except Exception:
                pass
        return True
    except Exception as exc:
        log.error("API anahtarı kaydedilemedi: %s", exc)
        return False


def mask(key: str) -> str:
    return f"{key[:10]}…{key[-4:]}" if len(key) > 16 else ("•" * len(key))


def stored_key_present() -> bool:
    """Kimlik Bilgisi Yöneticisi'nde kayıtlı bir anahtar var mı? (Ortam değişkenine bakılmaz.)"""
    try:
        import keyring
        return bool(keyring.get_password(_SERVICE, _USER))
    except Exception:
        return False
