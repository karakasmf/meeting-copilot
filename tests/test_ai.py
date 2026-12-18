"""Claude tarafı testleri — gerçek API çağrısı yapılmaz, sahte istemci kullanılır."""

from __future__ import annotations

import threading
import time
from pathlib import Path
from types import SimpleNamespace

import docx
import pytest

import app.config as config
from app.ai.assistant import AnswerAssistant, AnswerChunk, AnswerDone, AnswerStarted
from app.ai.claude import CostTracker, UsageLedger, classify_error, usage_cost
from app.ai.context import list_profiles, load_context
from app.ai.translator import TranslationEvent, Translator
from app.asr.transcriber import TranscriptEvent
from app.config import DEFAULT_HOTKEYS, Settings
from app.session import Session
from app.ui.hotkeys import from_qt, pretty, to_qt, validate


def usage(i=1000, o=50, cw=0, cr=0):
    return SimpleNamespace(input_tokens=i, output_tokens=o, cache_creation_input_tokens=cw,
                           cache_read_input_tokens=cr)


class FakeStream:
    def __init__(self, chunks):
        self.chunks = chunks
        self.text_stream = iter(chunks)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def get_final_message(self):
        return SimpleNamespace(usage=usage(2000, 80, cw=0, cr=30000))


def fake_tr(text: str) -> str:
    """Sahte "çeviri": her kelimeyi ters yazar (kaynağın aynısı sayılmasın)."""
    return " ".join(w[::-1] for w in text.split())


class FakeMessages:
    def __init__(self, fail=None):
        self.requests = []
        self.fail = fail

    def create(self, **req):
        self.requests.append(req)
        if self.fail:
            raise self.fail
        utt = req["messages"][0]["content"].split("<utterance>")[1].split("</utterance>")[0]
        return SimpleNamespace(content=[SimpleNamespace(text=f"<t>TR: {fake_tr(utt)}</t>")], usage=usage())

    def stream(self, **req):
        self.requests.append(req)
        return FakeStream(["- Point one\n", "- Point two\n", "Turkish: özet"])


class FakeClient:
    def __init__(self, fail=None):
        self.messages = FakeMessages(fail)


class StatusErr(Exception):
    def __init__(self, status, msg="err"):
        super().__init__(msg)
        self.status_code = status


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


# ---------------------------------------------------------------------------
def test_cost_and_classification():
    assert usage_cost("claude-haiku-5-5", usage(1_000_000, 0)) == pytest.approx(0.10)
    assert usage_cost("claude-sonnet-5-5", usage(0, 1_000_000)) == pytest.approx(10.0)
    assert usage_cost("claude-sonnet-5-5", usage(0, 0, cr=1_000_000)) == pytest.approx(0.10)
    assert classify_error(StatusErr(401)).kind == "auth"
    assert classify_error(StatusErr(400, "Your credit balance is too low")).kind == "credit"
    assert classify_error(StatusErr(429)).fatal is False
    assert classify_error(StatusErr(529)).kind == "overloaded"


def test_ledger_tracks_spending(tmp_path):
    ledger = UsageLedger(tmp_path / "usage.json")
    tracker = CostTracker(ledger)
    tracker.add("claude-sonnet-5-5", usage(100_000, 10_000))  # 0.2 + 0.1 = 0.3
    assert tracker.total == pytest.approx(0.3)
    assert ledger.this_month == pytest.approx(0.3)
    ledger.save()
    again = UsageLedger(tmp_path / "usage.json")
    assert again.data["total_usd"] == pytest.approx(0.3)
    assert again.this_month == pytest.approx(0.3)
    assert again.data["requests"] == 1


