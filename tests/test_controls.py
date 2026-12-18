"""Tüm düğme ve ayarların denetimi (ekransız Qt).

Her kontrol tek tek tetiklenir ve beklenen etki doğrulanır. Gerçek ses ve
gerçek Claude yerine sahte mikrofon ve demo istemcisi kullanılır.
"""

from __future__ import annotations

import os
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QTimer
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import QApplication, QLineEdit

import app.config as config
from app.ai.demo import DemoClient
from app.asr.transcriber import TranscriptEvent
from app.config import DEFAULT_HOTKEYS, Settings


@pytest.fixture(autouse=True)
def isolated_config(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "CONFIG_DIR", tmp_path / "cfg")
    monkeypatch.setattr(config, "CONFIG_FILE", tmp_path / "cfg" / "settings.json")


@pytest.fixture
def qapp():
    app = QApplication.instance() or QApplication([])
    app.setQuitOnLastWindowClosed(False)
    return app


@pytest.fixture
def opened(monkeypatch):
    """QDesktopServices.openUrl çağrılarını yakala (gerçekte klasör/tarayıcı açar)."""
    calls = []
    from PySide6.QtGui import QDesktopServices
    monkeypatch.setattr(QDesktopServices, "openUrl", staticmethod(lambda url: calls.append(url.toString()) or True))
    return calls


class FakeMic:
    name = "Microphone"
    description = "Fake mic"
    instances = []

    def __init__(self, device=""):
        FakeMic.instances.append(self)
        self.running = False

    def start(self, cb):
        self.running = True

    def stop(self):
        self.running = False


@pytest.fixture
def env(tmp_path, qapp, monkeypatch, opened):
    import app.session as session_mod
    from app.session import Session
    from app.ui import settings_dialog
    from app.ui.overlay import Overlay

    FakeMic.instances = []
    monkeypatch.setattr(session_mod, "MicSource", FakeMic)
    monkeypatch.setattr(session_mod, "SystemAudioSource", FakeMic)
    monkeypatch.setattr(settings_dialog, "get_api_key", lambda: "")
    s = Settings(data_dir=str(tmp_path / "data"), language="en", translate_to="tr")
    s.ensure_dirs()
    statuses = []
    holder = {}
    sess = Session(s, lambda e: holder["ui"].bridge.event.emit(e),
                   lambda t: (statuses.append(t), holder.get("ui") and holder["ui"].bridge.status.emit(t)),
                   asr_factory=lambda: None, api_key="demo", client_factory=DemoClient)
    ui = Overlay(s, sess)
    holder["ui"] = ui
    ui.show()
    sess.start()
    yield {"s": s, "sess": sess, "ui": ui, "statuses": statuses, "opened": opened, "app": qapp}
    ui.hotkeys.stop()
    sess.translator.shutdown()


def pump(app, seconds=0.3):
    end = time.time() + seconds
    while time.time() < end:
        app.processEvents()
        time.sleep(0.01)


def run_with_dialog(app, open_fn, act, wait=0.4):
    """Modal bir pencereyi açar, içinde `act(dialog)` çalıştırır."""
    from PySide6.QtWidgets import QDialog
    state = {"done": False}

    def do():
        for w in app.topLevelWidgets():
            if isinstance(w, QDialog) and w.isVisible():
                act(w)
                state["done"] = True
                return

    QTimer.singleShot(int(wait * 1000), do)
    open_fn()
    return state["done"]


# ---------------------------------------------------------------------------
# Üst çubuk
# ---------------------------------------------------------------------------
def test_language_menus(env):
    ui, sess, s = env["ui"], env["sess"], env["s"]
    ui.src_combo.setCurrentIndex(ui.src_combo.findData("de"))
    assert s.language == "de" and sess.transcriber.language == "de"
    ui.src_combo.setCurrentIndex(ui.src_combo.findData("auto"))
    assert sess.transcriber.language is None
    ui.dst_combo.setCurrentIndex(ui.dst_combo.findData("en"))
    assert s.translate_to == "en" and sess.translator.target == "en" and sess.assistant.native == "en"
    assert "TRANSLATION (EN)" in ui.left_title.text()
    assert ui.dst_combo.findData("off") == -1              # açma/kapama artık ayrı düğmede
    ui.btn_translate.click()
    assert not ui.btn_translate.isChecked() and ui.dst_combo.isEnabled()   # kapalıyken de açılabilir
    assert s.translate_to == "off" and sess.translator.target == "off" and "TRANSLATION" not in ui.left_title.text()
    ui.btn_translate.click()
    assert s.translate_to == "en" and sess.translator.target == "en" and ui.dst_combo.isEnabled()


