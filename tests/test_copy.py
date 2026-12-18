"""Altyazıyı seçip kopyalama (0.4.4) ve önerinin hız/kesilme ayarları."""

from __future__ import annotations

import time
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QGuiApplication, QMouseEvent, QTextCursor
from PySide6.QtWidgets import QApplication

import app.config as config
from app.asr.transcriber import TranscriptEvent
from app.config import Settings


@pytest.fixture(autouse=True)
def isolated_config(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "CONFIG_DIR", tmp_path / "cfg")
    monkeypatch.setattr(config, "CONFIG_FILE", tmp_path / "cfg" / "settings.json")


@pytest.fixture
def ui(tmp_path):
    app = QApplication.instance() or QApplication([])
    from app.ui.overlay import Overlay
    s = Settings(data_dir=str(tmp_path / "data"), translate_to="tr")
    w = Overlay(s, None)
    w.resize(900, 400)
    w.show()
    app.processEvents()
    yield w
    w.hotkeys.stop()
    w.close()


def say(ui, utt_id, text, ch="them", final=True):
    ui._on_event(TranscriptEvent(ch, utt_id, text, final, "en", time.time(), 0.1, 0.5))


def select(view, start, end):
    c = QTextCursor(view.document())
    c.setPosition(start)
    c.setPosition(end, QTextCursor.KeepAnchor)
    view.setTextCursor(c)


def test_selection_survives_new_speech(ui):
    say(ui, 1, "First sentence here.")
    say(ui, 2, "Second sentence here.")
    doc = ui.view.toPlainText()
    start = doc.index("First")
    select(ui.view, start, start + len("First sentence"))
    say(ui, 3, "Third sentence arrives while selected.")
    say(ui, 4, "partial words", final=False)               # ara metin de yeniden çizdirir
    assert ui.view.textCursor().selectedText() == "First sentence"
    assert "Third sentence" in ui.view.toPlainText()


def test_render_waits_while_dragging(ui):
    say(ui, 1, "Hello there.")
    vp = ui.view.viewport()
    pos = QPointF(10, 10)
    press = QMouseEvent(QEvent.MouseButtonPress, pos, pos, Qt.LeftButton, Qt.LeftButton, Qt.NoModifier)
    ui.view.mousePressEvent(press)
    say(ui, 2, "Arrives during drag.")
    assert "Arrives during drag" not in ui.view.toPlainText()  # seçim bozulmasın diye bekliyor
    release = QMouseEvent(QEvent.MouseButtonRelease, pos, pos, Qt.LeftButton, Qt.NoButton, Qt.NoModifier)
    ui.view.mouseReleaseEvent(release)
    assert "Arrives during drag" in ui.view.toPlainText()     # bırakınca hemen çizildi
    assert vp is ui.view.viewport()


def test_copy_is_plain_text(ui):
    say(ui, 1, "Copy me please.")
    ui.translations[1] = "Beni kopyala lütfen."
    ui._render()
    ui.view.selectAll()
    md = ui.view.createMimeDataFromSelection()
    text = md.text()
    assert "Copy me please." in text and "Beni kopyala" in text
    assert not md.hasHtml() and " " not in text and " " not in text


def test_copy_sentence_from_line_under_mouse(ui):
    say(ui, 1, "Alpha line.")
    say(ui, 2, "Beta line.", ch="me")
    ui.translations[2] = "Beta satırı."
    ui._render()
    doc = ui.view.document()
    block = doc.findBlockByNumber(1)
    rect = doc.documentLayout().blockBoundingRect(block)
    pos = QPoint(int(rect.x() + 5), int(rect.y() + rect.height() / 2) - ui.view.verticalScrollBar().value())
    row = ui.view.row_at(pos)
    assert row["text"] == "Beta line."
    ui.view.copy_text(row["text"])
    assert QGuiApplication.clipboard().text() == "Beta line."
    whole = ui.view.whole_text()
    assert whole == "Them: Alpha line.\nMe: Beta line.\n  Beta satırı."


