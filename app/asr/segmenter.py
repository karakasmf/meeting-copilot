"""Konuşma bölütleyici.

Gelen sesi 30 ms'lik çerçevelere böler, WebRTC VAD + enerji eşiği ile
konuşma/sessizlik kararı verir ve şu olayları üretir:

* ara (partial) istek — konuşma sürerken her ``partial_interval_s`` saniyede bir,
  o ana kadarki cümlenin tamamı;
* kesin (final) istek — konuşan ``silence_ms`` kadar susunca ya da cümle
  ``max_utterance_s`` saniyeyi aşınca.
"""

from __future__ import annotations

import itertools
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Callable

import numpy as np

try:
    import webrtcvad  # webrtcvad-wheels paketi
except ImportError:  # pragma: no cover
    webrtcvad = None

SR = 16000
FRAME_MS = 30
FRAME = SR * FRAME_MS // 1000  # 480 örnek

_utt_ids = itertools.count(1)


@dataclass
class Utterance:
    channel: str            # "them" | "me"
    utt_id: int
    audio: np.ndarray       # 16 kHz mono float32
    is_final: bool
    wall_start: float       # time.time() — dökümdeki saat için
    t_speech_end: float     # time.monotonic() — son konuşma çerçevesinin geldiği an
    t_emit: float = field(default_factory=time.monotonic)

    @property
    def duration(self) -> float:
        return len(self.audio) / SR


class Segmenter:
    def __init__(
        self,
        channel: str,
        on_utterance: Callable[[Utterance], None],
        *,
        aggressiveness: int = 2,
        min_rms: float = 0.004,
        silence_ms: int = 600,
        max_utterance_s: float = 12.0,
        partial_interval_s: float = 1.0,
        partials: bool = True,
        start_frames: int = 3,
        preroll_ms: int = 300,
        min_utterance_ms: int = 300,
    ):
        self.channel = channel
        self.on_utterance = on_utterance
        self.vad = webrtcvad.Vad(aggressiveness) if webrtcvad else None
        self.min_rms = min_rms
        self.silence_frames = max(1, silence_ms // FRAME_MS)
        self.max_frames = int(max_utterance_s * 1000 / FRAME_MS)
        self.partial_frames = max(1, int(partial_interval_s * 1000 / FRAME_MS))
        self.partials = partials
        self.start_frames = start_frames
        self.min_frames = max(1, min_utterance_ms // FRAME_MS)
        self.enabled = True

        self._pending = np.zeros(0, dtype=np.float32)
        self._preroll: deque[np.ndarray] = deque(maxlen=max(1, preroll_ms // FRAME_MS))
        self._reset()

    # ------------------------------------------------------------------
    def _reset(self) -> None:
        self._in_speech = False
        self._frames: list[np.ndarray] = []
        self._voiced_run = 0
        self._silence_run = 0
        self._voiced_total = 0
        self._since_partial = 0
        self._utt_id = 0
        self._wall_start = 0.0
        self._t_speech_end = 0.0

    def _is_speech(self, frame: np.ndarray) -> bool:
        rms = float(np.sqrt(np.mean(frame * frame)))
        if rms < self.min_rms:
            return False
        if self.vad is None:
            return True
        pcm = (np.clip(frame, -1, 1) * 32767).astype(np.int16).tobytes()
        return self.vad.is_speech(pcm, SR)

    def _emit(self, final: bool) -> None:
        frames = self._frames
        if final and self._silence_run:
            # Sondaki sessizliğin çoğunu at, ~150 ms bırak
            keep = len(frames) - max(0, self._silence_run - 5)
            frames = frames[:keep]
        audio = np.concatenate(frames) if frames else np.zeros(0, np.float32)
        self.on_utterance(Utterance(
            channel=self.channel, utt_id=self._utt_id, audio=audio, is_final=final,
            wall_start=self._wall_start, t_speech_end=self._t_speech_end,
        ))

    def _finish(self) -> None:
        if self._voiced_total >= self.min_frames:
            self._emit(final=True)
        elif self.partials and self._utt_id:
            # Çok kısa bir ses (öksürük, tık) — ekrandaki ara satırı temizlemek için boş kesin olay
            self.on_utterance(Utterance(self.channel, self._utt_id, np.zeros(0, np.float32), True,
                                        self._wall_start, self._t_speech_end))
        self._reset()

    # ------------------------------------------------------------------
    def feed(self, samples: np.ndarray) -> None:
        if not self.enabled:
            return
        self._pending = np.concatenate([self._pending, samples.astype(np.float32, copy=False)])
        n_full = len(self._pending) // FRAME
        if n_full == 0:
            return
        frames = self._pending[: n_full * FRAME].reshape(n_full, FRAME)
        self._pending = self._pending[n_full * FRAME:]
        now = time.monotonic()
        for frame in frames:
            self._process(frame.copy(), now)

    def _begin(self, now: float, frames: list[np.ndarray], voiced: int) -> None:
        self._in_speech = True
        self._utt_id = next(_utt_ids)
        self._wall_start = time.time() - len(frames) * FRAME_MS / 1000
        self._frames = frames
        self._voiced_total = voiced
        self._voiced_run = 0
        self._silence_run = 0
        self._since_partial = 0
        self._t_speech_end = now

    def _process(self, frame: np.ndarray, now: float) -> None:
        speech = self._is_speech(frame)
        if not self._in_speech:
            self._preroll.append(frame)
            self._voiced_run = self._voiced_run + 1 if speech else 0
            if self._voiced_run >= self.start_frames:
                self._begin(now, list(self._preroll), self._voiced_run)
                self._preroll.clear()
            return

        self._frames.append(frame)
        self._since_partial += 1
        if speech:
            self._silence_run = 0
            self._voiced_total += 1
            self._t_speech_end = now
        else:
            self._silence_run += 1

        if self._silence_run >= self.silence_frames:
            self._finish()
        elif len(self._frames) >= self.max_frames:
            # Uzun konuşma: kes ve boşluk bırakmadan yeni cümleye geç
            self._finish()
            self._begin(now, [], 0)
        elif self.partials and self._since_partial >= self.partial_frames and self._silence_run == 0:
            self._since_partial = 0
            self._emit(final=False)

    def flush(self) -> None:
        """Kalan konuşmayı kesin olarak gönder (durdururken)."""
        if self._in_speech:
            self._finish()

    def set_enabled(self, on: bool) -> None:
        if not on:
            self.flush()
            self._pending = np.zeros(0, dtype=np.float32)
            self._preroll.clear()
        self.enabled = on