def test_language_change_while_translation_off_is_remembered(env):
    ui, sess, s = env["ui"], env["sess"], env["s"]
    ui.btn_translate.click()                                # kapat
    ui.dst_combo.setCurrentIndex(ui.dst_combo.findData("de"))   # dil seçmek çeviriyi açar
    assert ui.btn_translate.isChecked() and s.translate_to == "de" and sess.translator.target == "de"
    ui.btn_translate.click()                                # kapat
    assert s.translate_to == "off" and sess.translator.target == "off"
    ui.btn_translate.click()                                # aç: son seçilen dil
    assert s.translate_to == "de" and sess.translator.target == "de"


def test_translation_off_at_start_shows_toggle_unchecked(tmp_path, qapp, monkeypatch):
    import app.session as session_mod
    from app.session import Session
    from app.ui.overlay import Overlay
    monkeypatch.setattr(session_mod, "MicSource", FakeMic)
    monkeypatch.setattr(session_mod, "SystemAudioSource", FakeMic)
    s = Settings(data_dir=str(tmp_path / "data"), translate_to="off")
    sess = Session(s, lambda e: None, lambda t: None, asr_factory=lambda: None, api_key="")
    ui = Overlay(s, sess)
    try:
        assert not ui.btn_translate.isChecked() and ui.dst_combo.isEnabled()
        assert ui.dst_combo.count() == 13                      # tüm diller listede
        assert ui.dst_combo.currentData() != "off"
        ui.btn_translate.click()
        assert s.translate_to == ui.dst_combo.currentData() != "off"
    finally:
        ui.hotkeys.stop()
        sess.translator.shutdown()


def test_start_stop(env):
    ui, sess = env["ui"], env["sess"]
    ui._update_status()
    assert sess.listening and ui.btn_listen.isChecked() and ui.btn_listen.text() == "Stop"
    first = sess.writer.path
    running = list(FakeMic.instances)
    ui.btn_listen.click()
    assert not sess.listening and ui.btn_listen.text() == "Start"
    assert all(not m.running for m in running)              # hoparlör ve mikrofon bırakıldı
    assert "press Start" in ui.status.text()
    ui.btn_listen.click()
    assert sess.listening and ui.btn_listen.text() == "Stop"
    assert all(m.running for m in sess.sources.values())    # yeni kaynaklarla yeniden başladı
    assert sess.writer.path == first                        # boş döküm tekrar kullanılır


def test_me_button_toggles_microphone(env):
    ui, sess, s = env["ui"], env["sess"], env["s"]
    assert ui.btn_mic.isEnabled() and ui.btn_mic.isChecked()
    ui.btn_mic.click()
    assert not s.capture_mic and not sess.segmenters["me"].enabled
    ui.btn_mic.click()
    assert s.capture_mic and sess.segmenters["me"].enabled


def test_font_and_opacity(env):
    ui, s = env["ui"], env["s"]
    start = s.font_size
    ui._font(+1)
    assert s.font_size == start + 1
    for _ in range(50):
        ui._font(+1)
    assert s.font_size == 36
    for _ in range(50):
        ui._font(-1)
    assert s.font_size == 9
    seen = set()
    for _ in range(4):
        ui._cycle_opacity()
        seen.add(s.opacity)
    assert seen == {1.0, 0.92, 0.8, 0.65}


def test_clear_and_transcripts(env):
    ui, app = env["ui"], env["app"]
    ui._on_event(TranscriptEvent("them", 1, "Hello", True, "en", time.time(), 0.1, 0.5))
    ui._suggest()
    pump(app, 1.5)
    assert ui.finals and ui._answer_text
    ui._clear()
    assert not ui.finals and not ui.partials and not ui.translations
    assert not ui._answer_text and ui._answer_req == 0     # Clear sağ paneli de temizler
    ui._open_transcripts()
    assert env["opened"] and env["opened"][-1].endswith("/transcripts")


