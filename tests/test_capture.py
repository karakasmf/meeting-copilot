"""Ses kaynağı testleri — sahte bir PyAudioWPatch ile (Windows olmadan)."""

from __future__ import annotations

import threading
import time
from types import SimpleNamespace

import numpy as np

from app.audio import capture


class FakeStream:
    def __init__(self, cb, rate, channels):
        self.cb, self.rate, self.channels = cb, rate, channels
        self.running = True
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        n = int(self.rate * 0.05)
        while self.running:
            data = (np.ones(n * self.channels) * 1000).astype(np.int16).tobytes()
            self.cb(data, n, None, 0)
            time.sleep(0.05)

    def start_stream(self):
        pass

    def stop_stream(self):
        self.running = False

    def close(self):
        self.running = False


class World:
    """Sistemdeki aygıtlar; testte varsayılan hoparlör değiştirilir."""
    default_out = "Speakers (Realtek)"
    devices = ["Speakers (Realtek)", "Headphones (Bluetooth)"]
    opened: list[str] = []


def make_fake_module():
    class PyAudio:
        def __init__(self):
            self.devs = []
            for i, name in enumerate(World.devices):
                self.devs.append({"index": 2 * i, "name": name, "hostApi": 0, "maxInputChannels": 0,
                                  "defaultSampleRate": 48000, "isLoopbackDevice": False})
                self.devs.append({"index": 2 * i + 1, "name": f"{name} [Loopback]", "hostApi": 0,
                                  "maxInputChannels": 2, "defaultSampleRate": 48000, "isLoopbackDevice": True})
            self.default = World.devices.index(World.default_out) * 2

        def get_host_api_info_by_type(self, t):
            return {"index": 0, "defaultOutputDevice": self.default, "defaultInputDevice": self.default}

        def get_device_info_by_index(self, i):
            return self.devs[i]

        def get_loopback_device_info_generator(self):
            return (d for d in self.devs if d["isLoopbackDevice"])

        def get_device_count(self):
            return len(self.devs)

        def open(self, *, format, channels, rate, input, input_device_index, frames_per_buffer, stream_callback):
            World.opened.append(self.devs[input_device_index]["name"])
            return FakeStream(stream_callback, rate, channels)

        def terminate(self):
            pass

    return SimpleNamespace(PyAudio=PyAudio, paInt16=8, paWASAPI=13, paContinue=0)


def test_system_audio_follows_default_device_change(monkeypatch):
    fake = make_fake_module()
    monkeypatch.setattr(capture, "_pyaudio", lambda: fake)
    monkeypatch.setattr(capture._WasapiSource, "watch_interval_s", 0.1)
    World.default_out, World.opened = "Speakers (Realtek)", []
    got = []
    src = capture.SystemAudioSource()
    src.start(lambda chunk: got.append(chunk))
    time.sleep(0.3)
    assert World.opened == ["Speakers (Realtek) [Loopback]"]
    World.default_out = "Headphones (Bluetooth)"      # kullanıcı kulaklık bağladı
    deadline = time.time() + 3
    while time.time() < deadline and len(World.opened) < 2:
        time.sleep(0.05)
    n_before = len(got)
    time.sleep(0.3)
    src.stop()
    assert World.opened[-1] == "Headphones (Bluetooth) [Loopback]"
    assert src.description == "Headphones (Bluetooth) [Loopback]"
    assert len(got) > n_before                           # ses akmaya devam ediyor
    assert all(c.dtype == np.float32 for c in got)


def test_pinned_device_is_not_switched(monkeypatch):
    fake = make_fake_module()
    monkeypatch.setattr(capture, "_pyaudio", lambda: fake)
    monkeypatch.setattr(capture._WasapiSource, "watch_interval_s", 0.1)
    World.default_out, World.opened = "Speakers (Realtek)", []
    src = capture.SystemAudioSource("Realtek")           # ayarlarda belirli aygıt seçili
    src.start(lambda chunk: None)
    World.default_out = "Headphones (Bluetooth)"
    time.sleep(0.5)
    src.stop()
    assert World.opened == ["Speakers (Realtek) [Loopback]"]


def test_gap_filler_produces_silence_when_no_audio():
    got = []
    gf = capture._GapFiller(got.append, gap_s=0.05)
    gf.start()
    time.sleep(0.3)
    gf.stop()
    total = sum(len(c) for c in got)
    assert total >= capture.TARGET_SR * 0.15 and all(not c.any() for c in got)


def test_to_mono_16k_resamples_common_rates():
    for sr in (44100, 48000, 16000):
        x = (np.random.default_rng(0).standard_normal(sr) * 1000).astype(np.int16)
        y = capture.to_mono_16k(np.repeat(x, 2), sr, 2)
        assert abs(len(y) - 16000) <= 2 and y.dtype == np.float32
