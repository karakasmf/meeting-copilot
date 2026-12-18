"""Ses kaynakları.

Her kaynak sesi 16 kHz, mono, float32 parçalar hâlinde bir geri çağırma
fonksiyonuna verir:

* ``SystemAudioSource`` — hoparlöre/kulaklığa giden ses (WASAPI loopback).
  Zoom, Teams, Meet, tarayıcı... hangi uygulama olursa olsun karşı tarafı duyar.
* ``MicSource`` — mikrofon (kendi sesin).
* ``FileSource`` — test için bir ses dosyasını gerçek zamanlı hızda çalar.

WASAPI loopback, hiçbir şey çalmıyorken veri göndermez. Bölütleyicinin
"konuşma bitti" diyebilmesi için bu boşluklar sıfırlarla doldurulur
(bkz. ``_GapFiller``).
"""

from __future__ import annotations

import logging
import queue
import subprocess
import sys
import threading
import time
import wave
from math import gcd
from pathlib import Path
from typing import Callable

import numpy as np
from scipy.signal import resample_poly

log = logging.getLogger(__name__)

TARGET_SR = 16000
Callback = Callable[[np.ndarray], None]


def to_mono_16k(data: np.ndarray, sr: int, channels: int) -> np.ndarray:
    """int16 ya da float dizisini 16 kHz mono float32'ye çevirir."""
    if data.dtype == np.int16:
        x = data.astype(np.float32) / 32768.0
    else:
        x = data.astype(np.float32, copy=False)
    if channels > 1:
        x = x.reshape(-1, channels).mean(axis=1)
    if sr != TARGET_SR:
        g = gcd(sr, TARGET_SR)
        x = resample_poly(x, TARGET_SR // g, sr // g).astype(np.float32)
    return x


class _GapFiller:
    """Kuyruktan gelen parçaları iletir; uzun süre veri gelmezse sessizlik üretir."""

    def __init__(self, callback: Callback, gap_s: float = 0.1):
        self.callback = callback
        self.gap_s = gap_s
        self.q: queue.Queue[np.ndarray] = queue.Queue()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def push(self, chunk: np.ndarray) -> None:
        self.q.put(chunk)

    def _run(self) -> None:
        last = time.monotonic()
        while not self._stop.is_set():
            try:
                chunk = self.q.get(timeout=self.gap_s / 2)
                self.callback(chunk)
                last = time.monotonic()
            except queue.Empty:
                now = time.monotonic()
                if now - last >= self.gap_s:
                    n = int((now - last) * TARGET_SR)
                    self.callback(np.zeros(n, dtype=np.float32))
                    last = now


class AudioSource:
    name = "kaynak"

    def start(self, callback: Callback) -> None:  # pragma: no cover - arayüz
        raise NotImplementedError

    def stop(self) -> None:  # pragma: no cover - arayüz
        raise NotImplementedError

    @property
    def description(self) -> str:
        return self.name


# ---------------------------------------------------------------------------
# Windows WASAPI kaynakları
# ---------------------------------------------------------------------------

def _pyaudio():
    if sys.platform != "win32":
        raise RuntimeError("System audio and microphone capture are currently supported on Windows only.")
    import pyaudiowpatch as pyaudio  # type: ignore
    return pyaudio


class _WasapiSource(AudioSource):
    """WASAPI kaynağı. Belirli bir aygıt seçilmemişse Windows'un varsayılan aygıtını izler;
    toplantı sırasında varsayılan aygıt değişirse (ör. Bluetooth kulaklık bağlandı) yeni aygıta geçer."""

    watch_interval_s = 4.0

    def __init__(self, device_name: str = ""):
        self.device_name = device_name
        self._pa = None
        self._stream = None
        self._filler: _GapFiller | None = None
        self._info: dict | None = None
        self._lock = threading.Lock()
        self._watch_stop = threading.Event()
        self._watcher: threading.Thread | None = None
        self._current_default = ""

    def _find_device(self, pa_mod, pa) -> dict:  # pragma: no cover - Windows
        raise NotImplementedError

    def _default_name(self, pa_mod, pa) -> str:  # pragma: no cover - Windows
        raise NotImplementedError

    def start(self, callback: Callback) -> None:  # pragma: no cover - Windows
        self._filler = _GapFiller(callback)
        self._filler.start()
        self._open()
        if not self.device_name:
            self._watch_stop.clear()
            self._watcher = threading.Thread(target=self._watch, daemon=True, name=f"watch-{self.name}")
            self._watcher.start()

    def _open(self) -> None:  # pragma: no cover - Windows
        pyaudio = _pyaudio()
        with self._lock:
            self._pa = pyaudio.PyAudio()
            info = self._find_device(pyaudio, self._pa)
            try:
                self._current_default = self._default_name(pyaudio, self._pa)
            except Exception:
                self._current_default = ""
            self._info = info
            channels = int(info["maxInputChannels"]) or 1
            sr = int(info["defaultSampleRate"])
            filler = self._filler

            def cb(in_data, frame_count, time_info, status):
                try:
                    arr = np.frombuffer(in_data, dtype=np.int16)
                    filler.push(to_mono_16k(arr, sr, channels))
                except Exception:  # ses iş parçacığı asla çökmesin
                    log.exception("Ses dönüştürme hatası")
                return (None, pyaudio.paContinue)

            self._stream = self._pa.open(
                format=pyaudio.paInt16,
                channels=channels,
                rate=sr,
                input=True,
                input_device_index=int(info["index"]),
                frames_per_buffer=int(sr * 0.05),
                stream_callback=cb,
            )
            self._stream.start_stream()
        log.info("%s başladı: %s (%d Hz, %d kanal)", self.name, info["name"], sr, channels)

    def _close(self) -> None:  # pragma: no cover - Windows
        with self._lock:
            try:
                if self._stream:
                    self._stream.stop_stream()
                    self._stream.close()
            except Exception:
                log.exception("Ses akışı kapatılamadı")
            finally:
                try:
                    if self._pa:
                        self._pa.terminate()
                except Exception:
                    pass
                self._stream = self._pa = None

    def _watch(self) -> None:  # pragma: no cover - Windows
        """Varsayılan aygıt değişti mi? PortAudio aygıt listesini yalnızca başlarken okuduğu için
        kontrol için kısa ömürlü ayrı bir örnek açılır."""
        pyaudio = _pyaudio()
        while not self._watch_stop.wait(self.watch_interval_s):
            try:
                probe = pyaudio.PyAudio()
                try:
                    name = self._default_name(pyaudio, probe)
                finally:
                    probe.terminate()
            except Exception:
                continue
            if name and self._current_default and name != self._current_default:
                log.info("%s: varsayılan aygıt değişti (%s → %s), yeniden bağlanılıyor",
                         self.name, self._current_default, name)
                self._close()
                try:
                    self._open()
                except Exception:
                    log.exception("Yeni aygıta bağlanılamadı; tekrar denenecek")
                    self._current_default = ""   # bir sonraki turda yeniden dene

    def stop(self) -> None:  # pragma: no cover - Windows
        self._watch_stop.set()
        if self._filler:
            self._filler.stop()
        self._close()
        self._filler = None

    @property
    def description(self) -> str:
        return self._info["name"] if self._info else self.name


class SystemAudioSource(_WasapiSource):
    """Hoparlöre giden ses (karşı taraf)."""

    name = "System audio"

    def _default_name(self, pyaudio, pa) -> str:  # pragma: no cover - Windows
        wasapi = pa.get_host_api_info_by_type(pyaudio.paWASAPI)
        return pa.get_device_info_by_index(wasapi["defaultOutputDevice"])["name"]

    def _find_device(self, pyaudio, pa) -> dict:  # pragma: no cover - Windows
        loopbacks = list(pa.get_loopback_device_info_generator())
        if not loopbacks:
            raise RuntimeError("No WASAPI loopback device found.")
        if self.device_name:
            for d in loopbacks:
                if self.device_name.lower() in d["name"].lower():
                    return d
            log.warning("'%s' bulunamadı, varsayılan hoparlör kullanılıyor", self.device_name)
        wasapi = pa.get_host_api_info_by_type(pyaudio.paWASAPI)
        default_out = pa.get_device_info_by_index(wasapi["defaultOutputDevice"])
        for d in loopbacks:
            if default_out["name"] in d["name"]:
                return d
        return loopbacks[0]


class MicSource(_WasapiSource):
    """Mikrofon (kendi sesin)."""

    name = "Microphone"

    def _default_name(self, pyaudio, pa) -> str:  # pragma: no cover - Windows
        wasapi = pa.get_host_api_info_by_type(pyaudio.paWASAPI)
        return pa.get_device_info_by_index(wasapi["defaultInputDevice"])["name"]

    def _find_device(self, pyaudio, pa) -> dict:  # pragma: no cover - Windows
        wasapi = pa.get_host_api_info_by_type(pyaudio.paWASAPI)
        if self.device_name:
            for i in range(pa.get_device_count()):
                d = pa.get_device_info_by_index(i)
                if (d["hostApi"] == wasapi["index"] and d["maxInputChannels"] > 0
                        and not d.get("isLoopbackDevice") and self.device_name.lower() in d["name"].lower()):
                    return d
            log.warning("'%s' bulunamadı, varsayılan mikrofon kullanılıyor", self.device_name)
        return pa.get_device_info_by_index(wasapi["defaultInputDevice"])


def list_devices() -> dict[str, list[str]]:  # pragma: no cover - Windows
    pyaudio = _pyaudio()
    pa = pyaudio.PyAudio()
    try:
        wasapi = pa.get_host_api_info_by_type(pyaudio.paWASAPI)
        outs, ins = [], []
        for i in range(pa.get_device_count()):
            d = pa.get_device_info_by_index(i)
            if d["hostApi"] != wasapi["index"]:
                continue
            if d.get("isLoopbackDevice"):
                outs.append(d["name"])
            elif d["maxInputChannels"] > 0:
                ins.append(d["name"])
        return {"system": outs, "mic": ins}
    finally:
        pa.terminate()


# ---------------------------------------------------------------------------
# Dosyadan test kaynağı
# ---------------------------------------------------------------------------

def load_audio_file(path: str | Path) -> np.ndarray:
    """WAV dosyalarını doğrudan, diğerlerini (mp3, m4a...) ffmpeg ile okur."""
    path = Path(path)
    if path.suffix.lower() == ".wav":
        with wave.open(str(path), "rb") as w:
            sr, ch, sw = w.getframerate(), w.getnchannels(), w.getsampwidth()
            raw = w.readframes(w.getnframes())
        if sw == 2:
            data = np.frombuffer(raw, dtype=np.int16)
        elif sw == 4:
            data = np.frombuffer(raw, dtype=np.int32).astype(np.float32) / 2**31
        else:
            raise ValueError(f"Desteklenmeyen örnek genişliği: {sw * 8} bit")
        return to_mono_16k(data, sr, ch)
    try:
        out = subprocess.run(
            ["ffmpeg", "-v", "error", "-i", str(path), "-f", "s16le", "-ac", "1", "-ar", str(TARGET_SR), "-"],
            capture_output=True, check=True,
        ).stdout
    except FileNotFoundError as exc:
        raise RuntimeError("WAV dışındaki dosyalar için ffmpeg gerekli (ya da dosyayı WAV'a çevirin).") from exc
    return np.frombuffer(out, dtype=np.int16).astype(np.float32) / 32768.0


class FileSource(AudioSource):
    """Bir ses dosyasını gerçek zamanlı hızda (ya da ``speed`` katı) çalar."""

    def __init__(self, path: str | Path, speed: float = 1.0, chunk_s: float = 0.05, tail_s: float = 1.5):
        self.path = Path(path)
        self.name = f"File: {self.path.name}"
        self.speed = speed
        self.chunk_s = chunk_s
        self.tail_s = tail_s
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.finished = threading.Event()

    def start(self, callback: Callback) -> None:
        audio = np.concatenate([load_audio_file(self.path), np.zeros(int(self.tail_s * TARGET_SR), np.float32)])
        n = int(self.chunk_s * TARGET_SR)

        def run():
            t0 = time.monotonic()
            for k, i in enumerate(range(0, len(audio), n)):
                if self._stop.is_set():
                    break
                callback(audio[i:i + n])
                if self.speed > 0:
                    target = t0 + (k + 1) * self.chunk_s / self.speed
                    delay = target - time.monotonic()
                    if delay > 0:
                        time.sleep(delay)
            self.finished.set()

        self._thread = threading.Thread(target=run, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