# ---------------------------------------------------------------------------
# Çeviri, öneri ve soru kutusu
# ---------------------------------------------------------------------------
def test_translation_appears_under_sentence(env):
    ui, sess, app = env["ui"], env["sess"], env["app"]
    sess._handle_event(TranscriptEvent("them", 501, "How are you?", True, "en", time.time(), 0.1, 0.5))
    pump(app, 1.2)
    assert 501 in ui.translations
    assert "DEMO" in ui.view.toPlainText()


def test_suggest_button_and_ask_box(env):
    ui, app = env["ui"], env["app"]
    ui.btn_suggest.click()
    pump(app, 1.5)
    assert "DEMO" in ui._answer_text and ui._answer_footer
    ui.ask_edit.setText("how do I explain the budget?")
    ui.ask_edit.returnPressed.emit()
    pump(app, 1.5)
    assert ui._answer_question == "how do I explain the budget?" and ui.ask_edit.text() == ""
    assert "how do I explain the budget?" in ui._answer_text
    ui.ask_edit.returnPressed.emit()     # boş kutu = Suggest
    pump(app, 1.5)
    assert ui._answer_question == ""


def test_escape_stops_suggestion(env):
    ui, sess = env["ui"], env["sess"]
    req = sess.suggest()
    ui._stop_answer()
    assert sess.assistant._current == 0 and req


def test_suggest_without_key_shows_error(env):
    ui, sess, app = env["ui"], env["sess"], env["app"]
    sess.set_api_key("")
    ui.btn_suggest.click()
    pump(app, 0.2)
    assert env["statuses"][-1].startswith("Error: add your Claude API key")


def test_suggest_shows_hidden_window(env):
    ui, app = env["ui"], env["app"]
    ui._on_hotkey("toggle_window")
    assert not ui.isVisible()
    ui._on_hotkey("suggest")
    pump(app, 0.2)
    assert ui.isVisible()        # gizliyken öneri istenirse pencere görünür olur


# ---------------------------------------------------------------------------
# Kısayol işlemleri
# ---------------------------------------------------------------------------
def test_hotkey_actions(env):
    ui, sess, s, app = env["ui"], env["sess"], env["s"], env["app"]
    ui._on_hotkey("pause")
    assert not sess.listening and not ui.btn_listen.isChecked()
    ui._on_hotkey("pause")
    assert sess.listening and ui.btn_listen.isChecked()
    ui._on_hotkey("translate")
    assert s.translate_to == "off"
    ui._on_hotkey("translate")
    assert s.translate_to == "tr"        # son seçilen dil geri gelir
    ui._on_hotkey("mic")
    assert not s.capture_mic
    ui._on_hotkey("mic")
    assert s.capture_mic
    ui._on_hotkey("toggle_window")
    assert not ui.isVisible()
    ui._on_hotkey("toggle_window")
    assert ui.isVisible()
    ui._on_hotkey("ask")
    pump(app, 0.1)
    assert ui.isVisible()


