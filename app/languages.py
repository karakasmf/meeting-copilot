"""Dil çifti seçenekleri (Whisper dil kodları ve İngilizce adları)."""

LANGUAGES = [
    ("en", "English"), ("tr", "Turkish"), ("de", "German"), ("fr", "French"), ("es", "Spanish"),
    ("it", "Italian"), ("pt", "Portuguese"), ("nl", "Dutch"), ("ru", "Russian"), ("ar", "Arabic"),
    ("zh", "Chinese"), ("ja", "Japanese"), ("ko", "Korean"),
]
SOURCE_CHOICES = [("auto", "Auto")] + LANGUAGES
TARGET_CHOICES = [("off", "No translation")] + LANGUAGES

NAMES = dict(LANGUAGES)


def name_of(code: str) -> str:
    return NAMES.get(code, code)


def system_language() -> str:
    """İşletim sisteminin arayüz dili (ör. "tr-TR"); bulunamazsa boş metin."""
    try:
        from PySide6.QtCore import QLocale
        loc = QLocale.system()
        langs = loc.uiLanguages()
        return langs[0] if langs else loc.name()
    except Exception:
        return ""


def suggested_target(locale_name: str | None = None) -> str:
    """İlk kurulumda önerilen çeviri dili: sistem dili listedeyse ve İngilizce değilse o dil,
    değilse çeviri kapalı ("off")."""
    if locale_name is None:
        locale_name = system_language()
    code = (locale_name or "").replace("_", "-").split("-")[0].lower()
    return code if code in NAMES and code != "en" else "off"


def fallback_target(locale_name: str | None = None) -> str:
    """Çeviri kapalıyken açılırsa kullanılacak dil: sistem dili, o da yoksa İngilizce."""
    t = suggested_target(locale_name)
    return t if t != "off" else "en"


# Dillerin kendi dillerindeki adları (konuşmacı etiketinde gösterilir: "Them (Deutsch)")
NATIVE_NAMES = {
    "en": "English", "tr": "Türkçe", "de": "Deutsch", "fr": "Français", "es": "Español",
    "it": "Italiano", "pt": "Português", "nl": "Nederlands", "ru": "Русский", "ar": "العربية",
    "zh": "中文", "ja": "日本語", "ko": "한국어", "pl": "Polski", "uk": "Українська", "el": "Ελληνικά",
    "sv": "Svenska", "da": "Dansk", "no": "Norsk", "fi": "Suomi", "cs": "Čeština", "hu": "Magyar",
    "ro": "Română", "bg": "Български", "fa": "فارسی", "he": "עברית", "hi": "हिन्दी", "az": "Azərbaycanca",
    "ku": "Kurdî", "ka": "ქართული", "id": "Bahasa Indonesia", "vi": "Tiếng Việt",
}


def native_name(code: str) -> str:
    return NATIVE_NAMES.get(code, code.upper()) if code else ""