def test_partial_and_empty_rows_are_not_copyable(ui):
    assert ui.view.rows == [None] and ui.view.whole_text() == ""   # "Waiting for speech" bilgisi
    say(ui, 1, "still talking", final=False)
    assert ui.view.rows == [None]


# --- Öneri: hız ve kesilme -------------------------------------------------------
def test_suggestion_request_uses_low_effort_and_room_for_thinking():
    from app.ai.assistant import AnswerAssistant
    from app.ai.claude import CostTracker
    a = AnswerAssistant(lambda: None, CostTracker(), lambda e: None)
    req = a.build_request([("Them", "What is the timeline?")])
    assert req["output_config"] == {"effort": "low"}
    assert req["max_tokens"] >= 2000


def test_translation_request_uses_low_effort(tmp_path):
    from app.ai.claude import CostTracker
    from app.ai.translator import Translator
    tr = Translator(lambda: None, lambda e: None, lambda s: None, CostTracker(), target="tr")
    try:
        req = tr.build_request("Hello", "tr", [])
    finally:
        tr.shutdown()
    assert req["output_config"] == {"effort": "low"} and req["max_tokens"] >= 1000


class _Stream:
    def __init__(self, chunks, stop):
        self.text_stream = iter(chunks)
        self.stop = stop

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def get_final_message(self):
        return SimpleNamespace(stop_reason=self.stop,
                               usage=SimpleNamespace(input_tokens=10, output_tokens=4000,
                                                     cache_creation_input_tokens=0, cache_read_input_tokens=0))


def _run_answer(chunks, stop):
    from app.ai.assistant import AnswerAssistant, AnswerChunk, AnswerDone
    from app.ai.claude import CostTracker
    events = []
    client = SimpleNamespace(messages=SimpleNamespace(stream=lambda **r: _Stream(chunks, stop)))
    a = AnswerAssistant(lambda: client, CostTracker(), events.append)
    a.request([("Them", "Question?")])
    end = time.time() + 3
    while time.time() < end and not any(isinstance(e, AnswerDone) for e in events):
        time.sleep(0.02)
    text = "".join(e.text for e in events if isinstance(e, AnswerChunk))
    done = next(e for e in events if isinstance(e, AnswerDone))
    return text, done


def test_answer_cut_by_token_limit_is_marked():
    text, done = _run_answer(["- First point\n", "- Second po"], "max_tokens")
    assert text.endswith(" …") and done.error == ""


def test_answer_with_no_text_reports_error():
    text, done = _run_answer([], "max_tokens")
    assert text == "" and "ran out of room" in done.error


def test_refusal_is_reported():
    _, done = _run_answer([], "refusal")
    assert "declined" in done.error


def test_selection_does_not_grow_when_earlier_lines_change(ui):
    """Kullanıcının bildirdiği hata: seçim varken yeni konuşma/çeviri gelince seçim büyüyordu."""
    for i in range(1, 6):
        say(ui, i, f"Sentence number {i} is here.")
    doc = ui.view.toPlainText()
    start = doc.index("Sentence number 4")
    select(ui.view, start, start + len("Sentence number 4"))
    # Üstteki satırlara çeviri gelir, alta yeni konuşma ve ara metin gelir
    ui.translations[1] = "Birinci cümle burada, oldukça uzun bir çeviri metni."
    ui.translations[2] = "İkinci cümle."
    ui._render()
    say(ui, 6, "A brand new sentence arrives.")
    say(ui, 7, "still speaking", final=False)
    assert ui.view.textCursor().selectedText() == "Sentence number 4"


def test_selection_dropped_when_sentence_scrolls_out(ui):
    say(ui, 1, "Old line.")
    say(ui, 2, "Newer line.")
    start = ui.view.toPlainText().index("Old line")
    select(ui.view, start, start + 3)
    ui.finals.popleft()                       # en eski cümle listeden düştü (300 satır sınırı)
    ui._render()
    assert not ui.view.textCursor().hasSelection()   # yanlış bir yeri seçmektense seçimi bırak


