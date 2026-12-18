"""Whisper transkripsiyon işçisi.

Tek bir iş parçacığı GPU'yu sırayla kullanır. Öncelik kuralları:

1. Kesin (final) istekler sırayla, hiçbiri atlanmadan işlenir.
2. Ara (partial) isteklerde her kanal için yalnızca EN SON istek tutulur;
   GPU yetişemezse eskiler atılır, böylece altyazı geride kalmaz.
"""

from __future__ import annotations

import logging
import re
import sys
import threading
import time
from collections import deque
from dataclasses import dataclass
from typing import Callable, Protocol

import numpy as np

from .segmenter import Utterance

log = logging.getLogger(__name__)

# Whisper'ın sessizlik/gürültüde uydurduğu bilinen kalıplar
HALLUCINATIONS = [
    r"altyaz[ıi]\s*m\.?\s*k\.?",
    r"abone olmay[ıi] unutmay[ıi]n",
    r"izledi[gğ]iniz i[cç]in te[sş]ekk[uü]r",
    r"thanks? (you )?for watching",
    r"please subscribe",
    r"subtitles by",
    r"amara\.org",
    r"^\W*you\W*$",
]
_HALLU_RE = re.compile("|".join(HALLUCINATIONS), re.IGNORECASE)


@dataclass
class TranscriptEvent:
    channel: str
    utt_id: int
    text: str
    is_final: bool
    language: str
    wall_start: float
    proc_s: float       # modelin bu isteği işleme süresi
    latency_s: float    # konuşmanın bittiği andan metnin hazır olduğu ana


class ASRModel(Protocol):
    def transcribe(self, audio: np.ndarray, *, language: str | None, beam_size: int,
                   initial_prompt: str | None) -> tuple:
        """(metin, dil) ya da (metin, dil, dil_olasılığı) döndürür."""
        ...


# Dil otomatik tespit edilirken, kısa ara metin bu olasılığın altındaysa gösterilmez
# (ilk 1-2 saniyede Whisper dili çoğu zaman İngilizce sanır).
PARTIAL_LANG_CONFIDENCE = 0.85


# Yaklaşık indirme boyutları (MB) — ilerleme göstermek için
MODEL_SIZES_MB = {"large-v3-turbo": 1620, "turbo": 1620, "large-v3": 3100, "medium": 1530, "small": 490,
                  "base": 150, "tiny": 80}


def _folder_mb(path: str) -> float:
    from pathlib import Path
    total = 0
    for f in Path(path).rglob("*"):
        try:
            if f.is_file():
                total += f.stat().st_size
        except OSError:
            pass
    return total / 1e6


def _report_download(models_dir: str, name: str, status, stop: threading.Event) -> None:
    """Model indirilirken klasör büyüklüğünü izleyip durum satırına ilerleme yazar."""
    start = _folder_mb(models_dir)
    expected = MODEL_SIZES_MB.get(name)
    while not stop.wait(1.5):
        got = max(0.0, _folder_mb(models_dir) - start)
        if expected:
            pct = min(99, int(100 * got / expected))
            status(f"Downloading model: {name} — {got:.0f} / ~{expected} MB ({pct}%), first run only…")
        else:
            status(f"Downloading model: {name} — {got:.0f} MB, first run only…")


CUDA_DLLS = ("cublas64_12.dll", "cudnn64_9.dll")


def cuda_libraries_loadable() -> bool:
    """Windows'ta cuBLAS ve cuDNN DLL'leri yüklenebiliyor mu? (Diğer sistemlerde CUDA'ya güvenilir.)"""
    if sys.platform != "win32":
        return True
    import ctypes
    for name in CUDA_DLLS:
        try:
            ctypes.WinDLL(name)
        except OSError:
            log.info("GPU kütüphanesi bulunamadı: %s", name)
            return False
    return True