def test_translator_translates_with_context_and_glossary(tmp_path):
    gl = tmp_path / "glossary.md"
    gl.write_text("# yorum\nKeep in English: API, KPI\n", encoding="utf-8")
    events, statuses = [], []
    client = FakeClient()
    tr = Translator(lambda: client, events.append, statuses.append, CostTracker(), target="tr", glossary_path=gl)
    tr.add_context("Them", "Hello everyone.")
    assert tr.submit("them", 7, "How do you measure the KPI?", "en", "Them")
    assert wait_for(lambda: events)
    ev = events[0]
    assert isinstance(ev, TranslationEvent) and ev.utt_id == 7 and ev.text == "TR: " + fake_tr("How do you measure the KPI?")
    req = client.messages.requests[0]
    assert "Turkish" in req["system"][0]["text"]
    assert "Keep in English: API, KPI" in req["system"][1]["text"] and "yorum" not in req["system"][1]["text"]
    assert "cache_control" in req["system"][-1]
    assert "Them: Hello everyone." in req["messages"][0]["content"]
    assert req["model"] == "claude-haiku-5-5"
    # aynı dildeyse çevrilmez, hedef kapalıysa çevrilmez
    assert not tr.submit("them", 8, "Merhaba", "tr", "Them")
    tr.set_target("off")
    assert not tr.submit("them", 9, "Hello", "en", "Them")
    tr.shutdown()


def test_translator_stops_on_fatal_error():
    events, statuses = [], []
    tr = Translator(lambda: FakeClient(fail=StatusErr(401)), events.append, statuses.append, CostTracker(), target="tr")
    tr.submit("them", 1, "Hello there", "en", "Them")
    assert wait_for(lambda: statuses)
    assert tr.disabled_reason == "Invalid API key"
    assert not tr.submit("them", 2, "Again", "en", "Them")
    tr.reset(lambda: FakeClient())
    assert tr.enabled
    tr.shutdown()


def _make_docx(path: Path, text: str):
    d = docx.Document()
    d.add_paragraph(text)
    d.save(str(path))


def test_context_loading_with_profiles(tmp_path):
    ctx = tmp_path / "context"
    (ctx / "_general").mkdir(parents=True)
    (ctx / "client-meeting").mkdir()
    (ctx / "project-x").mkdir()
    (ctx / "_general" / "cv.md").write_text("Product manager with ten years of experience.", encoding="utf-8")
    _make_docx(ctx / "client-meeting" / "agenda.docx", "Quarterly roadmap for the analytics dashboard.")
    (ctx / "project-x" / "notes.txt").write_text("Mobile app launch plan.", encoding="utf-8")
    (ctx / "client-meeting" / "~$temp.docx").write_text("lock file", encoding="utf-8")
    assert list_profiles(ctx) == ["client-meeting", "project-x"]
    text, files = load_context(ctx, "client-meeting")
    assert "Product manager" in text and "analytics dashboard" in text and "Mobile app" not in text
    assert [f.path.as_posix() for f in files] == ["_general/cv.md", "client-meeting/agenda.docx"]
    text2, _ = load_context(ctx, "")
    assert "analytics dashboard" not in text2


def test_assistant_streams_answer_with_context(tmp_path):
    ctx = tmp_path / "context"
    (ctx / "_general").mkdir(parents=True)
    (ctx / "_general" / "cv.md").write_text("Team lead at Example Corp.", encoding="utf-8")
    events = []
    client = FakeClient()
    done = threading.Event()

    def on_event(e):
        events.append(e)
        if isinstance(e, AnswerDone):
            done.set()

    cost = CostTracker()
    a = AnswerAssistant(lambda: client, cost, on_event, context_dir=ctx, native="tr")
    a.request([("Them", "What is your current position?")], question="")
    assert done.wait(5)
    assert isinstance(events[0], AnswerStarted)
    text = "".join(e.text for e in events if isinstance(e, AnswerChunk))
    assert text.startswith("- Point one")
    req = client.messages.requests[0]
    assert req["model"] == "claude-sonnet-5-5"
    assert "Team lead at Example Corp." in req["system"][1]["text"]
    assert req["system"][-1]["cache_control"] == {"type": "ephemeral", "ttl": "1h"}
    assert 'starting with "Turkish:"' in req["system"][0]["text"]
    assert "Them: What is your current position?" in req["messages"][0]["content"]
    assert cost.total > 0 and events[-1].error == ""