def test_selected_line_stays_in_place_on_screen(ui):
    for i in range(1, 30):
        say(ui, i, f"Line {i} of a long meeting.")
    sb = ui.view.verticalScrollBar()
    sb.setValue(sb.maximum() // 2)
    QApplication.processEvents()
    pos = ui.view.cursorForPosition(QPoint(10, 40)).position()
    select(ui.view, pos, pos + 4)
    before = ui.view.cursorRect(ui.view.textCursor()).y()
    ui.translations[1] = "Çok uzun bir çeviri " * 10           # üstte yükseklik değişti
    ui._render()
    after = ui.view.cursorRect(ui.view.textCursor()).y()
    assert abs(after - before) <= 4


# --- Sağ tık → Suggest --------------------------------------------------------------
def test_suggest_about_builds_focused_question(ui, monkeypatch):
    asked = []
    monkeypatch.setattr(ui, "_suggest", lambda q="": asked.append(q))
    ui.suggest_about("What is the   budget\nfor phase two?", "Them")
    ui.suggest_about("We finish in March.", "Me")
    ui.suggest_about("timeline and budget", "")
    assert asked[0] == 'Suggest a reply to what Them said: "What is the budget for phase two?"'
    assert asked[1].startswith('I said: "We finish in March."')
    assert asked[2] == 'Suggest a reply to this part of the conversation: "timeline and budget"'
    ui.suggest_about("x" * 3000, "Them")
    assert len(asked[3]) < 1600 and asked[3].endswith('…"')


def test_context_menu_has_suggest_actions(ui):
    say(ui, 1, "Could you summarise the results?")
    start = ui.view.toPlainText().index("Could")
    select(ui.view, start, start + len("Could you summarise"))
    doc = ui.view.document()
    rect = doc.documentLayout().blockBoundingRect(doc.findBlockByNumber(0))
    pos = QPoint(int(rect.x() + 5), int(rect.y() + rect.height() / 2))
    asked = []
    ui.view.on_suggest = lambda text, spk: asked.append((text, spk))
    menu = ui.view.build_menu(pos)
    acts = {a.text(): a for a in menu.actions() if a.text()}
    assert [a.text() for a in menu.actions() if a.text()][:2] == [
        "Suggest a reply to the selected text", "Suggest a reply to this sentence"]
    acts["Suggest a reply to this sentence"].trigger()
    acts["Suggest a reply to the selected text"].trigger()
    assert asked == [("Could you summarise the results?", "Them"), ("Could you summarise", "")]


def test_menu_without_selection_or_line(ui):
    menu = ui.view.build_menu(QPoint(5, 5))                  # boş alan / bilgi satırı
    acts = {a.text(): a for a in menu.actions() if a.text()}
    assert "Suggest a reply to the selected text" not in acts
    assert not acts["Suggest a reply to this sentence"].isEnabled()
    assert not acts["Copy this sentence"].isEnabled()


# --- Öneri kalitesi: Fast / Balanced ---------------------------------------------------
@pytest.mark.parametrize("effort, room", [("low", 4000), ("medium", 8000)])
def test_suggestion_quality_sets_effort_and_room(effort, room):
    from app.ai.assistant import AnswerAssistant
    from app.ai.claude import CostTracker
    a = AnswerAssistant(lambda: None, CostTracker(), lambda e: None, effort=effort)
    req = a.build_request([("Them", "Q?")])
    assert req["output_config"] == {"effort": effort} and req["max_tokens"] == room


def test_unknown_effort_falls_back_to_fast():
    from app.ai.assistant import AnswerAssistant
    from app.ai.claude import CostTracker
    a = AnswerAssistant(lambda: None, CostTracker(), lambda e: None, effort="turbo")
    assert a.effort == "low"


def test_effort_setting_defaults_and_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "CONFIG_DIR", tmp_path)
    monkeypatch.setattr(config, "CONFIG_FILE", tmp_path / "settings.json")
    assert Settings().answer_effort == "low"
    Settings(answer_effort="medium").save()
    assert Settings.load().answer_effort == "medium"


