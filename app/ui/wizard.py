"""İlk açılış sihirbazı: diller, Claude API anahtarı, bağlam dosyaları, gizlilik ve harcama limiti.

İlk açılışta bir kez gösterilir; Ayarlar → "Run setup wizard…" ya da tepsi menüsünden yeniden açılabilir.
"""

from __future__ import annotations

import threading

from PySide6.QtCore import QObject, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDoubleSpinBox, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton,
    QVBoxLayout, QWizard, QWizardPage,
)

from ..ai.claude import test_connection
from ..ai.context import GENERAL
from ..ai.keys import get_api_key, set_api_key
from ..config import Settings
from ..languages import SOURCE_CHOICES, TARGET_CHOICES, suggested_target
from .hotkeys import pretty

KEYS_URL = "https://platform.claude.com/settings/keys"
BILLING_URL = "https://platform.claude.com/settings/billing"

STYLE = """
QWizard, QWizardPage, QWidget { background: #16181d; color: #e5e7eb; }
QLabel { color: #e5e7eb; }
QLabel#hint { color: #9ca3af; }
QLineEdit, QComboBox, QDoubleSpinBox {
    color: #f3f4f6; background: #22252c; border: 1px solid #374151; border-radius: 6px; padding: 4px 8px;
}
QComboBox QAbstractItemView { color: #e5e7eb; background: #1f2229; selection-background-color: #374151; }
QPushButton {
    color: #e5e7eb; background: #2a2e36; border: 1px solid #3f4652; border-radius: 6px; padding: 5px 12px;
}
QPushButton:hover { background: #343944; }
QCheckBox { color: #e5e7eb; spacing: 8px; }
QCheckBox::indicator { width: 16px; height: 16px; border: 1px solid #9ca3af; border-radius: 3px; background: #22252c; }
QCheckBox::indicator:checked { background: #2563eb; border-color: #60a5fa; image: url(CHECK_SVG); }
"""


def _hint(text: str) -> QLabel:
    lab = QLabel(text)
    lab.setObjectName("hint")
    lab.setWordWrap(True)
    lab.setOpenExternalLinks(True)
    return lab


def _combo(choices, current: str) -> QComboBox:
    c = QComboBox()
    for code, label in choices:
        c.addItem(label, code)
    c.setCurrentIndex(max(0, c.findData(current)))
    return c


class _Sig(QObject):
    tested = Signal(bool, str)


