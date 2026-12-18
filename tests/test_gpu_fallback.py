"""NVIDIA kartı olup GPU kütüphaneleri olmayan bilgisayarda (Setup.exe kurulumu) model CPU'ya düşmeli."""

from __future__ import annotations

import sys
import types

import pytest

import app.asr.transcriber as tr

CUBLAS_ERROR = "Library cublas64_12.dll is not found or cannot be loaded"


class FakeWhisperModel:
    created: list[tuple[str, str]] = []
    fail_cuda_inference = False

    def __init__(self, name, device="auto", compute_type="default", download_root=None, local_files_only=False):
        self.name, self.device = name, device
        FakeWhisperModel.created.append((name, device))

    def transcribe(self, audio, **kw):
        if self.device == "cuda" and FakeWhisperModel.fail_cuda_inference:
            raise RuntimeError(CUBLAS_ERROR)   # DLL'ler ilk çalıştırmada yüklenir (gerçek davranış)
        return iter([]), types.SimpleNamespace(language="en", language_probability=1.0)


@pytest.fixture
def fake_libs(monkeypatch):
    FakeWhisperModel.created = []
    FakeWhisperModel.fail_cuda_inference = False
    fw = types.ModuleType("faster_whisper")
    fw.WhisperModel = FakeWhisperModel
    ct2 = types.ModuleType("ctranslate2")
    ct2.gpus = 1
    ct2.get_cuda_device_count = lambda: ct2.gpus
    monkeypatch.setitem(sys.modules, "faster_whisper", fw)
    monkeypatch.setitem(sys.modules, "ctranslate2", ct2)
    return ct2


def make(statuses, device="auto"):
    return tr.WhisperASR("large-v3-turbo", "small", device, "/models", status=statuses.append)


def warnings(statuses):
    return [s for s in statuses if s.startswith("Warning")]


def test_gpu_without_libraries_uses_cpu_and_skips_big_model(fake_libs, monkeypatch):
    monkeypatch.setattr(tr, "cuda_libraries_loadable", lambda: False)
    statuses = []
    asr = make(statuses)
    assert asr.device == "cpu" and asr.model_name == "small"
    assert FakeWhisperModel.created == [("small", "cpu")]        # büyük GPU modeli hiç yüklenmedi/indirilmedi
    w = warnings(statuses)
    assert len(w) == 1 and "GPU libraries are not installed" in w[0] and "GPU acceleration" in w[0]
    assert not any(s.startswith("Error") for s in statuses)


def test_cuda_failure_at_first_run_falls_back_to_cpu(fake_libs, monkeypatch):
    """Kullanıcının log'undaki durum: model GPU'da açıldı, ısınmada cublas64_12.dll bulunamadı."""
    monkeypatch.setattr(tr, "cuda_libraries_loadable", lambda: True)
    FakeWhisperModel.fail_cuda_inference = True
    statuses = []
    asr = make(statuses)
    assert asr.device == "cpu" and asr.model_name == "small"
    assert FakeWhisperModel.created == [("large-v3-turbo", "cuda"), ("small", "cpu")]
    w = warnings(statuses)
    assert len(w) == 1 and "cublas64_12.dll" in w[0]
    text, lang, prob = asr.transcribe(None, language="en", beam_size=1, initial_prompt=None)
    assert lang == "en"


def test_working_gpu_uses_cuda_without_warning(fake_libs, monkeypatch):
    monkeypatch.setattr(tr, "cuda_libraries_loadable", lambda: True)
    statuses = []
    asr = make(statuses)
    assert asr.device == "cuda" and asr.model_name == "large-v3-turbo"
    assert FakeWhisperModel.created == [("large-v3-turbo", "cuda")]
    assert warnings(statuses) == [] and "Warming up model…" in statuses


def test_no_gpu_uses_cpu_quietly(fake_libs, monkeypatch):
    fake_libs.gpus = 0
    statuses = []
    asr = make(statuses)
    assert asr.device == "cpu" and warnings(statuses) == []


def test_forced_cuda_without_gpu_warns(fake_libs):
    fake_libs.gpus = 0
    statuses = []
    asr = make(statuses, device="cuda")
    assert asr.device == "cpu" and len(warnings(statuses)) == 1


def test_forced_cpu_never_touches_gpu(fake_libs, monkeypatch):
    monkeypatch.setattr(tr, "cuda_libraries_loadable", lambda: pytest.fail("checked GPU libs"))
    statuses = []
    asr = make(statuses, device="cpu")
    assert asr.device == "cpu" and FakeWhisperModel.created == [("small", "cpu")]


def test_cuda_library_check(monkeypatch):
    import ctypes
    monkeypatch.setattr(sys, "platform", "linux")
    assert tr.cuda_libraries_loadable() is True                  # Windows dışında CUDA'ya güvenilir
    monkeypatch.setattr(sys, "platform", "win32")
    loaded = []

    def missing(name):
        loaded.append(name)
        raise OSError(f"{name} not found")
    monkeypatch.setattr(ctypes, "WinDLL", missing, raising=False)
    assert tr.cuda_libraries_loadable() is False and loaded == ["cublas64_12.dll"]
    monkeypatch.setattr(ctypes, "WinDLL", lambda name: loaded.append(name), raising=False)
    loaded.clear()
    assert tr.cuda_libraries_loadable() is True and loaded == list(tr.CUDA_DLLS)