class WhisperASR:
    """faster-whisper sarmalayıcısı. GPU başarısız olursa CPU'ya düşer."""

    def __init__(self, model: str, cpu_model: str, device: str, models_dir: str,
                 status: Callable[[str], None] = lambda s: None):
        from faster_whisper import WhisperModel

        self.device = "cpu"
        self.model_name = cpu_model
        tried: list[str] = []

        def load(name: str, dev: str, ctype: str):
            try:  # önce diskteki kopya
                status(f"Loading model: {name} ({dev})…")
                return WhisperModel(name, device=dev, compute_type=ctype, download_root=models_dir,
                                    local_files_only=True)
            except Exception as exc:
                if "cuda" in str(exc).lower() or "cudnn" in str(exc).lower() or "cublas" in str(exc).lower():
                    raise
            status(f"Downloading model: {name} — first run only, may take a few minutes…")
            stop = threading.Event()
            threading.Thread(target=_report_download, args=(models_dir, name, status, stop), daemon=True).start()
            try:
                return WhisperModel(name, device=dev, compute_type=ctype, download_root=models_dir)
            finally:
                stop.set()

        self.model = None
        gpu_found = False
        if device in ("auto", "cuda"):
            try:
                import ctranslate2
                gpu_found = ctranslate2.get_cuda_device_count() > 0
                if not gpu_found:
                    tried.append("no CUDA device found")
                elif not cuda_libraries_loadable():
                    # NVIDIA kartı var ama cuBLAS/cuDNN yok (Setup.exe bunları içermez). Büyük GPU modelini
                    # boşuna indirip sonra hata vermek yerine doğrudan CPU ile başla.
                    tried.append("NVIDIA GPU libraries are not installed")
                else:
                    self.model = load(model, "cuda", "float16")
                    self.device, self.model_name = "cuda", model
                    # Isınma GPU'da: DLL'ler ancak ilk çalıştırmada yüklenir; hata olursa CPU'ya düş.
                    status("Warming up model…")
                    self._warm_up()
            except Exception as exc:
                tried.append(f"GPU error: {exc}")
                log.exception("GPU ile model yüklenemedi, CPU kullanılacak")
                self.model, self.device, self.model_name = None, "cpu", cpu_model
        if self.model is None:
            if gpu_found or device == "cuda":
                status("Warning: captions run on the CPU (" + "; ".join(tried) + "). For faster, more "
                       "accurate captions, download the GPU libraries in ⚙ Settings → GPU acceleration.")
            self.model = load(cpu_model, "cpu", "int8")
            status("Warming up model…")
            self._warm_up()
        self.notes = tried

    def _warm_up(self) -> None:
        """CUDA çekirdeklerini ve kütüphaneleri önceden yükle, ilk cümle gecikmesin."""
        self.transcribe(np.zeros(16000, np.float32), language="en", beam_size=1, initial_prompt=None)

    def transcribe(self, audio, *, language, beam_size, initial_prompt):
        segments, info = self.model.transcribe(
            audio,
            language=language,
            beam_size=beam_size,
            condition_on_previous_text=False,
            initial_prompt=initial_prompt,
            without_timestamps=True,
            vad_filter=False,
            temperature=0.0 if beam_size == 1 else (0.0, 0.2, 0.4),
        )
        parts = []
        for seg in segments:
            if seg.no_speech_prob > 0.6 and seg.avg_logprob < -1.0:
                continue
            parts.append(seg.text.strip())
        return " ".join(p for p in parts if p), info.language, float(getattr(info, "language_probability", 1.0) or 0.0)


