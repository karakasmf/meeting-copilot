"""Kullanıcı ayarları.

Ayarlar kullanıcı başına bir JSON dosyasında tutulur
(Windows: %LOCALAPPDATA%\\MeetingCopilot\\settings.json). Döküm, model ve
bağlam klasörleri varsayılan olarak Belgeler\\MeetingCopilot altındadır;
ayarlardan değiştirilebilir. Böylece program dağıtıldığında her kullanıcı
kendi klasörlerini kullanır.
"""

from __future__ import annotations

import json
import logging
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

from platformdirs import user_config_dir, user_documents_dir

from . import APP_NAME

log = logging.getLogger(__name__)

CONFIG_DIR = Path(user_config_dir(APP_NAME, appauthor=False))
CONFIG_FILE = CONFIG_DIR / "settings.json"


DEFAULT_HOTKEYS = {
    "suggest": "<ctrl>+<alt>+<enter>",   # Ctrl+Alt+Space Claude masaüstü uygulamasıyla çakışır
    "ask": "<ctrl>+<alt>+k",             # Ctrl+Alt+A = AltGr+A (æ) Türkçe Q klavyede
    "pause": "<ctrl>+<alt>+p",
    "translate": "<ctrl>+<alt>+l",
    "mic": "<ctrl>+<alt>+m",
    "toggle_window": "<ctrl>+<alt>+h",
}


def _sanitize(cls, raw: dict) -> dict:
    """Bilinmeyen alanları atar; yanlış tipte değerleri dönüştürür ya da varsayılana döndürür."""
    out = {}
    defaults = cls()
    for f in fields(cls):
        if f.name not in raw:
            continue
        value, default = raw[f.name], getattr(defaults, f.name)
        try:
            if isinstance(default, bool):
                ok = isinstance(value, bool)
            elif isinstance(default, (int, float)):
                value = type(default)(value) if not isinstance(value, bool) else None
                ok = value is not None
            elif isinstance(default, str):
                ok = isinstance(value, str)
            elif isinstance(default, list):
                ok = isinstance(value, list) and len(value) == len(default) and all(
                    isinstance(v, (int, float)) and not isinstance(v, bool) for v in value)
                value = [int(v) for v in value] if ok else value
            elif isinstance(default, dict):
                ok = isinstance(value, dict) and all(isinstance(k, str) and isinstance(v, str)
                                                     for k, v in value.items())
            else:
                ok = True
        except (TypeError, ValueError):
            ok = False
        if ok:
            out[f.name] = value
        else:
            log.warning("settings.json: '%s' değeri geçersiz (%r), varsayılan kullanılıyor", f.name, raw[f.name])
    return out


# Eski sürümlerin varsayılanları; kullanıcı değiştirmediyse yeni varsayılana taşınır
_OLD_DEFAULT_HOTKEYS = {"suggest": "<ctrl>+<alt>+<space>", "ask": "<ctrl>+<alt>+a"}


def default_data_dir() -> str:
    return str(Path(user_documents_dir()) / APP_NAME)