def test_session_translation_and_suggestion(tmp_path):
    settings = Settings(data_dir=str(tmp_path / "data"), translate_to="tr")
    settings.ensure_dirs()
    client = FakeClient()
    got = []
    sess = Session(settings, got.append, lambda s: None, file_source=None,
                   asr_factory=lambda: None, api_key="test-key", client_factory=lambda: client)
    sess.sources.clear()  # gerçek ses yok; olayları elle besliyoruz
    from app.transcript import TranscriptWriter
    sess.writer = TranscriptWriter(settings.transcripts_dir)
    sess._handle_event(TranscriptEvent("them", 11, "Can you introduce yourself?", True, "en", time.time(), 0.1, 0.5))
    sess._handle_event(TranscriptEvent("me", 12, "Sure.", True, "en", time.time(), 0.1, 0.5))
    assert wait_for(lambda: any(isinstance(e, TranslationEvent) for e in got))
    tev = [e for e in got if isinstance(e, TranslationEvent)]
    assert len(tev) == 1 and tev[0].utt_id == 11       # "Me" varsayılan olarak çevrilmez
    sess.suggest()
    assert wait_for(lambda: any(isinstance(e, AnswerDone) for e in got))
    assert ("Them", "Can you introduce yourself?") in sess.recent_transcript()
    text = sess.writer.path.read_text(encoding="utf-8")
    assert "> _tr:_ TR: " + fake_tr("Can you introduce yourself?") in text
    assert sess.ledger.data["requests"] == 2
    sess.translator.shutdown()


def test_suggest_without_key_reports_error(tmp_path):
    settings = Settings(data_dir=str(tmp_path / "data"))
    statuses = []
    sess = Session(settings, lambda e: None, statuses.append, asr_factory=lambda: None, api_key="")
    assert sess.suggest() is None
    assert statuses and statuses[-1].startswith("Error")
    sess.translator.shutdown()


def test_hotkey_helpers():
    for combo in DEFAULT_HOTKEYS.values():
        assert from_qt(to_qt(combo)) == combo
    assert pretty("<ctrl>+<alt>+<space>") == "Ctrl+Alt+Space"
    assert validate(DEFAULT_HOTKEYS) == []
    probs = validate({"suggest": "<ctrl>+<alt>+q", "pause": "a", "mic": "<ctrl>+<alt>+q"})
    assert any("AltGr" in p for p in probs) and any("twice" in p for p in probs) and any("no Ctrl" in p for p in probs)


def test_cli_override_is_not_persisted():
    s = Settings()
    s.apply_override("capture_mic", False)
    s.apply_override("language", "en")
    s.language = "de"           # kullanıcı arayüzden değiştirdi → kaydedilmeli
    s.save()
    loaded = Settings.load()
    assert loaded.capture_mic is True       # --no-mic kalıcı olmadı
    assert loaded.language == "de"


def test_mic_can_be_enabled_while_running(tmp_path, monkeypatch):
    import app.session as session_mod

    started = []

    class FakeMic:
        name = "Microphone"
        description = "Fake mic"

        def __init__(self, device=""):
            pass

        def start(self, cb):
            started.append(cb)

        def stop(self):
            pass

    monkeypatch.setattr(session_mod, "MicSource", FakeMic)
    settings = Settings(data_dir=str(tmp_path / "data"), capture_mic=False, capture_system=False)
    sess = Session(settings, lambda e: None, lambda s: None, asr_factory=lambda: None, api_key="")
    assert "me" not in sess.sources and sess.can_use_mic
    sess.start()
    assert sess.set_channel_enabled("me", True) is True
    assert "me" in sess.sources and len(started) == 1
    sess.stop()


def test_spending_limits_pause_ai(tmp_path):
    settings = Settings(data_dir=str(tmp_path / "data"), session_limit_usd=0.001, translate_to="tr")
    statuses, got = [], []
    client = FakeClient()
    sess = Session(settings, got.append, statuses.append, asr_factory=lambda: None,
                   api_key="test-key", client_factory=lambda: client)
    assert sess.budget_block() is None
    sess.cost.add("claude-sonnet-5-5", usage(1000, 100))   # $0.003 > $0.001
    assert "per-meeting" in sess.budget_block()
    assert sess.budget_ratio() >= 1
    assert sess.suggest() is None and "paused" in statuses[-1]
    assert not sess.translator.submit("them", 1, "Hello there", "en", "Them")
    assert any("translation paused" in s for s in statuses)
    settings.session_limit_usd = 0
    settings.monthly_limit_usd = 100
    assert sess.budget_block() is None and sess.budget_ratio() < 0.01
    sess.translator.shutdown()


