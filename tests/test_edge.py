"""Uç durum ve hata senaryoları."""

from __future__ import annotations

import threading
import time
from types import SimpleNamespace

import numpy as np
import pytest

import app.config as config
from app.ai.assistant import AnswerAssistant, AnswerChunk, AnswerDone
from app.ai.claude import CostTracker, UsageLedger
from app.ai.context import load_context
from app.ai.translator import Translator
from app.asr.segmenter import SR, Segmenter
from app.asr.transcriber import TranscriptEvent, clean_text
from app.config import Settings
from app.session import Session
from app.transcript import TranscriptWriter


@pytest.fixture(autouse=True)
def isolated_config(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "CONFIG_DIR", tmp_path / "cfg")
    monkeypatch.setattr(config, "CONFIG_FILE", tmp_path / "cfg" / "settings.json")


def wait_for(cond, timeout=5.0):
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.02)
    return False


class StatusErr(Exception):
    def __init__(self, status, msg="err"):
        super().__init__(msg)
        self.status_code = status


def usage():
    return SimpleNamespace(input_tokens=100, output_tokens=10, cache_creation_input_tokens=0, cache_read_input_tokens=0)


# --- Bağlam dosyaları --------------------------------------------------------
def test_context_unicode_paths_and_broken_files(tmp_path):
    ctx = tmp_path / "bağlam klasörü"
    gen = ctx / "_general"
    gen.mkdir(parents=True)
    (gen / "özgeçmiş — Jane Doe.md").write_text("Ürün yöneticisi; SQL/API deneyimi var.", encoding="utf-8")
    (gen / "bozuk.pdf").write_bytes(b"%PDF-1.4 this is not a real pdf")
    (gen / "bozuk.docx").write_bytes(b"not a zip")
    (gen / "boş.txt").write_text("", encoding="utf-8")
    (gen / "latin1.txt").write_bytes("caf\xe9".encode("latin-1"))
    (gen / "büyük.md").write_text("x" * 200_000, encoding="utf-8")
    text, files = load_context(ctx, "")
    by = {f.path.name: f for f in files}
    assert "SQL/API" in text
    assert by["bozuk.pdf"].error and by["bozuk.docx"].error        # çökme yok, hata işaretli
    assert by["boş.txt"].chars == 0
    assert by["latin1.txt"].chars > 0                               # bozuk kodlama yine okunur
    assert by["büyük.md"].truncated and by["büyük.md"].chars <= 80_000


def test_context_missing_folder_and_profile(tmp_path):
    text, files = load_context(tmp_path / "yok", "olmayan-profil")
    assert text == "" and files == []


# --- Çeviri hataları ---------------------------------------------------------
def test_translator_transient_errors_keep_going():
    calls = {"n": 0}

    class Flaky:
        def __init__(self):
            self.messages = self

        def create(self, **req):
            calls["n"] += 1
            if calls["n"] <= 2:
                raise StatusErr(529 if calls["n"] == 1 else 429)
            return SimpleNamespace(content=[SimpleNamespace(text="çeviri")], usage=usage())

    events, statuses = [], []
    tr = Translator(lambda: Flaky(), events.append, statuses.append, CostTracker(), target="tr")
    for i in range(3):
        tr.submit("them", i, f"sentence {i}", "en", "Them")
        time.sleep(0.1)
    assert wait_for(lambda: events)
    assert tr.disabled_reason is None                  # geçici hatalar çeviriyi kapatmaz
    assert len([s for s in statuses if s.startswith("Warning")]) == 1   # uyarı tekrarlanmaz
    tr.shutdown()


def test_translator_network_error_message():
    class Down:
        def __init__(self):
            self.messages = self

        def create(self, **req):
            raise type("APIConnectionError", (Exception,), {})("Connection error")

    statuses = []
    tr = Translator(lambda: Down(), lambda e: None, statuses.append, CostTracker(), target="tr")
    tr.submit("them", 1, "hello world", "en", "Them")
    assert wait_for(lambda: statuses)
    assert "network" in statuses[0] and tr.disabled_reason is None
    tr.shutdown()


def test_translator_submit_after_shutdown_does_not_crash():
    tr = Translator(lambda: None, lambda e: None, lambda s: None, CostTracker(), target="tr")
    tr.shutdown()
    assert tr.submit("them", 1, "late sentence", "en", "Them") is False


# --- Cevap önerisi -----------------------------------------------------------
class StreamClient:
    def __init__(self, chunks, fail_after=None, delay=0.05):
        self.chunks, self.fail_after, self.delay = chunks, fail_after, delay
        self.messages = self

    def stream(self, **req):
        outer = self

        class S:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            @property
            def text_stream(self):
                for i, c in enumerate(outer.chunks):
                    if outer.fail_after is not None and i == outer.fail_after:
                        raise StatusErr(529, "overloaded")
                    time.sleep(outer.delay)
                    yield c

            def get_final_message(self):
                return SimpleNamespace(usage=usage())

        return S()


def test_assistant_error_mid_stream_reports_error():
    events = []
    a = AnswerAssistant(lambda: StreamClient(["- a\n", "- b\n"], fail_after=1), CostTracker(), events.append)
    a.request([("Them", "Q?")])
    assert wait_for(lambda: any(isinstance(e, AnswerDone) for e in events))
    done = [e for e in events if isinstance(e, AnswerDone)][0]
    assert "overloaded" in done.error


def test_new_request_cancels_previous_stream():
    events = []
    a = AnswerAssistant(lambda: StreamClient([f"- {i}\n" for i in range(20)], delay=0.05), CostTracker(), events.append)
    first = a.request([("Them", "Q1")])
    time.sleep(0.2)
    second = a.request([("Them", "Q2")])
    assert wait_for(lambda: any(isinstance(e, AnswerDone) and e.req_id == second for e in events), 8)
    first_chunks = [e for e in events if isinstance(e, AnswerChunk) and e.req_id == first]
    assert len(first_chunks) < 20                     # ilk istek yarıda bırakıldı


