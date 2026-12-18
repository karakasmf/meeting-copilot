"""Ana pencere: her zaman üstte, yarı saydam.

Sol panel: canlı altyazı + her cümlenin altında çevirisi.
Sağ panel: yapay zekâ cevap önerisi ve Claude'a soru sorma kutusu.
"""

from __future__ import annotations

import html
import time
from collections import deque
from datetime import datetime

from PySide6.QtCore import QEvent, QObject, QPoint, QRectF, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QFont, QKeySequence, QPainter, QPainterPath, QShortcut
from PySide6.QtWidgets import (
    QComboBox, QHBoxLayout, QLabel, QLineEdit, QSizeGrip, QSplitter, QTextBrowser, QToolButton,
    QVBoxLayout, QWidget,
)

from ..ai.assistant import EFFORT_SHORT, AnswerChunk, AnswerDone, AnswerStarted
from ..ai.claude import MODEL_CHOICES
from ..ai.translator import TranslationEvent
from ..asr.transcriber import TranscriptEvent
from ..config import DEFAULT_HOTKEYS, Settings
from ..languages import LANGUAGES, SOURCE_CHOICES, fallback_target, name_of, native_name
from .answer_format import answer_html
from .hotkeys import GlobalHotkeys, HotkeysDialog, pretty
from .transcript_view import TranscriptView
from .winutil import bring_to_front, set_capture_excluded

COLORS = {"them": "#7dd3fc", "me": "#fcd34d"}
LABELS = {"them": "Them", "me": "Me"}
TRANSLATION_COLOR = "#86efac"
OPACITY_STEPS = [1.0, 0.92, 0.8, 0.65]
MODEL_SHORT = {mid: label.split(" —")[0].replace("Claude ", "") for mid, label in MODEL_CHOICES}


class _RefreshingCombo(QComboBox):
    """Açılırken listesini yenileyen açılır menü (yeni profil klasörleri hemen görünsün)."""

    def __init__(self, parent, on_popup):
        super().__init__(parent)
        self._on_popup = on_popup

    def showPopup(self):
        self._on_popup()
        super().showPopup()


class Bridge(QObject):
    """Arka plan iş parçacıklarından arayüze güvenli olay aktarımı."""

    event = Signal(object)
    status = Signal(str)


STYLE = """
QWidget#root { background: transparent; }
QLabel { color: #e5e7eb; }
QLabel#title { font-weight: 600; color: #f9fafb; }
QLabel#status { color: #9ca3af; }
QLabel#panel { color: #9ca3af; font-weight: 600; }
QLabel#badge { color: #9ca3af; }
QToolButton {
    color: #e5e7eb; background: rgba(255,255,255,0.06); border: 1px solid rgba(255,255,255,0.10);
    border-radius: 6px; padding: 2px 8px; min-height: 20px;
}
QToolButton:hover { background: rgba(255,255,255,0.14); }
QToolButton:checked { background: rgba(125,211,252,0.25); border-color: rgba(125,211,252,0.6); }
QToolButton#close:hover { background: rgba(239,68,68,0.6); }
QToolButton#listen { color: #86efac; border-color: rgba(34,197,94,0.6); font-weight: 600; }
QToolButton#listen:checked { color: #fca5a5; background: rgba(239,68,68,0.20); border-color: rgba(239,68,68,0.6); }
QToolButton#suggest { background: rgba(37,99,235,0.55); border-color: rgba(96,165,250,0.8); color: white; }
QToolButton#suggest:hover { background: rgba(37,99,235,0.8); }
QComboBox {
    color: #e5e7eb; background: rgba(255,255,255,0.06); border: 1px solid rgba(255,255,255,0.10);
    border-radius: 6px; padding: 1px 6px; min-height: 20px;
}
QComboBox:hover { background: rgba(255,255,255,0.14); }
QComboBox::drop-down { border: none; width: 14px; }
QComboBox QAbstractItemView {
    color: #e5e7eb; background: #1f2229; selection-background-color: #374151; border: 1px solid #374151;
}
QLineEdit {
    color: #f3f4f6; background: rgba(255,255,255,0.06); border: 1px solid rgba(255,255,255,0.12);
    border-radius: 6px; padding: 4px 8px;
}
QLabel#arrow { color: #9ca3af; }
QTextBrowser { background: transparent; border: none; color: #f3f4f6; }
QWidget#rightPanel { background: rgba(255,255,255,0.03); border-radius: 8px; }
QSplitter::handle { background: rgba(255,255,255,0.08); width: 2px; margin: 4px 4px; }
QScrollBar:vertical { background: transparent; width: 8px; }
QScrollBar::handle:vertical { background: rgba(255,255,255,0.18); border-radius: 4px; min-height: 24px; }
QScrollBar::add-line, QScrollBar::sub-line { height: 0; }
"""


