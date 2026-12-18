"""Model gerektirmeyen testler: bölütleyici, öncelik kuralları, oturum ve döküm.

Çalıştırma:  python -m pytest -q tests
Whisper yerine sahte bir model kullanılır; konuşma sesi yerine konuşmaya
benzeyen sentetik sinyal (harmonikli, genlik modülasyonlu) üretilir.
"""

from __future__ import annotations

import threading
import time
import wave
from pathlib import Path

import numpy as np

from app.asr.segmenter import SR, Segmenter, Utterance
from app.asr.transcriber import Transcriber, clean_text
from app.config import Settings
from app.session import Session


def speechlike(seconds: float, f0: float = 140.0, seed: int = 0) -> np.ndarray:
    rng = np.random.default_rng(seed)
    t = np.arange(int(seconds * SR)) / SR
    f = f0 * (1 + 0.08 * np.sin(2 * np.pi * 0.7 * t))
    phase = 2 * np.pi * np.cumsum(f) / SR
    sig = sum((1 / k) * np.sin(k * phase) for k in range(1, 25))
    env = 0.55 + 0.45 * np.sin(2 * np.pi * 4.0 * t + rng.uniform(0, 6))  # hece ritmi
    x = sig * env
    return (0.25 * x / np.max(np.abs(x))).astype(np.float32)


def silence(seconds: float) -> np.ndarray:
    return np.zeros(int(seconds * SR), np.float32)


def feed_chunked(seg: Segmenter, audio: np.ndarray, chunk_s: float = 0.05) -> None:
    n = int(chunk_s * SR)
    for i in range(0, len(audio), n):
        seg.feed(audio[i:i + n])


# ---------------------------------------------------------------------------
def test_segmenter_splits_on_silence_and_emits_partials():
    events: list[Utterance] = []
    seg = Segmenter("them", events.append, partial_interval_s=0.5)
    audio = np.concatenate([silence(0.5), speechlike(2.0), silence(1.0), speechlike(1.6, seed=1), silence(1.0)])
    feed_chunked(seg, audio)
    finals = [e for e in events if e.is_final]
    partials = [e for e in events if not e.is_final]
    assert len(finals) == 2, [(e.is_final, round(e.duration, 2)) for e in events]
    assert 1.8 <= finals[0].duration <= 2.7
    assert 1.4 <= finals[1].duration <= 2.3
    assert len(partials) >= 3
    assert finals[0].utt_id != finals[1].utt_id
    # ara istekler kendi cümlelerinin kimliğini taşır
    assert {p.utt_id for p in partials} <= {f.utt_id for f in finals}


def test_segmenter_forces_split_on_long_speech_without_gap():
    events: list[Utterance] = []
    seg = Segmenter("them", events.append, max_utterance_s=5.0, partials=False)
    feed_chunked(seg, np.concatenate([speechlike(13.0), silence(1.0)]))
    finals = [e for e in events if e.is_final]
    assert len(finals) == 3
    total = sum(e.duration for e in finals)
    assert total >= 12.5  # bölme sırasında ses kaybı yok


def test_segmenter_ignores_quiet_noise():
    events: list[Utterance] = []
    seg = Segmenter("them", events.append)
    noise = (np.random.default_rng(0).standard_normal(SR * 3) * 0.001).astype(np.float32)
    feed_chunked(seg, noise)
    seg.flush()
    assert events == []


def test_clean_text_filters_hallucinations():
    assert clean_text("Altyazı M.K.") == ""
    assert clean_text("Thanks for watching!") == ""
    assert clean_text("  Merhaba   herkese ") == "Merhaba herkese"
    assert clean_text("Thank you.") == "Thank you."
    assert clean_text("the the the the the the end") == "the end"


# ---------------------------------------------------------------------------
class SlowFakeASR:
    def __init__(self, delay=0.05):
        self.delay = delay
        self.calls: list[tuple[float, int]] = []

    def transcribe(self, audio, *, language, beam_size, initial_prompt):
        time.sleep(self.delay)
        self.calls.append((len(audio) / SR, beam_size))
        return f"{len(audio) / SR:.1f} saniyelik konuşma", "tr"


def _utt(ch, uid, secs, final):
    return Utterance(ch, uid, np.zeros(int(secs * SR), np.float32), final, time.time(), time.monotonic())


def test_transcriber_keeps_only_latest_partial_and_all_finals():
    asr = SlowFakeASR(delay=0.2)
    events = []
    tr = Transcriber(lambda: asr, events.append)
    tr.start()
    assert tr.ready.wait(5)
    tr.submit(_utt("them", 1, 1.0, False))   # hemen işlenmeye başlar
    time.sleep(0.05)
    for k in range(2, 6):                      # GPU meşgulken gelen ara istekler
        tr.submit(_utt("them", 1, 1.0 + k, False))
    tr.submit(_utt("them", 1, 6.0, True))      # kesin istek ara isteği geçersiz kılar
    tr.submit(_utt("them", 2, 2.0, True))
    deadline = time.time() + 5
    while time.time() < deadline and sum(e.is_final for e in events) < 2:
        time.sleep(0.02)
    tr.stop()
    finals = [e for e in events if e.is_final]
    partials = [e for e in events if not e.is_final]
    assert [e.utt_id for e in finals] == [1, 2]
    assert len(partials) == 1                  # eski ara istekler atıldı
    assert all(b == 5 for d, b in asr.calls if d in (6.0, 2.0))