class Transcriber:
    def __init__(self, asr_factory: Callable[[], ASRModel], on_event: Callable[[TranscriptEvent], None],
                 *, language: str = "auto", beam_size_final: int = 5,
                 status: Callable[[str], None] = lambda s: None,
                 languages: dict[str, str] | None = None):
        self.asr_factory = asr_factory
        self.on_event = on_event
        self.language = None if language == "auto" else language   # "them" (toplantı) dili
        # Kanal başına dil (ör. {"me": "tr"}); verilmeyen kanal toplantı dilini kullanır
        self.channel_languages: dict[str, str | None] = {
            ch: (None if lang == "auto" else lang) for ch, lang in (languages or {}).items()}
        self.beam_size_final = beam_size_final
        self.status = status
        self.asr: ASRModel | None = None
        self.ready = threading.Event()
        self.error: str | None = None

        self._finals: deque[Utterance] = deque()
        self._partials: dict[str, Utterance] = {}
        self._cv = threading.Condition()
        self._stop = False
        self._last_lang: dict[str, str] = {}
        self._last_text: dict[str, str] = {}
        self._finished_ids: set[int] = set()
        self._busy = False
        self._thread = threading.Thread(target=self._run, daemon=True, name="transcriber")

    def start(self) -> None:
        self._thread.start()

    def set_language(self, language: str, channel: str | None = None) -> None:
        """Dili çalışırken değiştir ("auto" = otomatik tespit). channel=None → toplantı dili."""
        value = None if language == "auto" else language
        if channel is None or channel == "them":
            self.language = value
            self._last_lang.pop("them", None)
            if channel is None:
                self._last_lang.clear()
        else:
            self.channel_languages[channel] = value
            self._last_lang.pop(channel, None)

    def language_for(self, channel: str) -> str | None:
        if channel in self.channel_languages:
            return self.channel_languages[channel]
        return self.language

    def stop(self, drain_s: float = 0.0) -> None:
        """Durdur. drain_s > 0 ise önce bekleyen kesin cümlelerin işlenmesini bu kadar bekler."""
        if drain_s > 0 and self.asr is not None and self._thread.is_alive():
            end = time.monotonic() + drain_s
            while time.monotonic() < end:
                with self._cv:
                    self._partials.clear()
                    if not self._finals and not self._busy:
                        break
                time.sleep(0.05)
        with self._cv:
            self._stop = True
            self._cv.notify_all()

    def submit(self, utt: Utterance) -> None:
        if self.error:
            return  # model yüklenemedi; kuyruğu boşuna büyütme
        with self._cv:
            if utt.is_final:
                self._finals.append(utt)
                p = self._partials.get(utt.channel)
                if p is not None and p.utt_id == utt.utt_id:
                    del self._partials[utt.channel]
            else:
                self._partials[utt.channel] = utt
            self._cv.notify()

    def pending(self) -> int:
        with self._cv:
            return len(self._finals) + len(self._partials)

    # ------------------------------------------------------------------
    def _next(self) -> Utterance | None:
        with self._cv:
            while not self._stop and not self._finals and not self._partials:
                self._cv.wait()
            if self._stop:
                return None
            if self._finals:
                self._busy = True
                return self._finals.popleft()
            # En eski ara istek önce (kanallar arası adalet)
            ch = min(self._partials, key=lambda c: self._partials[c].t_emit)
            return self._partials.pop(ch)

    def _run(self) -> None:
        try:
            self.asr = self.asr_factory()
        except Exception as exc:
            log.exception("Model yüklenemedi")
            self.error = str(exc)
            self.status(f"Error: model could not be loaded — {exc}")
            self.ready.set()
            return
        self.ready.set()
        self.status("Listening")

        while True:
            utt = self._next()
            if utt is None:
                return
            if not utt.is_final and utt.utt_id in self._finished_ids:
                continue  # bu cümlenin kesini zaten işlendi
            self._busy = True
            try:
                self._handle(utt)
            except Exception:
                log.exception("Transkripsiyon hatası")
            finally:
                self._busy = False

    def _handle(self, utt: Utterance) -> None:
        fixed = self.language_for(utt.channel)
        text, lang = "", self._last_lang.get(utt.channel, fixed or "")
        t0 = time.monotonic()
        if len(utt.audio) >= 16000 * 0.3:
            # Auto modunda ara metinde de dil her seferinde tespit edilir; böylece konuşmacı
            # başka bir dile geçince (ör. İngilizce → Almanca) ara metin eski dile zorlanmaz.
            language = fixed
            prompt = self._last_text.get(utt.channel) if utt.is_final else None
            result = self.asr.transcribe(
                utt.audio,
                language=language,
                beam_size=self.beam_size_final if utt.is_final else 1,
                initial_prompt=prompt[-200:] if prompt else None,
            )
            text, lang = result[0], result[1]
            prob = result[2] if len(result) > 2 else 1.0
            known = self._last_lang.get(utt.channel)
            if not utt.is_final and language is None and prob < PARTIAL_LANG_CONFIDENCE and lang != known:
                if known:
                    # Tespit belirsiz: bilinen son dilde göster (dil değişimi güvenle tespit edilince geçilir)
                    result = self.asr.transcribe(utt.audio, language=known, beam_size=1, initial_prompt=None)
                    text, lang = result[0], known
                else:
                    text = ""  # henüz hiçbir dil bilinmiyor: yanlış dilde ara metin gösterme
            text = clean_text(text)
        t1 = time.monotonic()
        if utt.is_final:
            self._finished_ids.add(utt.utt_id)
            if len(self._finished_ids) > 1000:
                self._finished_ids = set(sorted(self._finished_ids)[-200:])
            if text:
                self._last_text[utt.channel] = text
                if lang:
                    self._last_lang[utt.channel] = lang
        self.on_event(TranscriptEvent(
            channel=utt.channel, utt_id=utt.utt_id, text=text, is_final=utt.is_final,
            language=lang or "", wall_start=utt.wall_start, proc_s=t1 - t0,
            latency_s=t1 - utt.t_speech_end,
        ))


def clean_text(text: str) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    if not text or _HALLU_RE.search(text):
        return ""
    # Aynı kelimenin anlamsız tekrarı (ör. "the the the the the")
    if re.search(r"\b(\w+)(\s+\1\b){4,}", text, re.IGNORECASE):
        text = re.sub(r"\b(\w+)(\s+\1\b){4,}", r"\1", text, flags=re.IGNORECASE)
    return text