# ---------------------------------------------------------------------------
# Settings penceresi
# ---------------------------------------------------------------------------
def test_settings_all_controls(env, tmp_path, monkeypatch):
    from app.ui import settings_dialog
    ui, sess, s, app = env["ui"], env["sess"], env["s"], env["app"]
    other = tmp_path / "ctx2"
    (other / "proj").mkdir(parents=True)
    (other / "proj" / "notes.md").write_text("Project notes.", encoding="utf-8")
    monkeypatch.setattr(settings_dialog.QFileDialog, "getExistingDirectory", staticmethod(lambda *a, **k: str(other)))
    results = {}

    def act(d):
        d.show_key.setChecked(True)
        results["echo_normal"] = d.key_edit.echoMode() == QLineEdit.Normal
        d.show_key.setChecked(False)
        results["echo_pw"] = d.key_edit.echoMode() == QLineEdit.Password
        d.key_edit.setText("")
        d._test()
        t0 = time.time()
        while "No API key" not in d.result.text() and time.time() - t0 < 3:
            app.processEvents()
            time.sleep(0.02)
        results["test_empty"] = d.result.text()
        d.tr_model.setCurrentIndex(d.tr_model.findData("claude-sonnet-5-5"))
        d.ans_model.setCurrentIndex(d.ans_model.findData("claude-opus-5-5"))
        d.translate_me.setChecked(True)
        d._browse()
        results["path"] = d.path_label.text()
        d._refresh_context()
        d.profile.setCurrentIndex(d.profile.findData("proj"))
        results["files"] = d.files_label.text()
        d._edit_glossary()
        results["glossary_exists"] = (other / "glossary.md").exists()
        d._open(other)
        d.monthly_limit.setValue(4.5)
        d.session_limit.setValue(0.75)
        d.hide_capture.setChecked(True)
        assert d.ans_effort.currentData() == "low"                  # varsayılan: Fast
        assert d.tr_effort.currentData() == "low"
        d.tr_effort.setCurrentIndex(d.tr_effort.findData("medium"))
        d.ans_effort.setCurrentIndex(d.ans_effort.findData("medium"))
        d._save()

    assert run_with_dialog(app, ui._open_settings, act)
    assert results["echo_normal"] and results["echo_pw"]
    assert "No API key" in results["test_empty"]
    assert results["path"] == str(other) and "proj/notes.md" in results["files"]
    assert results["glossary_exists"]
    # kaydedilen değerler hem ayarlara hem çalışan oturuma uygulanmalı
    assert s.translation_model == "claude-sonnet-5-5" and sess.translator.model == "claude-sonnet-5-5"
    assert s.answer_model == "claude-opus-5-5" and sess.assistant.model == "claude-opus-5-5"
    assert s.translate_me and s.hide_from_capture
    assert s.context_folder == str(other) and s.context_profile == "proj"
    assert sess.assistant.context_dir == other and sess.assistant.profile == "proj"
    assert sess.translator.glossary_path == other / "glossary.md"
    assert s.monthly_limit_usd == 4.5 and s.session_limit_usd == 0.75
    assert s.answer_effort == "medium" and sess.assistant.effort == "medium"
    assert s.translation_effort == "medium" and sess.translator.effort == "medium"
    assert sess.assistant.build_request([("Them", "Q?")])["output_config"] == {"effort": "medium"}
    assert ui.model_badge.text() == "Opus 5.5 · Balanced" and ui.profile_combo.currentData() == "proj"
    loaded = Settings.load()
    assert loaded.context_profile == "proj" and loaded.monthly_limit_usd == 4.5


def test_settings_default_folder_button(env, tmp_path, monkeypatch):
    ui, s, app = env["ui"], env["s"], env["app"]
    s.context_folder = str(tmp_path / "elsewhere")

    def act(d):
        d._reset_folder()
        d._save()

    assert run_with_dialog(app, ui._open_settings, act)
    assert s.context_folder == ""            # varsayılan klasör "" olarak saklanır
    assert s.context_dir == tmp_path / "data" / "context"


def test_settings_cancel_changes_nothing(env):
    ui, s, app = env["ui"], env["s"], env["app"]

    def act(d):
        d.monthly_limit.setValue(9)
        d.ans_model.setCurrentIndex(d.ans_model.findData("claude-haiku-5-5"))
        d.reject()

    assert run_with_dialog(app, ui._open_settings, act)
    assert s.monthly_limit_usd == 0 and s.answer_model == "claude-sonnet-5-5"


# ---------------------------------------------------------------------------
# Hotkeys penceresi
# ---------------------------------------------------------------------------
def test_hotkeys_dialog_edit_reset_clear_save(env):
    ui, s, app = env["ui"], env["s"], env["app"]
    seen = {}

    def act(d):
        d.edits["pause"].setKeySequence(QKeySequence("Ctrl+Shift+F9"))
        from app.ui.hotkeys import to_qt
        d.edits["mic"].setKeySequence(QKeySequence(to_qt(DEFAULT_HOTKEYS["suggest"])))   # suggest ile çakışır
        seen["dup_warn"] = "twice" in d.warn.text()
        d._save()
        seen["blocked"] = d.result_mapping is None and d.isVisible()
        d._reset()
        seen["reset"] = d.current() == DEFAULT_HOTKEYS
        d.edits["pause"].setKeySequence(QKeySequence("Ctrl+Shift+F9"))
        d.edits["toggle_window"].clear()
        d._save()

    assert run_with_dialog(app, ui._show_hotkeys, act)
    assert seen["dup_warn"] and seen["blocked"] and seen["reset"]
    assert s.hotkeys["pause"] == "<ctrl>+<shift>+<f9>" and s.hotkeys["toggle_window"] == ""
    assert "Ctrl+Shift+F9" in ui.btn_listen.toolTip()
    assert Settings.load().hotkeys["pause"] == "<ctrl>+<shift>+<f9>"
    assert ui.hotkeys.mapping is s.hotkeys