# ---------------------------------------------------------------------------
def test_session_end_to_end_with_file(tmp_path: Path):
    wav = tmp_path / "konusma.wav"
    audio = np.concatenate([silence(0.3), speechlike(1.5), silence(0.9), speechlike(2.0, seed=3), silence(0.5)])
    with wave.open(str(wav), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(48000)  # 48 kHz stereo → 16 kHz mono dönüşümü de test edilir
        st = np.repeat(np.interp(np.arange(len(audio) * 3) / 3, np.arange(len(audio)), audio), 2)
        w.writeframes((st * 32767).astype(np.int16).tobytes())

    settings = Settings(data_dir=str(tmp_path / "data"))
    events, statuses = [], []
    done = threading.Event()

    def on_event(ev):
        events.append(ev)
        if sum(1 for e in events if e.is_final and e.text) >= 2:
            done.set()

    session = Session(settings, on_event, statuses.append, file_source=str(wav), file_speed=4.0,
                      asr_factory=lambda: SlowFakeASR(0.01))
    session.start()
    assert done.wait(10), (events, statuses)
    session.stop()

    finals = [e for e in events if e.is_final and e.text]
    assert len(finals) == 2
    assert all(e.channel == "them" for e in finals)
    assert "Listening" in statuses
    text = session.writer.path.read_text(encoding="utf-8")
    assert text.count("Them (Türkçe):") == 2      # tespit edilen dil konuşmacının yanında
    assert all(e.latency_s < 2.0 for e in finals)


class LangFakeASR:
    """Kısa seste dili yanlış (en, düşük olasılık), uzun seste doğru (tr) tespit eden sahte model."""

    def __init__(self):
        self.calls = []

    def transcribe(self, audio, *, language, beam_size, initial_prompt):
        self.calls.append((len(audio) / SR, language))
        if language:
            return f"[{language}] metin", language, 1.0
        if len(audio) / SR < 2.0:
            return "english guess", "en", 0.55
        return "türkçe metin", "tr", 0.97


def test_partial_hidden_until_language_is_confident():
    asr = LangFakeASR()
    events = []
    tr = Transcriber(lambda: asr, events.append, language="en", languages={"me": "auto"})
    tr.start()
    assert tr.ready.wait(5)
    def send(utt):
        n = len(events)
        tr.submit(utt)
        deadline = time.time() + 5
        while time.time() < deadline and len(events) == n:
            time.sleep(0.01)

    send(_utt("me", 1, 1.0, False))      # kısa ara metin, dil belirsiz → gösterilmez
    send(_utt("me", 1, 3.0, True))       # kesin metin → Türkçe
    send(_utt("me", 2, 1.0, False))      # sonraki ara metin artık 'tr' ile
    send(_utt("them", 3, 1.0, False))    # karşı taraf toplantı dili (en) ile
    tr.stop()
    by = {(e.utt_id, e.is_final): e for e in events}
    assert by[(1, False)].text == ""                       # yanlış dilde ara metin yok
    assert by[(1, True)].text == "türkçe metin" and by[(1, True)].language == "tr"
    assert by[(2, False)].text == "[tr] metin"             # öğrenilen dil kullanıldı
    assert by[(3, False)].text == "[en] metin"             # Them toplantı dilini kullanır


def test_my_language_fixed_is_used_for_me_channel():
    asr = LangFakeASR()
    events = []
    tr = Transcriber(lambda: asr, events.append, language="en", languages={"me": "tr"})
    tr.start()
    assert tr.ready.wait(5)
    tr.submit(_utt("me", 1, 1.0, False))
    deadline = time.time() + 5
    while time.time() < deadline and not events:
        time.sleep(0.02)
    tr.set_language("de", channel="me")
    assert tr.language_for("me") == "de" and tr.language_for("them") == "en"
    tr.stop()
    assert events[0].text == "[tr] metin"


def test_language_switch_shows_in_partials():
    """Konuşmacı İngilizceden Almancaya geçince ara metin eski dile zorlanmamalı."""
    class SwitchASR:
        def transcribe(self, audio, *, language, beam_size, initial_prompt):
            if language:                     # dil zorlanırsa hep o dilde "çevirir"
                return f"[{language}] forced", language, 1.0
            return ("Wir sollten das besprechen", "de", 0.95) if audio[0] > 0 else ("Hello there", "en", 0.97)

    events = []
    tr = Transcriber(lambda: SwitchASR(), events.append, language="auto")
    tr.start()
    assert tr.ready.wait(5)

    def utt(uid, de, final):
        a = np.full(int(SR * 1.0), 0.1 if de else -0.1, np.float32)
        return Utterance("them", uid, a, final, time.time(), time.monotonic())

    def send(u):
        n = len(events)
        tr.submit(u)
        end = time.time() + 5
        while time.time() < end and len(events) == n:
            time.sleep(0.01)

    send(utt(1, False, True))       # İngilizce cümle → dil 'en' öğrenildi
    send(utt(2, True, False))       # Almanca ara metin
    tr.stop()
    assert events[0].language == "en"
    assert events[1].text == "Wir sollten das besprechen" and events[1].language == "de"