class SetupWizard(QWizard):
    def __init__(self, settings: Settings, parent=None):
        super().__init__(parent)
        self.s = settings
        self.saved_key: str | None = None
        self.setWindowTitle("Welcome to Meeting Copilot")
        self.setWindowFlag(Qt.WindowStaysOnTopHint, True)
        self.setWizardStyle(QWizard.ModernStyle)
        self.setOption(QWizard.NoBackButtonOnStartPage, True)
        from ..paths import resource_path
        self.setStyleSheet(STYLE.replace("CHECK_SVG", resource_path("assets", "check.svg").as_posix()))
        self.resize(640, 520)
        self._sig = _Sig()
        self._sig.tested.connect(self._on_tested)
        for page in (self._welcome(), self._languages(), self._claude(), self._context(), self._privacy(),
                     self._done()):
            self.addPage(page)

    # ------------------------------------------------------------------
    def _page(self, title: str, subtitle: str) -> tuple[QWizardPage, QVBoxLayout]:
        p = QWizardPage()
        p.setTitle(title)
        p.setSubTitle(subtitle)
        lay = QVBoxLayout(p)
        lay.setSpacing(10)
        return p, lay

    @staticmethod
    def _text(html: str) -> QLabel:
        lab = QLabel(html)
        lab.setWordWrap(True)
        lab.setTextFormat(Qt.RichText)
        return lab

    def _welcome(self) -> QWizardPage:
        p, lay = self._page("Welcome to Meeting Copilot", "Live captions, translation and suggested answers.")
        lay.addWidget(self._text(
            "<p>Meeting Copilot helps you follow online meetings — Zoom, Teams, Meet or any other app:</p>"
            "<ul>"
            "<li><b>Live captions</b> of what others say (<i>Them</i>) and what you say (<i>Me</i>)</li>"
            "<li><b>Translation</b> under each sentence</li>"
            "<li><b>Suggested answers</b> when someone asks you a question</li>"
            "</ul>"))
        lay.addWidget(_hint("Captions run on this computer: your audio never leaves it and they are free. "
                            "Translation and suggestions use your own Claude API key (optional). "
                            "This setup takes about a minute; you can change everything later in ⚙ Settings."))
        lay.addStretch(1)
        return p

    def _languages(self) -> QWizardPage:
        p, lay = self._page("Languages", "You can also change these at the top-left of the main window.")
        form = QFormLayout()
        self.meeting_lang = _combo(SOURCE_CHOICES, self.s.language)
        self.my_lang = _combo(SOURCE_CHOICES, self.s.my_language)
        target = self.s.translate_to
        if not self.s.first_run_done and target == "off":
            target = suggested_target()   # ilk kurulum: sistem dili İngilizce değilse onu öner
        self.target_lang = _combo(TARGET_CHOICES, target)
        form.addRow("Meeting language (Them):", self.meeting_lang)
        form.addRow("My language (Me):", self.my_lang)
        form.addRow("Translate into:", self.target_lang)
        lay.addLayout(form)
        lay.addWidget(_hint("Choose a fixed language when you know it — captions are faster and more stable. "
                            "Choose Auto when several languages may be spoken."))
        lay.addStretch(1)
        return p

    def _claude(self) -> QWizardPage:
        p, lay = self._page("Claude API key (optional)",
                            "Needed for translation and suggested answers. Captions work without it.")
        lay.addWidget(_hint(
            f'1. Add credits at <a style="color:#7dd3fc" href="{BILLING_URL}">platform.claude.com → Billing</a> '
            "(separate from a claude.ai subscription).<br>"
            f'2. Create a key at <a style="color:#7dd3fc" href="{KEYS_URL}">platform.claude.com → API Keys</a> '
            "and paste it below."))
        row = QHBoxLayout()
        self.key_edit = QLineEdit(get_api_key())
        self.key_edit.setEchoMode(QLineEdit.Password)
        self.key_edit.setPlaceholderText("sk-ant-…   (leave empty to skip)")
        row.addWidget(self.key_edit, 1)
        self.test_btn = QPushButton("Test")
        self.test_btn.clicked.connect(self._test)
        row.addWidget(self.test_btn)
        lay.addLayout(row)
        self.test_result = QLabel("")
        self.test_result.setWordWrap(True)
        lay.addWidget(self.test_result)
        self.demo = QCheckBox("No key yet — use demo mode to see where translation\nand suggestions appear (free)")
        self.demo.setChecked(self.s.demo_mode)
        lay.addWidget(self.demo)
        lay.addWidget(_hint("The key is stored in Windows Credential Manager. A typical one-hour meeting "
                            "costs about $0.30–0.40 with the recommended models."))
        lay.addStretch(1)
        return p

    def _context(self) -> QWizardPage:
        p, lay = self._page("Context files (optional)",
                            "Documents Claude uses to draft answers that sound like you.")
        lay.addWidget(self._text(
            "<p>Put a few short documents into the <b>_general</b> folder — they are used in every meeting:</p>"
            "<ul><li>your CV</li><li>a 3–4 sentence introduction of yourself</li>"
            "<li>short summaries of your projects or papers</li></ul>"
            "<p>For a specific meeting, create a folder next to <b>_general</b> (e.g. <i>client-meeting</i>) and pick it "
            "as the <b>Profile</b> in the main window.</p>"))
        b = QPushButton("Open context folder")
        b.clicked.connect(self._open_context)
        lay.addWidget(b, 0, Qt.AlignLeft)
        folder = _hint(f"Folder: {self.s.context_dir}  ·  Supported: .md .txt .pdf .docx")
        folder.setTextInteractionFlags(Qt.TextSelectableByMouse)
        lay.addWidget(folder)
        lay.addStretch(1)
        return p

    def _privacy(self) -> QWizardPage:
        p, lay = self._page("Privacy and spending", "You can change these later in ⚙ Settings.")
        self.hide_capture = QCheckBox("Hide the Meeting Copilot window when I share my screen")
        self.hide_capture.setChecked(self.s.hide_from_capture)
        lay.addWidget(self.hide_capture)
        lay.addWidget(_hint("Zoom, Teams, Meet and screen recorders will not see the window; you still do."))
        row = QHBoxLayout()
        row.addWidget(QLabel("Monthly spending limit  $"))
        self.monthly = QDoubleSpinBox()
        self.monthly.setRange(0, 10000)
        self.monthly.setDecimals(2)
        self.monthly.setSpecialValueText("no limit")
        self.monthly.setValue(self.s.monthly_limit_usd or 5.0)
        row.addWidget(self.monthly)
        row.addStretch(1)
        lay.addLayout(row)
        lay.addWidget(_hint("When the limit is reached, translation and suggestions pause; captions keep working."))
        lay.addStretch(1)
        return p

    def _done(self) -> QWizardPage:
        p, lay = self._page("You're ready", "Press Finish to start.")
        hk = self.s.hotkeys
        lay.addWidget(self._text(
            "<p>When your meeting begins, press <b>Start</b> in the main window; nothing is captured "
            "before that. <b>Translate</b> next to it turns translation on and off.</p>"
            "<p>The Meeting Copilot window stays on top of your meeting. Most useful hotkeys "
            "(they work even while Zoom/Teams is in front):</p>"
            f"<p><b>{pretty(hk.get('suggest', ''))}</b> — suggest an answer to the latest question<br>"
            f"<b>{pretty(hk.get('ask', ''))}</b> — ask Claude something<br>"
            f"<b>{pretty(hk.get('pause', ''))}</b> — start / stop listening<br>"
            f"<b>{pretty(hk.get('toggle_window', ''))}</b> — show / hide the window</p>"
            "<p>All hotkeys: <b>Hotkeys</b> button or <b>F1</b>. The tray icon (bottom-right of the taskbar) "
            "also shows and hides the window.</p>"
            "<p>Use headphones, so your speakers don't leak into your microphone.</p>"))
        lay.addStretch(1)
        return p

    # ------------------------------------------------------------------
    def _open_context(self) -> None:
        self.s.ensure_dirs()
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.s.context_dir / GENERAL)))

    def _test(self) -> None:
        key = self.key_edit.text().strip()
        self.test_btn.setEnabled(False)
        self.test_result.setStyleSheet("color:#9ca3af")
        self.test_result.setText("Testing…")
        model = self.s.translation_model
        threading.Thread(target=lambda: self._sig.tested.emit(*test_connection(key, model)), daemon=True).start()

    def _on_tested(self, ok: bool, msg: str) -> None:
        self.test_btn.setEnabled(True)
        self.test_result.setStyleSheet(f"color:{'#86efac' if ok else '#fca5a5'}")
        self.test_result.setText(("✓ " if ok else "✗ ") + msg)
        if ok:
            self.demo.setChecked(False)

    def accept(self) -> None:
        s = self.s
        s.language = self.meeting_lang.currentData()
        s.my_language = self.my_lang.currentData()
        s.translate_to = self.target_lang.currentData()
        key = self.key_edit.text().strip()
        if key != get_api_key() and set_api_key(key):
            self.saved_key = key
        s.demo_mode = self.demo.isChecked() and not key
        s.hide_from_capture = self.hide_capture.isChecked()
        s.monthly_limit_usd = round(self.monthly.value(), 2)
        s.first_run_done = True
        s.ensure_dirs()
        s.save()
        super().accept()

    def reject(self) -> None:
        # Atlandıysa bir daha otomatik açılmasın; Ayarlar'dan yeniden açılabilir
        self.s.first_run_done = True
        self.s.save()
        super().reject()