@pytest.mark.parametrize("effort, room", [("low", 1500), ("medium", 4000)])
def test_translation_quality_sets_effort_and_room(effort, room):
    from app.ai.claude import CostTracker
    from app.ai.translator import Translator
    tr = Translator(lambda: None, lambda e: None, lambda s: None, CostTracker(), target="tr", effort=effort)
    try:
        req = tr.build_request("Hello there", "tr", [])
    finally:
        tr.shutdown()
    assert req["output_config"] == {"effort": effort} and req["max_tokens"] == room


def test_translation_effort_default_and_fallback(tmp_path, monkeypatch):
    from app.ai.claude import CostTracker
    from app.ai.translator import Translator
    assert Settings().translation_effort == "low"
    tr = Translator(lambda: None, lambda e: None, lambda s: None, CostTracker(), target="tr", effort="ultra")
    tr.shutdown()
    assert tr.effort == "low"


# --- Toplantı dili sabitse öneri o dilde -------------------------------------------------
def _system(meeting, native=""):
    from app.ai.assistant import AnswerAssistant
    from app.ai.claude import CostTracker
    a = AnswerAssistant(lambda: None, CostTracker(), lambda e: None, native=native, meeting_language=meeting)
    return a.build_request([("Them", "Projenin takvimi nedir?")])["system"][0]["text"]


def test_fixed_meeting_language_is_stated():
    text = _system("tr")
    assert "The meeting is held in Turkish" in text and "always write the points in Turkish" in text
    assert "in the language the meeting is held in" not in text


def test_auto_meeting_language_is_inferred():
    text = _system("auto")
    assert "in the language the meeting is held in" in text and "The meeting is held in" not in text


def test_no_gist_line_when_meeting_is_already_in_translation_language():
    assert 'starting with "Turkish:"' not in _system("tr", native="tr")
    assert 'starting with "Turkish:"' in _system("en", native="tr")
    assert 'starting with "Turkish:"' in _system("auto", native="tr")


def test_session_passes_meeting_language(tmp_path, monkeypatch):
    import app.session as session_mod
    from app.session import Session

    class Src:
        name = "x"
        description = ""

        def __init__(self, *a):
            pass

        def start(self, cb):
            pass

        def stop(self):
            pass
    monkeypatch.setattr(session_mod, "MicSource", Src)
    monkeypatch.setattr(session_mod, "SystemAudioSource", Src)
    s = Settings(data_dir=str(tmp_path / "d"), language="tr")
    sess = Session(s, lambda e: None, lambda t: None, asr_factory=lambda: None, api_key="")
    try:
        assert sess.assistant.meeting_language == "tr"
        sess.set_language("de")
        assert sess.assistant.meeting_language == "de"
    finally:
        sess.translator.shutdown()


def test_suggestion_prompt_forbids_coaching_lines():
    """Kullanıcının gördüğü sorun: "Honest, safe answer for me:", "Keep it light… hand the turn back"."""
    text = _system("auto")
    assert "say out loud exactly as written" in text
    for phrase in ('"I can say…"', '"Honest answer:"', '"Keep it light"', '"Turn it back:"', '"Say you like…"'):
        assert phrase in text                                   # açıkça yasaklanmış
    assert "suggest an honest, safe way to answer" not in text  # yorumu tetikleyen eski kural gitti
    assert "truthfully say in general terms" in text


# --- Takip modu: altyazıya tıklayınca dur, dışarı tıklayınca en alta in (0.4.11) --------------
def _fill(ui, n=40):
    for i in range(1, n + 1):
        say(ui, i, f"Line number {i} of a long meeting transcript.")
    QApplication.processEvents()


def _bottom(ui):
    sb = ui.view.verticalScrollBar()
    return sb.value() >= sb.maximum() - 4