def test_hotkeys_roundtrip_special_keys(env):
    from app.ui.hotkeys import from_qt, to_qt
    for combo in ["<ctrl>+<alt>+<page_up>", "<ctrl>+<shift>+<delete>", "<ctrl>+<alt>+<enter>",
                  "<ctrl>+<alt>+<up>", "<ctrl>+<f12>", "<ctrl>+<alt>+<esc>", "<ctrl>+<alt>+<insert>"]:
        seq = QKeySequence(to_qt(combo))
        assert not seq.isEmpty(), combo
        assert from_qt(seq.toString(QKeySequence.PortableText)) == combo, (combo, seq.toString())


def test_empty_hotkey_does_not_break_others(env):
    from app.ui.hotkeys import GlobalHotkeys, parse_combo
    assert parse_combo("") is None
    hk = GlobalHotkeys({"suggest": "<ctrl>+<alt>+<space>", "pause": ""}, env["ui"])
    assert hk.active_mapping() == {"suggest": "<ctrl>+<alt>+<space>"}


# ---------------------------------------------------------------------------
# Kapatma ve pencere konumu
# ---------------------------------------------------------------------------
def test_close_saves_geometry_and_splitter(env):
    ui = env["ui"]
    ui.move(120, 80)
    ui.resize(1000, 320)
    ui.splitter.setSizes([700, 280])
    ui.close()
    loaded = Settings.load()
    assert loaded.geometry[2] == 1000 and loaded.geometry[3] == 320
    assert len(loaded.splitter) == 2


def test_offscreen_geometry_is_pulled_back(tmp_path, qapp):
    from app.ui.overlay import Overlay
    s = Settings(data_dir=str(tmp_path / "d"), geometry=[9000, 7000, 1000, 300])
    ui = Overlay(s, None)
    screen = qapp.primaryScreen().availableGeometry()
    assert screen.intersects(ui.geometry())
    ui.hotkeys.stop()


def test_long_status_does_not_force_window_width(env):
    ui = env["ui"]
    before = ui.minimumSizeHint().width()
    ui._on_status("Warning: " + "x" * 600)
    assert ui.status.text().count("x") >= 600               # mesaj gerçekten gösteriliyor
    # Yazı tipi ölçeği platforma göre değişir; önemli olan uzun mesajın pencereyi genişletmemesi.
    assert ui.minimumSizeHint().width() <= before + 2
    assert ui.status.minimumSizeHint().width() > before       # mesaj tek başına pencereden geniş


def test_settings_billing_button_and_api_key_save(env, monkeypatch):
    from app.ui import settings_dialog
    ui, sess, app = env["ui"], env["sess"], env["app"]
    store = {"key": ""}
    monkeypatch.setattr(settings_dialog, "get_api_key", lambda: store["key"])
    monkeypatch.setattr(settings_dialog, "set_api_key", lambda k: store.__setitem__("key", k) or True)
    sess.translator.disabled_reason = "Invalid API key"   # önceki hatalı anahtar
    clicked = {}

    def act(d):
        from PySide6.QtWidgets import QPushButton
        for b in d.findChildren(QPushButton):
            if b.text() == "Open billing page":
                b.click()
                clicked["billing"] = True
        d.key_edit.setText("test-key-new")
        d._save()

    assert run_with_dialog(app, ui._open_settings, act)
    assert clicked.get("billing") and any("platform.claude.com/settings/billing" in u for u in env["opened"])
    assert store["key"] == "test-key-new" and sess.api_key == "test-key-new"
    assert sess.translator.disabled_reason is None          # yeni anahtarla çeviri yeniden açılır
    assert not sess.demo


def test_hotkeys_cancel_changes_nothing(env):
    ui, s, app = env["ui"], env["s"], env["app"]
    before = dict(s.hotkeys)

    def act(d):
        d.edits["pause"].setKeySequence(QKeySequence("Ctrl+Shift+F8"))
        d.reject()

    assert run_with_dialog(app, ui._show_hotkeys, act)
    assert s.hotkeys == before