@dataclass
class Settings:
    # --- Konuşma tanıma ---
    model: str = "large-v3-turbo"          # GPU için
    cpu_model: str = "small"               # GPU yoksa
    device: str = "auto"                   # auto | cuda | cpu
    language: str = "auto"                 # toplantının dili (Them): auto | en | tr | de ...
    my_language: str = "auto"              # kendi konuşma dilim (Me): auto | tr | en ...
    start_on_launch: bool = False         # açılınca dinlemeye başla (varsayılan: Start'a basınca)
    translate_to: str = "off"              # çeviri dili: off | en | tr | de ... (ilk kurulumda sistem diline göre önerilir)
    translation_model: str = "claude-haiku-5-5"
    translation_effort: str = "low"        # çeviri düşünme seviyesi: low (Fast) | medium (Balanced)
    translate_me: bool = False             # kendi konuşmamı da çevir
    demo_mode: bool = False                # Claude'a istek göndermeden yerleşimi göster

    # --- Cevap önerisi ---
    answer_model: str = "claude-sonnet-5-5"
    answer_effort: str = "low"             # öneri düşünme seviyesi: low (Fast) | medium (Balanced)
    answer_minutes: float = 3.0            # öneri için gönderilen döküm süresi
    # Global kısayollar (pynput biçimi). Türkçe Q klavyede AltGr = Ctrl+Alt olduğu için
    # AltGr ile işaret yazılan harfler (Q=@, E=€, T=₺ …) bilerek kullanılmadı.
    hotkeys: dict[str, str] = field(default_factory=lambda: dict(DEFAULT_HOTKEYS))
    context_folder: str = ""               # boş = <data_dir>\context
    context_profile: str = ""              # context\<profil> (+ her zaman _general)

    # --- Harcama limitleri (USD, 0 = limitsiz) ---
    monthly_limit_usd: float = 0.0
    session_limit_usd: float = 0.0
    beam_size_final: int = 5
    partials: bool = True                  # konuşma sürerken ara metin göster

    # --- Ses ---
    capture_system: bool = True            # karşı taraf (hoparlöre giden ses)
    capture_mic: bool = True               # kendi sesin
    output_device: str = ""                # boş = varsayılan hoparlör
    input_device: str = ""                 # boş = varsayılan mikrofon

    # --- Bölütleme (VAD) ---
    vad_aggressiveness: int = 2            # 0-3
    min_rms: float = 0.004                 # bunun altı sessizlik sayılır
    silence_ms: int = 600                  # cümle sonu için gereken sessizlik
    max_utterance_s: float = 12.0          # bundan uzunsa zorla böl
    partial_interval_s: float = 1.0

    # --- Klasörler ---
    data_dir: str = field(default_factory=default_data_dir)

    # --- Pencere ---
    font_size: int = 15
    opacity: float = 0.92
    geometry: list[int] = field(default_factory=lambda: [60, 60, 1120, 380])
    splitter: list[int] = field(default_factory=lambda: [640, 440])
    show_partials_in_transcript: bool = False
    hide_from_capture: bool = False        # ekran paylaşımında / ekran görüntüsünde gizle (Windows)
    first_run_done: bool = False           # ilk açılış sihirbazı tamamlandı mı

    # Türetilmiş yollar
    @property
    def transcripts_dir(self) -> Path:
        return Path(self.data_dir) / "transcripts"

    @property
    def models_dir(self) -> Path:
        return Path(self.data_dir) / "models"

    @property
    def context_dir(self) -> Path:
        return Path(self.context_folder) if self.context_folder else Path(self.data_dir) / "context"

    @property
    def usage_file(self) -> Path:
        return CONFIG_DIR / "usage.json"

    @property
    def glossary_path(self) -> Path:
        return self.context_dir / "glossary.md"

    def ensure_dirs(self) -> None:
        from .ai.context import GENERAL, migrate_general_folder
        migrate_general_folder(self.context_dir)
        for p in (self.transcripts_dir, self.models_dir, self.context_dir / GENERAL):
            p.mkdir(parents=True, exist_ok=True)
        if not self.glossary_path.exists():
            from .ai.translator import GLOSSARY_TEMPLATE
            self.glossary_path.write_text(GLOSSARY_TEMPLATE, encoding="utf-8")

    # Komut satırı parametreleri yalnızca o çalıştırma için geçerlidir; kaydedilmez.
    def apply_override(self, name: str, value) -> None:
        overrides = self.__dict__.setdefault("_overrides", {})
        if name not in overrides:
            overrides[name] = (getattr(self, name), value)  # (kayıtlı değer, geçici değer)
        setattr(self, name, value)

    # Kaydet / yükle
    @classmethod
    def load(cls) -> "Settings":
        if CONFIG_FILE.exists():
            try:
                raw = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
                obj = cls(**_sanitize(cls, raw))
                obj.hotkeys = {**DEFAULT_HOTKEYS, **(obj.hotkeys or {})}
                for action, old in _OLD_DEFAULT_HOTKEYS.items():
                    if obj.hotkeys.get(action) == old:
                        obj.hotkeys[action] = DEFAULT_HOTKEYS[action]
                return obj
            except Exception as exc:  # bozuk dosya programı durdurmasın
                log.warning("Ayar dosyası okunamadı (%s), varsayılanlar kullanılıyor", exc)
        return cls()

    def save(self) -> None:
        try:
            CONFIG_DIR.mkdir(parents=True, exist_ok=True)
            data = asdict(self)
            for name, (stored, temp) in self.__dict__.get("_overrides", {}).items():
                if data.get(name) == temp:   # kullanıcı arayüzden değiştirmediyse kayıtlı değeri koru
                    data[name] = stored
            CONFIG_FILE.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        except Exception as exc:
            log.warning("Ayarlar kaydedilemedi: %s", exc)