def test_click_in_transcript_pauses_and_new_lines_do_not_scroll(ui):
    from PySide6.QtTest import QTest
    _fill(ui)
    assert ui.view.follow and _bottom(ui)
    QTest.mouseClick(ui.view.viewport(), Qt.LeftButton, Qt.NoModifier, QPoint(20, 20))
    assert not ui.view.follow and ui.view._jump.isVisible()        # "↓ Latest" çıktı
    value = ui.view.verticalScrollBar().value()
    say(ui, 99, "A new line while I am reading.")
    assert ui.view.verticalScrollBar().value() == value             # yerinde kaldı


def test_click_elsewhere_in_window_resumes_following(ui):
    from PySide6.QtTest import QTest
    _fill(ui)
    QTest.mouseClick(ui.view.viewport(), Qt.LeftButton, Qt.NoModifier, QPoint(20, 20))
    start = ui.view.toPlainText().index("Line number 3")
    select(ui.view, start, start + 10)
    QTest.mouseClick(ui.answer.viewport(), Qt.LeftButton, Qt.NoModifier, QPoint(10, 10))   # öneri paneli
    assert ui.view.follow and not ui.view.has_selection() and _bottom(ui)
    assert not ui.view._jump.isVisible()
    say(ui, 100, "The newest line.")
    assert _bottom(ui)                                               # takip sürüyor


def test_focus_leaving_window_resumes_but_context_menu_does_not(ui):
    from PySide6.QtGui import QFocusEvent
    _fill(ui)
    ui.view.pause_follow()
    start = ui.view.toPlainText().index("Line number 5")
    select(ui.view, start, start + 10)
    ui.view.focusOutEvent(QFocusEvent(QEvent.FocusOut, Qt.PopupFocusReason))       # sağ tık menüsü
    assert not ui.view.follow and ui.view.has_selection()
    ui.view.focusOutEvent(QFocusEvent(QEvent.FocusOut, Qt.ActiveWindowFocusReason))  # masaüstüne tıklandı
    assert ui.view.follow and not ui.view.has_selection() and _bottom(ui)