class Overlay(QWidget):
    def __init__(self, settings: Settings, session=None):
        super().__init__()
        self.s = settings
        self.session = session
        self.bridge = Bridge()
        self.bridge.event.connect(self._on_event)
        self.bridge.status.connect(self._on_status)

        self.finals: deque[dict] = deque(maxlen=300)
        self.partials: dict[str, tuple[int, str, str]] = {}   # kanal → (cümle no, metin, dil)
        self.translations: dict[int, str] = {}
        self.latencies: deque[float] = deque(maxlen=10)
        self._status_text = "Starting…"      # kalıcı durum (Listening, Loading model…)
        self._notice = ""                     # geçici uyarı/hata
        self._notice_until = 0.0
        self._drag_pos: QPoint | None = None
        self._last_target = settings.translate_to if settings.translate_to != "off" else fallback_target()
        self._answer_req = 0
        self._answer_text = ""
        self._answer_question = ""
        self._answer_footer = ""

        self.setObjectName("root")
        self.setWindowTitle("Meeting Copilot")
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setStyleSheet(STYLE)
        self.setMinimumSize(760, 180)
        x, y, w, h = settings.geometry
        self.setGeometry(x, y, max(w, 900), max(h, 260))
        self._ensure_on_screen()
        self.setWindowOpacity(settings.opacity)
        self._build()
        self._render()
        self._render_answer()

        self.hotkeys = GlobalHotkeys(settings.hotkeys, self)
        self.hotkeys.triggered.connect(self._on_hotkey)
        self.hotkeys.start()
        QTimer.singleShot(3000, self._warn_hotkey_conflicts)
        QShortcut(QKeySequence("F1"), self, activated=self._show_hotkeys)
        QShortcut(QKeySequence("Esc"), self, activated=self._stop_answer)

        from .tray import Tray
        self.tray = Tray(self)

        self._tick = QTimer(self)
        self._tick.timeout.connect(self._update_status)
        self._tick.start(500)

    # ------------------------------------------------------------------
    def _btn(self, text: str, tip: str, slot, checkable=False, checked=False, name="") -> QToolButton:
        b = QToolButton(self)
        b.setText(text)
        b.setToolTip(tip)
        b.setCheckable(checkable)
        b.setChecked(checked)
        b.setCursor(Qt.PointingHandCursor)
        if name:
            b.setObjectName(name)
        b.clicked.connect(slot)
        return b

    def _combo(self, choices, current: str, tip: str, slot) -> QComboBox:
        c = QComboBox(self)
        for code, label in choices:
            c.addItem(label, code)
        idx = c.findData(current)
        c.setCurrentIndex(idx if idx >= 0 else 0)
        c.setToolTip(tip)
        c.setCursor(Qt.PointingHandCursor)
        c.currentIndexChanged.connect(lambda _: slot(c.currentData()))
        return c

    def _hk(self, action: str) -> str:
        combo = self.s.hotkeys.get(action, "")
        return f" ({pretty(combo)})" if combo else ""

    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(14, 10, 14, 8)
        root.setSpacing(6)

        head = QHBoxLayout()
        head.setSpacing(6)
        self.title = QLabel("● Meeting Copilot")
        self.title.setObjectName("title")
        head.addWidget(self.title)
        head.addSpacing(4)
        self.btn_listen = self._btn("Start", self._listen_tip(), self._toggle_listen, checkable=True, name="listen")
        head.addWidget(self.btn_listen)
        head.addSpacing(8)
        on = self.s.translate_to != "off"
        self.btn_translate = self._btn("Translate", self._translate_tip(), self._translate_toggled,
                                       checkable=True, checked=on)
        head.addWidget(self.btn_translate)
        self.src_combo = self._combo(SOURCE_CHOICES, self.s.language,
                                     "Meeting language (Them). Your own language (Me) is set in ⚙ Settings.",
                                     self._source_changed)
        self.dst_combo = self._combo(LANGUAGES, self._last_target,
                                     "Translate into (choosing a language turns translation on)",
                                     self._target_changed)
        self._dim_target(not on)
        arrow = QLabel("→")
        arrow.setObjectName("arrow")
        head.addWidget(self.src_combo)
        head.addWidget(arrow)
        head.addWidget(self.dst_combo)
        head.addStretch(1)
        self.btn_mic = self._btn("Me", "Transcribe my own voice (microphone)" + self._hk("mic"),
                                 self._toggle_mic, checkable=True, checked=self.s.capture_mic)
        self.btn_mic.setEnabled(bool(self.session and self.session.can_use_mic))
        if self.session and "me" not in self.session.sources:
            self.btn_mic.setChecked(False)
        head.addWidget(self.btn_mic)
        head.addWidget(self._btn("A−", "Smaller text", lambda: self._font(-1)))
        head.addWidget(self._btn("A+", "Bigger text", lambda: self._font(+1)))
        head.addWidget(self._btn("◐", "Opacity", self._cycle_opacity))
        head.addWidget(self._btn("Clear", "Clear the screen (the transcript file is kept)", self._clear))
        head.addWidget(self._btn("Transcripts", "Open the transcripts folder", self._open_transcripts))
        head.addWidget(self._btn("Hotkeys", "Show and change hotkeys (F1)", self._show_hotkeys))
        head.addWidget(self._btn("⚙", "Settings: API key, models, context files, spending", self._open_settings))
        head.addWidget(self._btn("✕", "Close", self.close, name="close"))
        root.addLayout(head)

        # --- Gövde: sol altyazı/çeviri, sağ cevap önerisi ---
        self.splitter = QSplitter(Qt.Horizontal, self)
        self.splitter.setChildrenCollapsible(True)

        left = QWidget(self)
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 4, 0)
        ll.setSpacing(2)
        self.left_title = QLabel("LIVE TRANSCRIPT")
        self.left_title.setObjectName("panel")
        ll.addWidget(self.left_title)
        self.view = TranscriptView(left)
        self.view.translation_of = lambda row: self.translations.get(row["id"], "")
        self.view.label_of = lambda row: LABELS.get(row["ch"], row["ch"])
        self.view.released.connect(self._render_if_pending)
        from PySide6.QtWidgets import QApplication
        if QApplication.instance() is not None:          # altyazı dışına tıklanınca takibe dön
            QApplication.instance().installEventFilter(self)
        self.view.on_suggest = self.suggest_about
        self._render_pending = False
        ll.addWidget(self.view, 1)

        right = QWidget(self)
        right.setObjectName("rightPanel")
        right.setAttribute(Qt.WA_StyledBackground, True)
        rl = QVBoxLayout(right)
        rl.setContentsMargins(10, 6, 10, 8)
        rl.setSpacing(4)
        rh = QHBoxLayout()
        t = QLabel("SUGGESTED ANSWER")
        t.setObjectName("panel")
        rh.addWidget(t)
        rh.addStretch(1)
        self.model_badge = QLabel("")
        self.model_badge.setObjectName("badge")
        rh.addWidget(self.model_badge)
        self.profile_combo = _RefreshingCombo(right, lambda: self._fill_profiles())
        self.profile_combo.setToolTip("Context profile: which documents Claude uses for suggestions "
                                      "(_general is always included)")
        self.profile_combo.setCursor(Qt.PointingHandCursor)
        self._fill_profiles()
        self.profile_combo.currentIndexChanged.connect(self._profile_changed)
        rh.addWidget(self.profile_combo)
        rl.addLayout(rh)
        self.answer = QTextBrowser(right)
        self.answer.setOpenLinks(False)
        rl.addWidget(self.answer, 1)
        ask = QHBoxLayout()
        self.ask_edit = QLineEdit(right)
        self.ask_edit.setPlaceholderText("Ask Claude about this meeting…  (Enter)" + self._hk("ask"))
        self.ask_edit.returnPressed.connect(self._ask)
        ask.addWidget(self.ask_edit, 1)
        self.btn_suggest = self._btn("Suggest", "Suggest an answer to the latest question" + self._hk("suggest"),
                                     lambda: self._suggest(), name="suggest")
        ask.addWidget(self.btn_suggest)
        rl.addLayout(ask)

        self.splitter.addWidget(left)
        self.splitter.addWidget(right)
        self.splitter.setStretchFactor(0, 3)
        self.splitter.setStretchFactor(1, 2)
        self.splitter.setSizes(self.s.splitter)
        root.addWidget(self.splitter, 1)

        foot = QHBoxLayout()
        self.status = QLabel("")
        self.status.setObjectName("status")
        self.status.setTextFormat(Qt.RichText)
        from PySide6.QtWidgets import QSizePolicy
        self.status.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)  # uzun mesaj pencereyi genişletmesin
        self.status.setMinimumWidth(1)        # her platformda: metnin uzunluğu en küçük pencere genişliğini belirlemesin
        foot.addWidget(self.status, 1)
        grip = QSizeGrip(self)
        grip.setFixedSize(14, 14)
        foot.addWidget(grip, 0, Qt.AlignBottom | Qt.AlignRight)
        root.addLayout(foot)
        self._apply_font()
        self._update_badge()

    def _ensure_on_screen(self) -> None:
        """Kayıtlı konum artık hiçbir ekranda değilse (monitör çıkarıldı vb.) pencereyi ana ekrana al."""
        from PySide6.QtGui import QGuiApplication
        g = self.frameGeometry()
        screens = QGuiApplication.screens()
        if any(sc.availableGeometry().intersects(g) for sc in screens):
            return
        primary = QGuiApplication.primaryScreen()
        if primary is None:
            return
        avail = primary.availableGeometry()
        w, h = min(g.width(), avail.width()), min(g.height(), avail.height())
        self.setGeometry(avail.x() + 40, avail.y() + 40, w, h)

    def showEvent(self, e):
        super().showEvent(e)
        self.title.ensurePolished()                     # stil (kalın yazı) uygulandıktan sonra ölç
        self.title.setMinimumWidth(self.title.sizeHint().width())   # dar pencerede başlık kesilmesin
        if self.s.hide_from_capture:
            set_capture_excluded(self, True)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 12, 12)
        p.fillPath(path, QColor(17, 19, 24, 235))
        p.setPen(QColor(255, 255, 255, 30))
        p.drawPath(path)

    # Pencereyi sürükleyerek taşıma
    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._drag_pos = e.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, e):
        if self._drag_pos is not None and e.buttons() & Qt.LeftButton:
            self.move(e.globalPosition().toPoint() - self._drag_pos)

    def mouseReleaseEvent(self, e):
        self._drag_pos = None

    # ------------------------------------------------------------------
    # Üst çubuk işlemleri
    def _apply_font(self) -> None:
        f = QFont(self.font())
        f.setPointSize(self.s.font_size)
        self.view.setFont(f)
        f2 = QFont(self.font())
        f2.setPointSize(max(9, self.s.font_size - 1))
        self.answer.setFont(f2)
        self._render()
        self._render_answer()

    def _font(self, d: int) -> None:
        self.s.font_size = max(9, min(36, self.s.font_size + d))
        self._apply_font()

    def _cycle_opacity(self) -> None:
        cur = min(range(len(OPACITY_STEPS)), key=lambda i: abs(OPACITY_STEPS[i] - self.windowOpacity()))
        self.s.opacity = OPACITY_STEPS[(cur + 1) % len(OPACITY_STEPS)]
        self.setWindowOpacity(self.s.opacity)

    def _listen_tip(self) -> str:
        return "Start / stop listening" + self._hk("pause")

    def _translate_tip(self) -> str:
        return "Translation on / off" + self._hk("translate")

    def set_listening(self, on: bool) -> None:
        """Dinlemeyi başlat/durdur (düğme, kısayol, tepsi menüsü ve açılışta otomatik başlatma)."""
        if self.session:
            if on:
                on = self.session.start()      # hiçbir ses kaynağı açılamadıysa False; hata durum satırında
            else:
                self.session.stop_listening()
        self._sync_listen_button(on)
        self._render()
        self._update_status()

    @property
    def is_listening(self) -> bool:
        return bool(self.session and self.session.listening)

    def _sync_listen_button(self, on: bool) -> None:
        self.btn_listen.setChecked(on)
        self.btn_listen.setText("Stop" if on else "Start")

    def _toggle_listen(self) -> None:
        self.set_listening(self.btn_listen.isChecked())

    def _toggle_mic(self) -> None:
        on = self.btn_mic.isChecked()
        if self.session and not self.session.set_channel_enabled("me", on) and on:
            self.btn_mic.setChecked(False)  # mikrofon başlatılamadı; hata durum satırında
            on = False
        self.s.capture_mic = on
        if not on:
            self.partials.pop("me", None)
            self._render()

    def _source_changed(self, code: str) -> None:
        self.s.language = code
        if self.session:
            self.session.set_language(code)

    def _apply_target(self, code: str) -> None:
        self.s.translate_to = code
        if self.session:
            self.session.set_translate_to(code)
        self._update_status()

    def _dim_target(self, dim: bool) -> None:
        """Çeviri kapalıyken dil menüsü soluk görünür ama açılabilir kalır."""
        self.dst_combo.setStyleSheet("color: #6b7280;" if dim else "")

    def _target_changed(self, code: str) -> None:
        self._last_target = code
        if not self.btn_translate.isChecked():      # dil seçmek = çeviriyi istemek
            self.btn_translate.setChecked(True)
            self._dim_target(False)
        self._apply_target(code)

    def _translate_toggled(self) -> None:
        on = self.btn_translate.isChecked()
        self._dim_target(not on)
        self._apply_target(self._last_target if on else "off")

    def set_translation(self, code: str) -> None:
        """Ayarlar/sihirbaz gibi dışarıdan gelen çeviri dili ("off" = kapalı)."""
        if code != "off":
            self._last_target = code
            self.dst_combo.blockSignals(True)
            self.dst_combo.setCurrentIndex(max(0, self.dst_combo.findData(code)))
            self.dst_combo.blockSignals(False)
        self.btn_translate.setChecked(code != "off")
        self._dim_target(code == "off")
        self._apply_target(code)

    def _toggle_translation(self) -> None:
        self.btn_translate.toggle()
        self._translate_toggled()

    def _clear(self) -> None:
        self.finals.clear()
        self.partials.clear()
        self.translations.clear()
        self._answer_req = 0
        self._answer_text = self._answer_question = self._answer_footer = ""
        if self.session:
            self.session.assistant.cancel()
        self._render()
        self._render_answer()

    def _open_transcripts(self) -> None:
        self.s.transcripts_dir.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.s.transcripts_dir)))

    def _toggle_window(self) -> None:
        if self.isVisible():
            self.hide()
        else:
            self.show()
            self.raise_()

    def _warn_hotkey_conflicts(self) -> None:
        failed = [pretty(self.s.hotkeys.get(a, "")) for a in self.hotkeys.failed]
        if failed:
            self._on_status("Warning: hotkey " + ", ".join(failed) +
                            " is used by another program — change it in Hotkeys")

    def _show_hotkeys(self) -> None:
        dlg = HotkeysDialog(self.s.hotkeys, self.hotkeys.global_ok, self, defaults=DEFAULT_HOTKEYS,
                            failed=self.hotkeys.failed)
        if self.s.hide_from_capture:
            dlg.show()
            set_capture_excluded(dlg, True)
        if dlg.exec() and dlg.result_mapping is not None:
            self.s.hotkeys = dlg.result_mapping
            self.s.save()
            self.hotkeys.stop()
            self.hotkeys = GlobalHotkeys(self.s.hotkeys, self)
            self.hotkeys.triggered.connect(self._on_hotkey)
            self.hotkeys.start()
            self._warn_hotkey_conflicts()
            self.btn_listen.setToolTip(self._listen_tip())
            self.btn_translate.setToolTip(self._translate_tip())
            self.btn_mic.setToolTip("Transcribe my own voice (microphone)" + self._hk("mic"))
            self.btn_suggest.setToolTip("Suggest an answer to the latest question" + self._hk("suggest"))
            self.ask_edit.setPlaceholderText("Ask Claude about this meeting…  (Enter)" + self._hk("ask"))

    def _open_settings(self) -> None:
        from .settings_dialog import SettingsDialog
        old_key = self.session.api_key if self.session else None
        dlg = SettingsDialog(self.s, self, ledger=self.session.ledger if self.session else None,
                             session_cost=self.session.cost if self.session else None,
                             asr_info=self.session.asr_info if self.session else "")
        accepted = dlg.exec()
        if dlg.run_wizard:
            self.open_wizard()
            return
        if not accepted:
            return
        if self.session:
            if dlg.saved_key is not None and dlg.saved_key != old_key:
                self.session.set_api_key(dlg.saved_key)
            self.session.set_demo(self.s.demo_mode)
            self.session.set_translation_model(self.s.translation_model)
            self.session.set_translation_effort(self.s.translation_effort)
            self.session.set_answer_model(self.s.answer_model)
            self.session.set_answer_effort(self.s.answer_effort)
            self.session.set_my_language(self.s.my_language)
            if hasattr(dlg, "new_output_device"):
                self.session.set_devices(dlg.new_output_device, dlg.new_input_device)
            self.session.set_context(self.s.context_folder, self.s.context_profile)
        set_capture_excluded(self, self.s.hide_from_capture)
        self._update_badge()
        self._update_status()
        if dlg.restart_requested:
            self.restart()

    def open_wizard(self) -> None:
        from .wizard import SetupWizard
        old_key = self.session.api_key if self.session else None
        dlg = SetupWizard(self.s, self)
        if self.s.hide_from_capture:
            dlg.show()
            set_capture_excluded(dlg, True)
        if not dlg.exec():
            return
        # Seçimleri ana pencereye ve çalışan oturuma uygula
        self.src_combo.setCurrentIndex(max(0, self.src_combo.findData(self.s.language)))
        self.set_translation(self.s.translate_to)
        if self.session:
            self.session.set_language(self.s.language)
            self.session.set_my_language(self.s.my_language)
            if dlg.saved_key is not None and dlg.saved_key != old_key:
                self.session.set_api_key(dlg.saved_key)
            self.session.set_demo(self.s.demo_mode)
        set_capture_excluded(self, self.s.hide_from_capture)
        self._update_badge()
        self._update_status()

    def restart(self) -> None:
        """Programı kapatıp yeniden açar (ör. GPU kütüphaneleri indirildikten sonra)."""
        from PySide6.QtWidgets import QApplication
        app = QApplication.instance()
        if app is not None:
            app.setProperty("restart_requested", True)
        self.close()

    def _on_hotkey(self, action: str) -> None:
        if action == "suggest":
            self._suggest()
        elif action == "ask":
            bring_to_front(self)
            self.ask_edit.setFocus(Qt.ShortcutFocusReason)
            self.ask_edit.selectAll()
        elif action == "pause":
            self.set_listening(not self.is_listening)
        elif action == "translate":
            self._toggle_translation()
        elif action == "mic" and self.btn_mic.isEnabled():
            self.btn_mic.toggle()
            self._toggle_mic()
        elif action == "toggle_window":
            self._toggle_window()

    # ------------------------------------------------------------------
    # Cevap önerisi
    def _update_badge(self) -> None:
        self.model_badge.setText(MODEL_SHORT.get(self.s.answer_model, self.s.answer_model) + " · " +
                                 EFFORT_SHORT.get(self.s.answer_effort, self.s.answer_effort))
        self._fill_profiles()

    def _fill_profiles(self) -> None:
        from ..ai.context import list_profiles
        combo = self.profile_combo
        combo.blockSignals(True)
        combo.clear()
        combo.addItem("Profile: _general only", "")
        for p in list_profiles(self.s.context_dir):
            combo.addItem(f"Profile: {p}", p)
        idx = combo.findData(self.s.context_profile)
        if idx < 0 and self.s.context_profile:
            combo.addItem(f"Profile: {self.s.context_profile} (missing)", self.s.context_profile)
            idx = combo.count() - 1
        combo.setCurrentIndex(max(0, idx))
        combo.blockSignals(False)

    def _profile_changed(self) -> None:
        profile = self.profile_combo.currentData() or ""
        self.s.context_profile = profile
        if self.session:
            self.session.set_context(self.s.context_folder, profile)

    def _suggest(self, question: str = "") -> None:
        if not self.isVisible():
            self.show()
            self.raise_()
        if self.session:
            self.session.suggest(question)

    def suggest_about(self, text: str, speaker: str = "") -> None:
        """Sağ tık → bu cümleye/seçili metne cevap önerisi."""
        text = " ".join(text.split())
        if len(text) > 1500:
            text = text[:1500] + "…"
        if speaker == LABELS["me"]:
            q = f'I said: "{text}". Suggest how I could continue or clarify this.'
        elif speaker:
            q = f'Suggest a reply to what {speaker} said: "{text}"'
        else:
            q = f'Suggest a reply to this part of the conversation: "{text}"'
        self._suggest(q)

    def _ask(self) -> None:
        q = self.ask_edit.text().strip()
        if not q:
            self._suggest()
            return
        self.ask_edit.clear()
        self._suggest(q)

    def _stop_answer(self) -> None:
        if self.session:
            self.session.assistant.cancel()

    def _render_answer(self) -> None:
        if not self._answer_req:
            keys = pretty(self.s.hotkeys.get("suggest", "")) or "Suggest"
            self.answer.setHtml(
                "<p style='color:#6b7280'>When someone asks you a question, press "
                f"<b style='color:#9ca3af'>{html.escape(keys)}</b> (or <b style='color:#9ca3af'>Suggest</b>). "
                "Claude reads the last few minutes of the conversation and your context files, and drafts "
                "talking points here.<br><br>You can also type a request below, e.g. "
                "<i>“how do I explain the budget briefly?”</i></p>")
            return
        parts = []
        if self._answer_question:
            parts.append(f"<p style='color:#9ca3af;font-style:italic;font-size:small'>"
                         f"Q: {html.escape(self._answer_question)}</p>")
        if self._answer_text:
            gist = name_of(self.s.translate_to) if self.s.translate_to != "off" else ""
            parts.append(answer_html(self._answer_text, gist))   # söylenecekler beyaz, yönergeler soluk
        else:
            parts.append("<p style='color:#6b7280;font-style:italic'>Thinking…</p>")
        if self._answer_footer:
            parts.append(f"<p><small><span style='color:#6b7280'>{html.escape(self._answer_footer)}</span></small></p>")
        sb = self.answer.verticalScrollBar()
        pos = sb.value()
        self.answer.setHtml("".join(parts))
        sb.setValue(pos)  # cevabın başı görünür kalsın; kullanıcı kaydırdıysa yerinde dursun

    # ------------------------------------------------------------------
    # Olaylar
    def _on_event(self, ev) -> None:
        if isinstance(ev, TranscriptEvent):
            if ev.is_final:
                p = self.partials.get(ev.channel)
                if p and p[0] == ev.utt_id:
                    del self.partials[ev.channel]
                if ev.text:
                    self.finals.append({"ch": ev.channel, "text": ev.text, "ts": ev.wall_start, "id": ev.utt_id,
                                        "lang": ev.language})
                    self.latencies.append(ev.latency_s)
            elif ev.text:
                self.partials[ev.channel] = (ev.utt_id, ev.text, ev.language)
            self._render()
        elif isinstance(ev, TranslationEvent):
            self.translations[ev.utt_id] = ev.text
            if len(self.translations) > 400:
                for k in sorted(self.translations)[:100]:
                    del self.translations[k]
            self._render()
        elif isinstance(ev, AnswerStarted):
            self._answer_req = ev.req_id
            self._answer_text = ""
            self._answer_question = ev.question
            self._answer_footer = ""
            self._render_answer()
        elif isinstance(ev, AnswerChunk):
            if ev.req_id == self._answer_req:
                self._answer_text += ev.text
                self._render_answer()
        elif isinstance(ev, AnswerDone):
            if ev.req_id == self._answer_req:
                if ev.error:
                    self._answer_footer = f"⚠ {ev.error}"
                else:
                    self._answer_footer = f"first words in {ev.latency_first_s:.1f} s · ${ev.cost:.4f}"
                self._render_answer()

    def _on_status(self, text: str) -> None:
        if text.startswith(("Warning", "Error")) and "model could not be loaded" not in text:
            self._notice = text
            self._notice_until = time.monotonic() + 15
        else:
            self._status_text = text
            if text.startswith("Error"):      # model hatası kalıcıdır
                self._notice, self._notice_until = text, float("inf")
        self._update_status()

    def _update_status(self) -> None:
        notice = self._notice if time.monotonic() < self._notice_until else ""
        sess = self.session
        listening = bool(sess and sess.listening)
        if self.btn_listen.isChecked() != listening:      # oturum başka yerden başlatıldı/durdu
            self._sync_listen_button(listening)
        shown = self._status_text
        if not listening and shown in ("Listening", "", "Starting…"):   # model yükleme durumu görünür kalır
            shown = "Stopped — press Start to listen"
        parts = [html.escape(shown)]
        if notice and notice != self._status_text:
            parts.insert(0, f"<span style='color:#fca5a5'>{html.escape(notice)}</span>")
        if sess and getattr(sess, "demo", False):
            parts.insert(0, "<span style='color:#fcd34d'>DEMO MODE — no requests to Claude</span>")
        if sess and sess.asr_info:
            parts.append(sess.asr_info)
        if self.latencies:
            parts.append(f"latency ~{sum(self.latencies) / len(self.latencies):.1f} s")
        if sess:
            q = sess.transcriber.pending()
            if q > 2:
                parts.append(f"queue {q}")
            if self.s.translate_to != "off" and not sess.has_api_key:
                parts.append("translation: add API key in ⚙")
            elif sess.translator.disabled_reason:
                parts.append(html.escape(f"translation stopped: {sess.translator.disabled_reason}"))
            if sess.cost.calls or self.s.monthly_limit_usd or self.s.session_limit_usd:
                spent = f"spent ${sess.cost.total:.4f} this session"
                if self.s.monthly_limit_usd > 0:
                    spent += f" · ${sess.ledger.this_month:.2f} / ${self.s.monthly_limit_usd:.2f} this month"
                ratio = sess.budget_ratio()
                if ratio >= 1:
                    spent = f"<span style='color:#fca5a5'>{spent} — limit reached, AI paused</span>"
                elif ratio >= 0.8:
                    spent = f"<span style='color:#fcd34d'>{spent}</span>"
                parts.append(spent)
        err = self._status_text.startswith("Error")
        self.status.setStyleSheet(f"color: {'#fca5a5' if err else '#9ca3af'};")
        self.status.setText("  ·  ".join(parts))
        live = listening and self._status_text == "Listening"
        self.title.setText(("<span style='color:#22c55e'>●</span>" if live else
                            "<span style='color:#6b7280'>●</span>") + " Meeting Copilot")
        self.title.setMinimumWidth(self.title.sizeHint().width())   # dar pencerede kesilmesin
        if getattr(self, "tray", None):
            import re as _re
            self.tray.set_tooltip("Meeting Copilot — " + _re.sub(r"<[^>]+>", "", "  ·  ".join(parts[:2])))
        tgt = self.s.translate_to
        self.left_title.setText("LIVE TRANSCRIPT" + ("" if tgt == "off" else f"  +  TRANSLATION ({tgt.upper()})"))

    def _render_if_pending(self) -> None:
        if self._render_pending:
            self._render()

    def _render(self) -> None:
        if self.view.selecting:            # fareyle seçim sürüyor: bırakınca çiz
            self._render_pending = True
            return
        self._render_pending = False
        rows, items = [], []
        for f in self.finals:
            rows.append(self._row(f["ch"], html.escape(f["text"]), f["ts"], partial=False,
                                  translation=self.translations.get(f["id"], ""), lang=f.get("lang", "")))
            items.append(f)
        for ch, (_, text, lang) in sorted(self.partials.items()):
            rows.append(self._row(ch, html.escape(text) + " …", time.time(), partial=True, lang=lang))
            items.append(None)
        if not rows:
            if self.session and not self.session.listening:
                rows.append("<p style='color:#6b7280'>Press <b>Start</b> to begin listening" +
                            html.escape(self._hk("pause")) + ". Meeting audio from your "
                            "speakers/headphones will appear here.</p>")
            else:
                rows.append("<p style='color:#6b7280'>Waiting for speech… Meeting audio from your "
                            "speakers/headphones will appear here.</p>")
            items.append(None)
        self.view.set_rows_html("".join(rows), items)

    @staticmethod
    def _row(ch: str, text: str, ts: float, partial: bool, translation: str = "", lang: str = "") -> str:
        color = COLORS.get(ch, "#e5e7eb")
        label = LABELS.get(ch, ch)
        if lang:
            label += f" <span style='font-weight:400'>({html.escape(native_name(lang))})</span>"
        t = datetime.fromtimestamp(ts).strftime("%H:%M")
        body = f"<span style='color:#9ca3af;font-style:italic'>{text}</span>" if partial else text
        tr = (f"<br><span style='color:{TRANSLATION_COLOR}'>{html.escape(translation)}</span>"
              if translation else "")
        return (f"<p style='margin:0 0 7px 0'>"
                f"<span style='color:{color};font-weight:600'>{label}</span> "
                f"<span style='color:#6b7280;font-size:small'>{t}</span><br>{body}{tr}</p>")

    # ------------------------------------------------------------------
    def eventFilter(self, obj, ev):
        """Pencerede altyazı dışında bir yere (öneri paneli, düğmeler, menüler) tıklanınca altyazı yeniden
        en alttaki yeni satırları takip eder. Masaüstüne tıklamayı TranscriptView.focusOutEvent yakalar."""
        if ev.type() == QEvent.MouseButtonPress and isinstance(obj, QWidget):
            view = getattr(self, "view", None)
            if view is not None and not view.menu_open and obj.window() is self:
                # Olayı alan öğeye değil, farenin yerine bak: altyazının işlemediği tıklamalar (ör. sağ tuş)
                # üst kutulara iletilir; onlar "dışarı tıklandı" sayılmamalı.
                inside = view.rect().contains(view.mapFromGlobal(ev.globalPosition().toPoint()))
                if not inside:
                    view.resume_follow(f"click on {type(obj).__name__} {obj.objectName()!r}")
        return False

    def closeEvent(self, e):
        g = self.geometry()
        self.s.geometry = [g.x(), g.y(), g.width(), g.height()]
        self.s.splitter = list(self.splitter.sizes())
        self.s.save()
        self.hotkeys.stop()
        if getattr(self, "tray", None):
            self.tray.hide()
        if self.session:
            self.session.stop()
        super().closeEvent(e)
        from PySide6.QtWidgets import QApplication
        app = QApplication.instance()
        if app is not None:
            app.quit()