# --- Oturum ve dosyalar ------------------------------------------------------
def test_session_stop_twice_and_before_start(tmp_path):
    s = Settings(data_dir=str(tmp_path / "d"), capture_mic=False, capture_system=False, translate_to="tr")
    sess = Session(s, lambda e: None, lambda t: None, asr_factory=lambda: None, api_key="")
    sess.stop()
    sess.stop()


def test_transcript_unicode_and_translation(tmp_path):
    w = TranscriptWriter(tmp_path / "dökümler")
    w.add("them", "Ça va? Привет! 你好 — İyi misiniz?", time.time(), "fr")
    w.add_translation("İyi misin?", "tr")
    w.add("me", "", time.time())                       # boş metin yazılmaz
    txt = w.path.read_text(encoding="utf-8")
    assert "Привет" in txt and "> _tr:_ İyi misin?" in txt and txt.count("**[") == 1


def test_ledger_survives_corrupted_file(tmp_path):
    p = tmp_path / "usage.json"
    p.write_text("{not json", encoding="utf-8")
    led = UsageLedger(p)
    CostTracker(led).add("claude-haiku-5-5", usage())
    led.save()
    assert UsageLedger(p).data["requests"] == 1


def test_api_key_read_failure_returns_empty(monkeypatch):
    import keyring
    from app.ai import keys
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setattr(keyring, "get_password", lambda *a: (_ for _ in ()).throw(RuntimeError("no backend")))
    assert keys.get_api_key() == ""
    monkeypatch.setenv("ANTHROPIC_API_KEY", " test-key-env ")
    assert keys.get_api_key() == "test-key-env"


# --- Bölütleyici -------------------------------------------------------------
def test_segmenter_edge_inputs():
    from tests.test_pipeline import speechlike
    events = []
    seg = Segmenter("them", events.append)
    seg.feed(np.zeros(0, np.float32))                  # boş parça
    seg.feed(np.zeros(7, np.float32))                  # çerçeveden kısa parça
    click = np.zeros(SR // 2, np.float32)
    click[100:300] = 0.9                               # kısa tık sesi
    seg.feed(click)
    seg.flush()
    assert not [e for e in events if e.is_final and len(e.audio)]
    seg.feed(speechlike(1.5))
    seg.set_enabled(False)                             # konuşma ortasında duraklat → cümle gönderilir
    assert any(e.is_final and len(e.audio) for e in events)
    n = len(events)
    seg.feed(speechlike(1.0))                          # duraklatılmışken ses işlenmez
    assert len(events) == n


@pytest.mark.parametrize("text,expected", [
    ("Altyazı M.K.", ""),
    ("altyazi mk", ""),
    ("İzlediğiniz için teşekkürler.", ""),
    ("Abone olmayı unutmayın!", ""),
    ("you", ""),
    ("Thank you for your question.", "Thank you for your question."),
    ("Teşekkürler, devam edelim.", "Teşekkürler, devam edelim."),
])
def test_hallucination_filter_variants(text, expected):
    assert clean_text(text) == expected


def test_concurrent_events_into_session(tmp_path):
    """Çok sayıda cümle aynı anda gelince çeviri ve döküm tutarlı kalmalı."""
    from app.ai.demo import DemoClient
    s = Settings(data_dir=str(tmp_path / "d"), translate_to="tr")
    got = []
    sess = Session(s, got.append, lambda t: None, asr_factory=lambda: None, api_key="demo", client_factory=DemoClient)
    sess.writer = TranscriptWriter(s.transcripts_dir)
    threads = [threading.Thread(target=sess._handle_event, args=(
        TranscriptEvent("them", 1000 + i, f"Sentence number {i}.", True, "en", time.time(), 0.1, 0.5),)) for i in range(20)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert wait_for(lambda: len(sess.translations) == 20, 10)
    txt = sess.writer.path.read_text(encoding="utf-8")
    assert txt.count("Them (English):") == 20 and txt.count("> _tr:_") == 20
    sess.translator.shutdown()


def test_last_sentence_is_kept_on_close(tmp_path):
    """✕ ile kapatırken son söylenen cümle dökümden kaybolmamalı."""
    from tests.test_pipeline import SlowFakeASR, speechlike
    s = Settings(data_dir=str(tmp_path / "d"), capture_mic=False, capture_system=False, translate_to="tr")
    got = []
    sess = Session(s, got.append, lambda t: None, asr_factory=lambda: SlowFakeASR(0.3), api_key="")
    sess.segmenters["them"] = sess._make_segmenter("them")
    sess.start()
    assert sess.transcriber.ready.wait(5)
    sess.segmenters["them"].feed(speechlike(1.5))      # konuşma sürerken kapatılıyor
    sess.stop()
    finals = [e for e in got if e.is_final and e.text]
    assert finals, "son cümle işlenmedi"
    assert "Them" in sess.writer.path.read_text(encoding="utf-8")


def test_model_download_progress_is_reported(tmp_path):
    from app.asr.transcriber import _report_download
    statuses = []
    stop = threading.Event()
    th = threading.Thread(target=_report_download, args=(str(tmp_path), "small", statuses.append, stop))
    th.start()
    (tmp_path / "part.bin").write_bytes(b"x" * 49_000_000)     # ~49 MB indirildi
    time.sleep(1.8)
    stop.set()
    th.join(3)
    assert statuses and "/ ~490 MB" in statuses[-1] and "(10%)" in statuses[-1]