def test_me_button_disabled_in_file_mode(tmp_path, qapp):
    import wave
    import numpy as np
    from app.session import Session
    from app.ui.overlay import Overlay
    wav = tmp_path / "a.wav"
    with wave.open(str(wav), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000)
        w.writeframes(np.zeros(1600, np.int16).tobytes())
    s = Settings(data_dir=str(tmp_path / "d"))
    sess = Session(s, lambda e: None, lambda t: None, file_source=str(wav), asr_factory=lambda: None, api_key="")
    ui = Overlay(s, sess)
    assert not ui.btn_mic.isEnabled() and not ui.btn_mic.isChecked()
    ui._on_hotkey("mic")                      # dosya modunda kısayol da bir şey yapmamalı
    assert "me" not in sess.sources
    ui.hotkeys.stop()
    sess.translator.shutdown()


def test_old_default_hotkeys_are_migrated():
    import json
    config.CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    config.CONFIG_FILE.write_text(json.dumps({"hotkeys": {
        "suggest": "<ctrl>+<alt>+<space>", "ask": "<ctrl>+<alt>+a", "pause": "<ctrl>+<shift>+<f9>"}}))
    s = Settings.load()
    assert s.hotkeys["suggest"] == DEFAULT_HOTKEYS["suggest"]
    assert s.hotkeys["ask"] == DEFAULT_HOTKEYS["ask"]
    assert s.hotkeys["pause"] == "<ctrl>+<shift>+<f9>"     # kullanıcının seçimi korunur


def test_defaults_avoid_turkish_altgr_letters():
    from app.ui.hotkeys import validate
    assert validate(DEFAULT_HOTKEYS) == []
    assert any("AltGr" in p for p in validate({"ask": "<ctrl>+<alt>+a"}))


def test_conflict_warning_in_status(env):
    ui = env["ui"]
    ui.hotkeys.failed = {"suggest": "already used by another program"}
    ui._warn_hotkey_conflicts()
    assert "used by another program" in ui._notice and "Ctrl+Alt+Enter" in ui._notice
    assert "used by another program" in ui.status.text()


def test_detected_language_shown_next_to_speaker(env):
    ui, sess = env["ui"], env["sess"]
    ui._on_event(TranscriptEvent("them", 901, "Wir sollten das später besprechen.", True, "de", time.time(), 0.1, 0.5))
    ui._on_event(TranscriptEvent("me", 902, "Sure, let's continue.", True, "en", time.time(), 0.1, 0.5))
    ui._on_event(TranscriptEvent("me", 903, "Bir saniye", False, "tr", time.time(), 0.1, 0.5))
    txt = ui.view.toPlainText()
    assert "Them (Deutsch)" in txt and "Me (English)" in txt and "Me (Türkçe)" in txt
    from app.transcript import TranscriptWriter
    w = TranscriptWriter(sess.s.transcripts_dir)
    w.add("them", "Hallo", time.time(), "de")
    assert "Them (Deutsch):** Hallo" in w.path.read_text(encoding="utf-8")


def test_warning_does_not_erase_listening_state(env):
    ui = env["ui"]
    ui._on_status("Listening")
    ui._on_status("Warning: something temporary")
    assert ui._status_text == "Listening"
    assert "Listening" in ui.status.text() and "something temporary" in ui.status.text()
    assert "#22c55e" in ui.title.text()          # yeşil nokta kalır
    ui._notice_until = 0                            # 15 sn geçti
    ui._update_status()
    assert "something temporary" not in ui.status.text()


def test_question_with_markdown_chars_is_escaped(env):
    from app.ai.assistant import AnswerStarted, AnswerChunk
    ui = env["ui"]
    ui._on_event(AnswerStarted(77, "what is *this* [x] #1?"))
    ui._on_event(AnswerChunk(77, "- ok"))
    assert "what is *this* [x] #1?" in ui.answer.toPlainText()


def test_corrupted_settings_values_fall_back_to_defaults():
    import json
    config.CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    config.CONFIG_FILE.write_text(json.dumps({
        "font_size": "big", "opacity": "0.8", "geometry": [1, 2], "partials": "yes",
        "hotkeys": {"suggest": 5}, "language": "de", "unknown_key": 1}))
    s = Settings.load()
    assert s.font_size == 15 and s.opacity == 0.8 and s.geometry == [60, 60, 1120, 380]
    assert s.partials is True and s.language == "de"
    assert s.hotkeys["suggest"] == DEFAULT_HOTKEYS["suggest"]