def test_scrolling_up_pauses_and_back_to_bottom_resumes(ui):
    _fill(ui)
    sb = ui.view.verticalScrollBar()
    sb.setValue(sb.maximum() // 3)                 # kullanıcı yukarı kaydırdı
    assert not ui.view.follow
    sb.setValue(sb.maximum())                      # kendisi en alta indi
    assert ui.view.follow and not ui.view._jump.isVisible()


def test_jump_button_resumes(ui):
    _fill(ui)
    ui.view.pause_follow()
    ui.view.verticalScrollBar().setValue(0)
    say(ui, 200, "Something new.")
    assert ui.view._jump.isVisible()
    ui.view._jump.click()
    assert ui.view.follow and _bottom(ui) and not ui.view._jump.isVisible()


def test_new_speech_does_not_pause_following(ui):
    """Yeniden çizimin kendisi (programatik kaydırma) takibi bozmasın."""
    _fill(ui, 60)
    for i in range(61, 70):
        say(ui, i, "more", final=False)
        say(ui, i, f"Final line {i}.")
    assert ui.view.follow and _bottom(ui)


def test_title_not_cut_in_narrow_window(ui):
    ui.resize(900, 300)
    QApplication.processEvents()
    assert ui.title.width() >= ui.title.sizeHint().width()


def test_right_click_while_scrolled_up_keeps_position(ui, monkeypatch):
    """Kullanıcının bildirdiği hata: yukarı kaydırılmışken sağ tık listeyi en alta indiriyordu
    (Windows'ta menü açılırken odak kaybı "pencere değişti" nedeniyle geliyor)."""
    from PySide6.QtGui import QContextMenuEvent, QFocusEvent
    from PySide6.QtWidgets import QMenu
    _fill(ui)
    sb = ui.view.verticalScrollBar()
    sb.setValue(sb.maximum() // 3)                         # tekerlekle yukarı kaydırdı
    value = sb.value()

    def fake_show(menu, *a):                               # menü açıkken Windows'un gönderdiği olay
        assert isinstance(menu, QMenu)
        ui.view.focusOutEvent(QFocusEvent(QEvent.FocusOut, Qt.ActiveWindowFocusReason))
        say(ui, 300, "New speech while the menu is open.")
    monkeypatch.setattr(ui.view, "_show_menu", fake_show)
    pos = QPoint(20, 20)
    ui.view.contextMenuEvent(QContextMenuEvent(QContextMenuEvent.Mouse, pos, ui.view.mapToGlobal(pos)))
    assert not ui.view.follow and sb.value() == value     # yerinde kaldı
    assert not ui.view.menu_open


def test_lines_do_not_move_under_open_menu_at_bottom(ui, monkeypatch):
    _fill(ui)
    sb = ui.view.verticalScrollBar()
    seen = {}

    def fake_show(menu, *a):
        seen["before"] = sb.value()
        say(ui, 301, "New speech while the menu is open at the bottom.")
        seen["after"] = sb.value()
    monkeypatch.setattr(ui.view, "_show_menu", fake_show)
    pos = QPoint(20, 20)
    from PySide6.QtGui import QContextMenuEvent
    ui.view.contextMenuEvent(QContextMenuEvent(QContextMenuEvent.Mouse, pos, ui.view.mapToGlobal(pos)))
    assert seen["after"] == seen["before"]                 # menünün altındaki satır kaymadı


def test_stays_exactly_at_bottom_when_layout_grows_later(ui):
    """Kullanıcının bildirdiği hata: dışarı tıklayınca en alta iniyor ama bir cümle geride kalıyordu."""
    _fill(ui)
    sb = ui.view.verticalScrollBar()
    sb.setValue(0)                                          # yukarı kaydırdı
    ui.view.resume_follow()                                 # dışarı tıkladı
    for i in range(400, 410):
        say(ui, i, "Another sentence that keeps the meeting going for a while.")
        ui.translations[i] = "Toplantıyı bir süre daha sürdüren başka bir cümle."
        ui._render()
        QApplication.processEvents()
        assert sb.value() == sb.maximum(), i
    ui.resize(ui.width() - 200, ui.height())                # daralınca satırlar uzar, alan büyür
    QApplication.processEvents()
    assert sb.value() == sb.maximum()


def test_paused_view_is_not_pinned_when_range_changes(ui):
    _fill(ui)
    sb = ui.view.verticalScrollBar()
    sb.setValue(sb.maximum() // 2)
    value = sb.value()
    say(ui, 500, "Grows the document.")
    QApplication.processEvents()
    assert not ui.view.follow and sb.value() == value


def test_right_press_forwarded_to_parent_does_not_resume(ui):
    """Günlükten bulunan gerçek sebep: altyazı sağ tuşa basmayı işlemeyip üst kutuya iletiyor;
    üst kutuya gelen bu olay "dışarı tıklandı" sanılıp liste en alta iniyordu."""
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QMouseEvent
    _fill(ui)
    sb = ui.view.verticalScrollBar()
    sb.setValue(sb.maximum() // 3)
    value = sb.value()
    parent = ui.view.parentWidget()
    inside_global = QPointF(ui.view.mapToGlobal(QPoint(30, 30)))
    local = QPointF(parent.mapFromGlobal(inside_global.toPoint()))
    ev = QMouseEvent(QEvent.MouseButtonPress, local, inside_global, Qt.RightButton, Qt.RightButton, Qt.NoModifier)
    QApplication.sendEvent(parent, ev)                     # Windows'ta olduğu gibi üst kutuya ulaştı
    assert not ui.view.follow and sb.value() == value      # yerinde kaldı


def test_real_click_outside_still_resumes(ui):
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QMouseEvent
    _fill(ui)
    ui.view.pause_follow()
    target = ui.answer.viewport()
    g = QPointF(target.mapToGlobal(QPoint(10, 10)))
    ev = QMouseEvent(QEvent.MouseButtonPress, QPointF(10, 10), g, Qt.RightButton, Qt.RightButton, Qt.NoModifier)
    QApplication.sendEvent(target, ev)
    assert ui.view.follow and _bottom(ui)
