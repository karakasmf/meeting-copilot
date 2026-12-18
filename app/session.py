"""Oturum: ses kaynakları → bölütleyiciler → transkripsiyon → olaylar.

Arayüzden bağımsızdır; arayüz yalnızca ``on_event`` ve ``on_status``
geri çağırmalarını dinler. Böylece aynı çekirdek testlerde ve ileride
başka arayüzlerde de kullanılabilir.
"""

from __future__ import annotations

import logging
import time
from collections import deque
from typing import Callable

from .ai.claude import CostTracker, UsageLedger, make_client
from .ai.assistant import AnswerAssistant
from .ai.keys import get_api_key
from .ai.translator import TranslationEvent, Translator
from .asr.segmenter import Segmenter, Utterance
from .asr.transcriber import ASRModel, TranscriptEvent, Transcriber, WhisperASR
from .audio.capture import AudioSource, FileSource, MicSource, SystemAudioSource
from .config import Settings
from .transcript import SPEAKERS, TranscriptWriter

log = logging.getLogger(__name__)


class Session:
    def __init__(
        self,
        settings: Settings,
        on_event: Callable[[TranscriptEvent], None],
        on_status: Callable[[str], None],
        *,
        file_source: str | None = None,
        file_speed: float = 1.0,
        asr_factory: Callable[[], ASRModel] | None = None,
        api_key: str | None = None,
        client_factory: Callable[[], object] | None = None,
    ):
        self.s = settings
        self.demo = False
        self._on_event = on_event
        self.on_status = on_status
        self.sources: dict[str, AudioSource] = {}
        self.segmenters: dict[str, Segmenter] = {}

        self._file_args = (file_source, file_speed)
        if file_source:
            self.sources["them"] = FileSource(file_source, speed=file_speed)
        else:
            if settings.capture_system:
                self.sources["them"] = SystemAudioSource(settings.output_device)
            if settings.capture_mic:
                self.sources["me"] = MicSource(settings.input_device)

        self._file_mode = bool(file_source)
        self._started = False       # ses kaynakları çalışıyor mu (Start / Stop)
        self._prepared = False      # konuşma tanıma modeli yüklendi mi
        for ch in self.sources:
            self.segmenters[ch] = self._make_segmenter(ch)

        if asr_factory is None:
            settings.ensure_dirs()

            def asr_factory():
                return WhisperASR(settings.model, settings.cpu_model, settings.device,
                                  str(settings.models_dir), status=on_status)

        self.transcriber = Transcriber(
            asr_factory, self._handle_event, language=settings.language,
            beam_size_final=settings.beam_size_final, status=on_status,
            languages={"me": settings.my_language},
        )
        self.writer: TranscriptWriter | None = None

        # --- Çeviri ---
        self.ledger = UsageLedger(settings.usage_file)
        self.cost = CostTracker(self.ledger)
        self.api_key = get_api_key() if api_key is None else api_key
        if client_factory is None:
            if settings.demo_mode:
                from .ai.demo import DemoClient
                client_factory, self.demo = DemoClient, True
            else:
                client_factory = self._default_client_factory()
        self.translator = Translator(
            client_factory, self._handle_translation, on_status, self.cost,
            target=settings.translate_to, model=settings.translation_model,
            effort=settings.translation_effort, glossary_path=settings.glossary_path, guard=self.budget_block,
        )
        self.translations: dict[int, str] = {}

        # --- Cevap önerisi ---
        self.history: deque[tuple[float, str, str]] = deque(maxlen=400)
        self.assistant = AnswerAssistant(
            client_factory, self.cost, self._on_event,
            model=settings.answer_model, context_dir=settings.context_dir,
            profile=settings.context_profile, glossary=self.translator.glossary,
            native=settings.translate_to, effort=settings.answer_effort,
            meeting_language=settings.language,
        )

    def _make_segmenter(self, ch: str) -> Segmenter:
        s = self.s
        return Segmenter(
            ch, self._on_utterance,
            aggressiveness=s.vad_aggressiveness, min_rms=s.min_rms, silence_ms=s.silence_ms,
            max_utterance_s=s.max_utterance_s, partial_interval_s=s.partial_interval_s, partials=s.partials,
        )

    @property
    def can_use_mic(self) -> bool:
        return not self._file_mode

    # ------------------------------------------------------------------
    @property
    def asr_info(self) -> str:
        asr = self.transcriber.asr
        if isinstance(asr, WhisperASR):
            return f"{asr.model_name} · {asr.device.upper()}"
        return ""

    @property
    def listening(self) -> bool:
        return self._started

    def prepare(self) -> None:
        """Konuşma tanıma modelini arka planda yükler; ses dinlenmez (Start'a basınca hazır olsun)."""
        if not self._prepared:
            self._prepared = True
            self.transcriber.start()

    def start(self) -> bool:
        """Dinlemeye başla (Start). Durdurulduktan sonra tekrar çağrılabilir."""
        if self._started:
            return True
        self.prepare()
        if self.writer is None or self.writer.has_content:   # her toplantı kendi dökümüne
            desc = ", ".join(src.name for src in self.sources.values())
            self.writer = TranscriptWriter(self.s.transcripts_dir, desc)
            log.info("Transcript: %s", self.writer.path)
        self._started = True
        for ch in list(self.sources):
            self._start_source(ch)
        return bool(self.sources)

    def stop_listening(self) -> None:
        """Dinlemeyi durdur (Stop): hoparlör ve mikrofon bırakılır, son cümle dökümde kalır, model yüklü kalır."""
        if not self._started:
            return
        self._started = False
        for ch in list(self.sources):
            try:
                self.sources[ch].stop()
            except Exception:
                log.exception("Kaynak durdurulamadı")
            self.segmenters[ch].flush()
            self.sources[ch] = self._new_source(ch)    # ses akışları yeniden başlatılamaz; yenisi hazır beklesin

    def _new_source(self, ch: str) -> AudioSource:
        file_source, file_speed = self._file_args
        if ch == "them":
            return FileSource(file_source, speed=file_speed) if file_source else SystemAudioSource(self.s.output_device)
        return MicSource(self.s.input_device)

    def _start_source(self, ch: str) -> bool:
        src = self.sources[ch]
        try:
            src.start(self.segmenters[ch].feed)
            return True
        except Exception as exc:
            log.exception("Ses kaynağı başlatılamadı")
            self.on_status(f"Error: {src.name} could not start — {exc}")
            del self.sources[ch]
            self.segmenters.pop(ch, None)
            return False

    def _default_client_factory(self):
        key = self.api_key
        return lambda: make_client(key)

    @property
    def has_api_key(self) -> bool:
        return self.demo or bool(self.api_key)

    def set_api_key(self, key: str) -> None:
        self.api_key = key
        if not self.demo:
            self.translator.reset(self._default_client_factory())
            self.assistant.reset(self._default_client_factory())

    def set_demo(self, on: bool) -> None:
        """Demo modu: Claude'a istek gönderilmez, çeviri/öneri yerine örnek metin gösterilir."""
        self.s.demo_mode = on
        if on == self.demo:
            return
        self.demo = on
        if on:
            from .ai.demo import DemoClient
            factory = DemoClient
        else:
            factory = self._default_client_factory()
        self.translator.reset(factory)
        self.assistant.reset(factory)

    def set_answer_model(self, model: str) -> None:
        self.s.answer_model = model
        self.assistant.model = model

    def set_answer_effort(self, effort: str) -> None:
        self.s.answer_effort = effort
        self.assistant.effort = effort

    def set_context(self, folder: str, profile: str) -> None:
        self.s.context_folder = folder
        self.s.context_profile = profile
        self.translator.glossary_path = self.s.glossary_path
        self.assistant.context_dir = self.s.context_dir
        self.assistant.profile = profile

    def recent_transcript(self) -> list[tuple[str, str]]:
        cutoff = time.monotonic() - self.s.answer_minutes * 60
        lines = [(spk, txt) for t, spk, txt in self.history if t >= cutoff]
        if len(lines) < 6:  # sessiz geçen dakikalarda da biraz bağlam olsun
            lines = [(spk, txt) for _, spk, txt in list(self.history)[-6:]]
        return lines

    def budget_block(self) -> str | None:
        """Harcama limiti dolduysa sebebini döndürür, yoksa None."""
        m, s = self.s.monthly_limit_usd, self.s.session_limit_usd
        if m > 0 and self.ledger.this_month >= m:
            return f"monthly spending limit ${m:.2f} reached (change it in ⚙)"
        if s > 0 and self.cost.total >= s:
            return f"per-meeting spending limit ${s:.2f} reached (change it in ⚙)"
        return None

    def budget_ratio(self) -> float:
        """Limitlere ne kadar yaklaşıldığı (0–1+). Limit yoksa 0."""
        ratios = []
        if self.s.monthly_limit_usd > 0:
            ratios.append(self.ledger.this_month / self.s.monthly_limit_usd)
        if self.s.session_limit_usd > 0:
            ratios.append(self.cost.total / self.s.session_limit_usd)
        return max(ratios, default=0.0)

    def suggest(self, question: str = "") -> int | None:
        if not self.has_api_key:
            self.on_status("Error: add your Claude API key in Settings (⚙) to get suggestions")
            return None
        blocked = self.budget_block()
        if blocked:
            self.on_status(f"Warning: suggestions paused — {blocked}")
            return None
        return self.assistant.request(self.recent_transcript(), question)

    def set_translation_effort(self, effort: str) -> None:
        self.s.translation_effort = effort
        self.translator.effort = effort

    def set_translation_model(self, model: str) -> None:
        self.s.translation_model = model
        self.translator.model = model

    def set_translate_to(self, target: str) -> None:
        self.s.translate_to = target
        self.translator.set_target(target)
        self.assistant.native = target

    def stop(self) -> None:
        """Programdan çıkarken: her şeyi kapatır."""
        if self._started:
            for src in self.sources.values():
                try:
                    src.stop()
                except Exception:
                    log.exception("Kaynak durdurulamadı")
            for seg in self.segmenters.values():
                seg.flush()
        self._started = False
        self.transcriber.stop(drain_s=2.0)   # son söylenen cümle de dökümde kalsın
        self.translator.shutdown()
        self.ledger.save()

    def set_language(self, language: str) -> None:
        """Toplantının dili (Them)."""
        self.s.language = language
        self.transcriber.set_language(language, channel="them")
        self.assistant.meeting_language = language

    def set_my_language(self, language: str) -> None:
        """Kendi konuşma dilim (Me)."""
        self.s.my_language = language
        self.transcriber.set_language(language, channel="me")

    def set_devices(self, output_device: str, input_device: str) -> None:
        """Hoparlör / mikrofon seçimini çalışırken değiştir (boş = Windows varsayılanı)."""
        changed = []
        if output_device != self.s.output_device:
            self.s.output_device = output_device
            changed.append("them")
        if input_device != self.s.input_device:
            self.s.input_device = input_device
            changed.append("me")
        if self._file_mode:
            return
        for ch in changed:
            src = self.sources.get(ch)
            if src is None:
                continue
            try:
                src.stop()
            except Exception:
                log.exception("Kaynak durdurulamadı")
            self.segmenters[ch].flush()
            self.sources[ch] = (SystemAudioSource(output_device) if ch == "them" else MicSource(input_device))
            if self._started:
                self._start_source(ch)

    def set_channel_enabled(self, channel: str, on: bool) -> bool:
        """Kanalı aç/kapa. Mikrofon hiç başlatılmadıysa açılırken başlatılır."""
        if channel == "me" and on and "me" not in self.sources and self.can_use_mic:
            self.sources["me"] = MicSource(self.s.input_device)
            self.segmenters["me"] = self._make_segmenter("me")
            if self._started and not self._start_source("me"):
                return False
            log.info("Mikrofon açıldı: %s", self.sources["me"].description)
        seg = self.segmenters.get(channel)
        if seg:
            seg.set_enabled(on)
        return channel in self.sources

    # ------------------------------------------------------------------
    def _on_utterance(self, utt: Utterance) -> None:
        self.transcriber.submit(utt)

    def _handle_event(self, ev: TranscriptEvent) -> None:
        if ev.is_final and self.writer:
            self.writer.add(ev.channel, ev.text, ev.wall_start, ev.language)
        self._on_event(ev)
        if ev.is_final and ev.text:
            speaker = SPEAKERS.get(ev.channel, ev.channel)
            if self.has_api_key and (ev.channel == "them" or self.s.translate_me):
                self.translator.submit(ev.channel, ev.utt_id, ev.text, ev.language, speaker)
            self.translator.add_context(speaker, ev.text)
            self.history.append((time.monotonic(), speaker, ev.text))

    def _handle_translation(self, tev: TranslationEvent) -> None:
        self.translations[tev.utt_id] = tev.text
        if self.writer:
            self.writer.add_translation(tev.text, tev.target)
        self._on_event(tev)