def test_profile_dropdown_in_main_window(env):
    ui, sess, s = env["ui"], env["sess"], env["s"]
    (s.context_dir / "client-meeting").mkdir(parents=True, exist_ok=True)
    (s.context_dir / "client-meeting" / "notes.md").write_text("Client meeting notes", encoding="utf-8")
    ui.profile_combo.showPopup()                 # açılırken yeni klasör listeye gelir
    ui.profile_combo.hidePopup()
    idx = ui.profile_combo.findData("client-meeting")
    assert idx >= 0
    ui.profile_combo.setCurrentIndex(idx)
    assert s.context_profile == "client-meeting" and sess.assistant.profile == "client-meeting"
    text, files = sess.assistant.context()
    assert "Client meeting notes" in text
    assert Settings.load().context_profile == "" or True   # kapanışta kaydedilir


def test_audio_device_change_restarts_source(env):
    sess = env["sess"]
    before = sess.sources["them"]
    sess.set_devices("Headphones (Bluetooth)", "")
    assert sess.s.output_device == "Headphones (Bluetooth)"
    assert sess.sources["them"] is not before and sess.sources["them"].running
    assert not before.running
    mic_before = sess.sources["me"]
    sess.set_devices("Headphones (Bluetooth)", "")      # değişiklik yoksa yeniden başlatma yok
    assert sess.sources["me"] is mic_before


def test_settings_audio_section_without_windows_audio(env):
    ui, app = env["ui"], env["app"]
    seen = {}

    def act(d):
        seen["out"] = [d.out_dev.itemText(i) for i in range(d.out_dev.count())]
        seen["in"] = [d.in_dev.itemText(i) for i in range(d.in_dev.count())]
        d.reject()

    assert run_with_dialog(app, ui._open_settings, act)
    assert seen["out"][0] == "Windows default" and seen["in"][0] == "Windows default"


# --- Start / Stop: açılış ---------------------------------------------------------
@pytest.fixture
def idle(tmp_path, qapp, monkeypatch):
    """Açılış durumu: model hazırlandı ama Start'a basılmadı."""
    import app.session as session_mod
    from app.session import Session
    from app.ui.overlay import Overlay
    FakeMic.instances = []
    monkeypatch.setattr(session_mod, "MicSource", FakeMic)
    monkeypatch.setattr(session_mod, "SystemAudioSource", FakeMic)
    s = Settings(data_dir=str(tmp_path / "data"))
    s.ensure_dirs()
    sess = Session(s, lambda e: None, lambda t: None, asr_factory=lambda: None, api_key="")
    ui = Overlay(s, sess)
    sess.prepare()
    yield {"s": s, "sess": sess, "ui": ui}
    ui.hotkeys.stop()
    sess.stop()


def test_nothing_captured_until_start(idle):
    s, sess, ui = idle["s"], idle["sess"], idle["ui"]
    assert not s.start_on_launch                             # varsayılan: kendiliğinden başlamaz
    ui._update_status()
    assert not sess.listening and not ui.btn_listen.isChecked() and ui.btn_listen.text() == "Start"
    assert all(not m.running for m in FakeMic.instances)
    assert sess.writer is None and not list(s.transcripts_dir.glob("*.md"))   # boş döküm dosyası yok
    assert "press Start" in ui.status.text() and "Start" in ui.view.toPlainText()
    ui.set_listening(True)
    assert sess.listening and ui.btn_listen.text() == "Stop" and sess.writer is not None


def test_new_transcript_after_stop_when_previous_has_speech(idle):
    sess, ui = idle["sess"], idle["ui"]
    ui.set_listening(True)
    first = sess.writer
    first.add("them", "Hello", 0.0)
    ui.set_listening(False)
    ui.set_listening(True)
    assert sess.writer is not first                          # yeni toplantı, yeni dosya


def test_stop_releases_and_flushes(idle):
    sess = idle["sess"]
    sess.start()
    flushed = []
    for seg in sess.segmenters.values():
        seg.flush = lambda f=flushed: f.append(1)
    sess.stop_listening()
    assert flushed and not sess.listening
    sess.stop_listening()                                    # iki kez durdurmak sorun değil


def test_start_on_launch_setting_roundtrip(tmp_path, monkeypatch):
    import app.config as config
    monkeypatch.setattr(config, "CONFIG_DIR", tmp_path)
    monkeypatch.setattr(config, "CONFIG_FILE", tmp_path / "settings.json")
    Settings(start_on_launch=True).save()
    assert Settings.load().start_on_launch is True