def test_demo_client_works_end_to_end(tmp_path):
    from app.ai.demo import DemoClient
    settings = Settings(data_dir=str(tmp_path / "data"), translate_to="tr")
    got = []
    sess = Session(settings, got.append, lambda s: None, asr_factory=lambda: None,
                   api_key="demo", client_factory=DemoClient)
    sess._handle_event(TranscriptEvent("them", 21, "Where are you based?", True, "en", time.time(), 0.1, 0.5))
    assert wait_for(lambda: any(isinstance(e, TranslationEvent) for e in got))
    tev = next(e for e in got if isinstance(e, TranslationEvent))
    assert tev.text.startswith("DEMO — the Turkish translation") and tev.cost == 0
    sess.suggest()
    assert wait_for(lambda: any(isinstance(e, AnswerDone) for e in got), 8)
    text = "".join(e.text for e in got if isinstance(e, AnswerChunk))
    assert "DEMO" in text and "Where are you based?" in text
    assert sess.ledger.data["total_usd"] == 0
    sess.translator.shutdown()


# --- Çeviri cevabının ayıklanması (0.4.4) -------------------------------------------
def test_extract_translation_takes_last_tag():
    from app.ai.translator import extract_translation
    assert extract_translation("<t>Merhaba</t>") == "Merhaba"
    raw = ("<t>part of small talk, I really want to help you</t>\n\nWait, the output must be Turkish only. "
           "Here it is:\n\n<t>Small talk'un bir parçası.</t>")
    assert extract_translation(raw) == "Small talk'un bir parçası."
    assert extract_translation("Merhaba dünya") == "Merhaba dünya"          # etiketsiz cevap
    assert extract_translation("<t>Yarım kalan çeviri") == "Yarım kalan çeviri"  # kapanmamış etiket


def test_looks_untranslated():
    from app.ai.translator import looks_untranslated
    src = "part of small talk i really want to help you practice"
    assert looks_untranslated(src, "part of small talk, I really want to help you practice.")
    assert not looks_untranslated(src, "Small talk'un bir parçası, pratik yapmanıza yardım etmek istiyorum.")
    assert not looks_untranslated("OK", "OK")                                 # kısa: isim/sayı/onay
    assert not looks_untranslated("Python and SQL", "Python ve SQL")


class EchoThenFix(FakeMessages):
    """İlk cevapta kaynağı tekrarlar, ikinci (daha kesin) istekte çevirir."""
    def create(self, **req):
        self.requests.append(req)
        utt = req["messages"][0]["content"].split("<utterance>")[1].split("</utterance>")[0]
        text = "<t>" + (utt if len(self.requests) == 1 else "Türkçe çeviri burada") + "</t>"
        return SimpleNamespace(content=[SimpleNamespace(text=text)], usage=usage())


def test_translator_retries_when_source_is_repeated():
    events = []
    client = FakeClient()
    client.messages = EchoThenFix()
    tr = Translator(lambda: client, events.append, lambda s: None, CostTracker(), target="tr")
    assert tr.submit("them", 1, "questions are questions that people cannot reply yes or no to", "en", "Them")
    assert wait_for(lambda: events)
    assert events[0].text == "Türkçe çeviri burada"
    assert len(client.messages.requests) == 2
    assert "not a Turkish translation" in client.messages.requests[1]["messages"][0]["content"]
    tr.shutdown()


def test_translator_drops_output_that_stays_in_source_language():
    class AlwaysEcho(FakeMessages):
        def create(self, **req):
            self.requests.append(req)
            utt = req["messages"][0]["content"].split("<utterance>")[1].split("</utterance>")[0]
            return SimpleNamespace(content=[SimpleNamespace(text=f"<t>{utt}</t>")], usage=usage())
    events = []
    client = FakeClient()
    client.messages = AlwaysEcho()
    tr = Translator(lambda: client, events.append, lambda s: None, CostTracker(), target="tr")
    assert tr.submit("them", 1, "genuine answers so you can learn from me", "en", "Them")
    assert wait_for(lambda: len(client.messages.requests) == 2)
    time.sleep(0.2)
    assert events == []                       # İngilizce metin çeviri diye gösterilmez
    tr.shutdown()


def test_translation_prompt_handles_fragments():
    from app.ai.translator import SYSTEM_PROMPT
    p = SYSTEM_PROMPT.format(target="Turkish")
    assert "<t>" in p and "mid-sentence" in p and "Never repeat the source text" in p
    assert "output it unchanged" not in p
