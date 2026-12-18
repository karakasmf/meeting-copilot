"""Ayarlar penceresi: API anahtarı, modeller, bağlam dosyaları, harcama, gizlilik, hakkında."""

from __future__ import annotations

import sys
import threading
from pathlib import Path

from PySide6.QtCore import QObject, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDoubleSpinBox, QFileDialog, QFrame, QGridLayout, QHBoxLayout,
    QLabel, QLineEdit, QProgressBar, QPushButton, QScrollArea, QVBoxLayout, QWidget,
)

from ..ai.assistant import EFFORT_CHOICES
from ..ai.translator import EFFORT_CHOICES as TR_EFFORT_CHOICES
from ..ai.claude import MODEL_CHOICES, test_connection
from ..ai.context import GENERAL, list_profiles, load_context, migrate_general_folder
from ..ai.keys import get_api_key, set_api_key
from ..config import Settings
from ..languages import SOURCE_CHOICES
from .winutil import set_capture_excluded

BILLING_URL = "https://platform.claude.com/settings/billing"
KEYS_URL = "https://platform.claude.com/settings/keys"

STYLE = """
QDialog, QWidget#page { background: #16181d; }
QScrollArea { border: none; background: #16181d; }
QLabel { color: #e5e7eb; }
QLabel#hint { color: #9ca3af; }
QLabel#path { color: #cbd5e1; background: #22252c; border: 1px solid #374151; border-radius: 6px;
              padding: 4px 8px; font-family: Consolas, monospace; }
QLabel#h { font-weight: 600; color: #f9fafb; font-size: 14px; }
QFrame#sep { background: #2a2e36; max-height: 1px; }
QLineEdit, QComboBox, QDoubleSpinBox {
    color: #f3f4f6; background: #22252c; border: 1px solid #374151; border-radius: 6px; padding: 4px 8px;
}
QComboBox QAbstractItemView { color: #e5e7eb; background: #1f2229; selection-background-color: #374151; }
QCheckBox { color: #e5e7eb; spacing: 8px; }
QCheckBox::indicator { width: 16px; height: 16px; border: 1px solid #9ca3af; border-radius: 3px; background: #22252c; }
QCheckBox::indicator:checked { background: #2563eb; border-color: #60a5fa; image: url(CHECK_SVG); }
QPushButton {
    color: #e5e7eb; background: #2a2e36; border: 1px solid #3f4652; border-radius: 6px; padding: 5px 12px;
}
QPushButton:hover { background: #343944; }
QPushButton#primary { background: #2563eb; border-color: #2563eb; color: white; }
QPushButton#primary:hover { background: #1d4ed8; }
"""


class _Signals(QObject):
    tested = Signal(bool, str)
    gpu_progress = Signal(str, float)
    gpu_done = Signal(bool, str)
    update_done = Signal(object)


def _h(text: str) -> QLabel:
    lab = QLabel(text)
    lab.setObjectName("h")
    return lab


def _hint(text: str) -> QLabel:
    lab = QLabel(text)
    lab.setObjectName("hint")
    lab.setWordWrap(True)
    lab.setOpenExternalLinks(True)
    return lab


def _sep() -> QFrame:
    f = QFrame()
    f.setObjectName("sep")
    f.setFrameShape(QFrame.HLine)
    return f


def _model_combo(current: str, recommended: str) -> QComboBox:
    c = QComboBox()
    for mid, label in MODEL_CHOICES:
        c.addItem(label + (" (recommended)" if mid == recommended else ""), mid)
    i = c.findData(current)
    if i < 0:
        c.addItem(current, current)
        i = c.count() - 1
    c.setCurrentIndex(i)
    return c


def _effort_combo(choices, current: str) -> QComboBox:
    c = QComboBox()
    for code, label in choices:
        c.addItem(label, code)
    c.setCurrentIndex(max(0, c.findData(current)))
    return c


class SettingsDialog(QDialog):
    def __init__(self, settings: Settings, parent=None, ledger=None, session_cost=None, asr_info: str = ""):
        super().__init__(parent)
        self.s = settings
        self.ledger = ledger
        self.session_cost = session_cost
        self.asr_info = asr_info
        self.run_wizard = False
        self.restart_requested = False
        self.saved_key: str | None = None
        self._context_folder = str(settings.context_dir)
        self.setWindowTitle("Meeting Copilot — Settings")
        self.setWindowFlag(Qt.WindowStaysOnTopHint, True)
        from ..paths import resource_path
        self.setStyleSheet(STYLE.replace("CHECK_SVG", resource_path("assets", "check.svg").as_posix()))
        self.resize(640, 760)
        self._sig = _Signals()
        self._sig.tested.connect(self._on_tested)
        self._sig.gpu_progress.connect(self._on_gpu_progress)
        self._sig.gpu_done.connect(self._on_gpu_done)
        self._sig.update_done.connect(self._on_update_checked)

        outer = QVBoxLayout(self)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        page = QWidget()
        page.setObjectName("page")
        lay = QVBoxLayout(page)
        lay.setSpacing(8)
        scroll.setWidget(page)
        outer.addWidget(scroll, 1)

        # --- API anahtarı -------------------------------------------------
        lay.addWidget(_h("Claude API key"))
        lay.addWidget(_hint(f'Used for translation and answer suggestions. Create one at '
                            f'<a style="color:#7dd3fc" href="{KEYS_URL}">platform.claude.com → Settings → API Keys</a>. '
                            "Stored securely in Windows Credential Manager."))
        row = QHBoxLayout()
        self.key_edit = QLineEdit(get_api_key())
        self.key_edit.setEchoMode(QLineEdit.Password)
        self.key_edit.setPlaceholderText("sk-ant-…")
        row.addWidget(self.key_edit, 1)
        self.show_key = QCheckBox("Show")
        self.show_key.toggled.connect(
            lambda on: self.key_edit.setEchoMode(QLineEdit.Normal if on else QLineEdit.Password))
        row.addWidget(self.show_key)
        self.test_btn = QPushButton("Test connection")
        self.test_btn.clicked.connect(self._test)
        row.addWidget(self.test_btn)
        lay.addLayout(row)
        self.result = QLabel("")
        self.result.setWordWrap(True)
        lay.addWidget(self.result)
        self.demo = QCheckBox("Demo mode (free, no API key needed)")
        self.demo.setChecked(settings.demo_mode)
        lay.addWidget(self.demo)
        lay.addWidget(_hint("Shows where translation and suggestions appear, without sending anything to Claude."))
        lay.addWidget(_sep())

        # --- Ses aygıtları ---------------------------------------------------
        lay.addWidget(_h("Audio devices"))
        agrid = QGridLayout()
        agrid.addWidget(QLabel("Meeting audio (Them)"), 0, 0)
        self.out_dev = QComboBox()
        agrid.addWidget(self.out_dev, 0, 1)
        agrid.addWidget(QLabel("Microphone (Me)"), 1, 0)
        self.in_dev = QComboBox()
        agrid.addWidget(self.in_dev, 1, 1)
        agrid.setColumnStretch(1, 1)
        lay.addLayout(agrid)
        self._fill_devices()
        lay.addWidget(_hint("“Windows default” follows the device selected in Windows, including when you "
                            "connect headphones during a meeting. Pick a specific device only if captions "
                            "come from the wrong one."))
        lay.addWidget(_sep())

        # --- Diller -------------------------------------------------------
        lay.addWidget(_h("Languages"))
        lrow = QHBoxLayout()
        lrow.addWidget(QLabel("My language (Me)"))
        self.my_lang = QComboBox()
        for code, label in SOURCE_CHOICES:
            self.my_lang.addItem(label, code)
        self.my_lang.setCurrentIndex(max(0, self.my_lang.findData(settings.my_language)))
        lrow.addWidget(self.my_lang, 1)
        lay.addLayout(lrow)
        lay.addWidget(_hint("The language you speak. The meeting language (Them) and the translation language "
                            "are chosen at the top-left of the main window. Choosing your language here gives "
                            "faster, correct captions from the first word; Auto works too but the first "
                            "second of each sentence may wait for detection."))
        lay.addWidget(_sep())

        # --- Modeller -----------------------------------------------------
        lay.addWidget(_h("Models"))
        grid = QGridLayout()
        grid.addWidget(QLabel("Translation"), 0, 0)
        self.tr_model = _model_combo(settings.translation_model, "claude-haiku-5-5")
        grid.addWidget(self.tr_model, 0, 1)
        grid.addWidget(QLabel("Translation quality"), 1, 0)
        self.tr_effort = _effort_combo(TR_EFFORT_CHOICES, settings.translation_effort)
        grid.addWidget(self.tr_effort, 1, 1)
        grid.addWidget(QLabel("Answer suggestions"), 2, 0)
        self.ans_model = _model_combo(settings.answer_model, "claude-sonnet-5-5")
        grid.addWidget(self.ans_model, 2, 1)
        grid.addWidget(QLabel("Suggestion quality"), 3, 0)
        self.ans_effort = _effort_combo(EFFORT_CHOICES, settings.answer_effort)
        grid.addWidget(self.ans_effort, 3, 1)
        grid.setColumnStretch(1, 1)
        lay.addLayout(grid)
        lay.addWidget(_hint("Recommended: Haiku for translation (fast, ~1 s per sentence), "
                            "Sonnet for answer suggestions. The model sets how capable the result is; "
                            "quality sets how long Claude thinks first. Balanced is more careful but starts a few "
                            "seconds later and costs a little more; for translation this delay applies to every "
                            "line, so Fast is recommended there."))
        self.translate_me = QCheckBox("Also translate my own speech (Me)")
        self.translate_me.setChecked(settings.translate_me)
        lay.addWidget(self.translate_me)
        lay.addWidget(_sep())

        # --- Bağlam dosyaları --------------------------------------------
        lay.addWidget(_h("Context files"))
        lay.addWidget(_hint("Documents Claude uses for answer suggestions (CV, project summaries, notes). "
                            "Files in <b>_general</b> are always used; pick a profile folder for a specific "
                            "meeting. Supported: .md .txt .pdf .docx. <b>glossary.md</b> in the folder is used "
                            "for translation terms."))
        prow = QHBoxLayout()
        prow.addWidget(QLabel("Folder"))
        self.path_label = QLabel(self._context_folder)
        self.path_label.setObjectName("path")
        self.path_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.path_label.setWordWrap(True)
        prow.addWidget(self.path_label, 1)
        lay.addLayout(prow)
        brow = QHBoxLayout()
        b_browse = QPushButton("Change folder…")
        b_browse.clicked.connect(self._browse)
        b_open = QPushButton("Open folder")
        b_open.clicked.connect(lambda: self._open(Path(self._context_folder)))
        b_gl = QPushButton("Edit glossary")
        b_gl.clicked.connect(self._edit_glossary)
        b_reset = QPushButton("Default")
        b_reset.setToolTip("Use the default folder (Documents\\MeetingCopilot\\context)")
        b_reset.clicked.connect(self._reset_folder)
        for b in (b_browse, b_open, b_gl, b_reset):
            brow.addWidget(b)
        brow.addStretch(1)
        lay.addLayout(brow)
        frow = QHBoxLayout()
        frow.addWidget(QLabel("Profile"))
        self.profile = QComboBox()
        frow.addWidget(self.profile, 1)
        b_reload = QPushButton("Reload")
        b_reload.clicked.connect(self._refresh_context)
        frow.addWidget(b_reload)
        lay.addLayout(frow)
        self.profile.currentIndexChanged.connect(lambda _: self._refresh_files())
        self.files_label = QLabel("")
        self.files_label.setObjectName("hint")
        self.files_label.setWordWrap(True)
        self.files_label.setTextFormat(Qt.RichText)
        lay.addWidget(self.files_label)
        lay.addWidget(_sep())

        # --- Harcama ---------------------------------------------------------
        lay.addWidget(_h("Spending"))
        self.usage_label = QLabel("")
        self.usage_label.setWordWrap(True)
        lay.addWidget(self.usage_label)
        bill = QHBoxLayout()
        b_bill = QPushButton("Open billing page")
        b_bill.setToolTip("See your remaining credit balance on platform.claude.com")
        b_bill.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(BILLING_URL)))
        bill.addWidget(b_bill)
        bill.addStretch(1)
        lay.addLayout(bill)
        lay.addWidget(_hint("Spending by Meeting Copilot only, calculated from token usage (before tax). "
                            "Your remaining credit balance is shown on the billing page."))
        lim = QGridLayout()
        lim.addWidget(QLabel("Monthly limit  $"), 0, 0)
        self.monthly_limit = self._money(settings.monthly_limit_usd)
        lim.addWidget(self.monthly_limit, 0, 1)
        lim.addWidget(QLabel("Per-meeting limit  $"), 1, 0)
        self.session_limit = self._money(settings.session_limit_usd)
        lim.addWidget(self.session_limit, 1, 1)
        lim.setColumnStretch(2, 1)
        lay.addLayout(lim)
        lay.addWidget(_hint("0 = no limit. When a limit is reached, translation and suggestions pause; "
                            "captions keep working. The status bar turns yellow at 80%."))
        lay.addWidget(_sep())

        # --- GPU -----------------------------------------------------------
        self._build_gpu(lay)
        lay.addWidget(_sep())

        # --- Açılış -----------------------------------------------------------
        lay.addWidget(_h("Startup"))
        self.start_on_launch = QCheckBox("Start listening when Meeting Copilot opens")
        self.start_on_launch.setChecked(settings.start_on_launch)
        lay.addWidget(self.start_on_launch)
        lay.addWidget(_hint("Off: nothing is captured until you press Start."))
        lay.addWidget(_sep())

        # --- Gizlilik -------------------------------------------------------
        lay.addWidget(_h("Privacy"))
        self.hide_capture = QCheckBox("Hide this window from screen sharing and screenshots")
        self.hide_capture.setChecked(settings.hide_from_capture)
        lay.addWidget(self.hide_capture)
        lay.addWidget(_hint("Zoom, Teams, Meet and screen recorders will not capture the window; you still see it. "
                            "Requires Windows 10 (2004) or later."))
        lay.addWidget(_sep())
        wrow = QHBoxLayout()
        b_wiz = QPushButton("Run setup wizard…")
        b_wiz.setToolTip("Go through the first-run setup again (languages, API key, context files, privacy)")
        b_wiz.clicked.connect(self._open_wizard)
        wrow.addWidget(b_wiz)
        wrow.addStretch(1)
        lay.addLayout(wrow)
        lay.addWidget(_sep())

        # --- Hakkında -------------------------------------------------------
        self._build_about(lay)
        lay.addStretch(1)

        btns = QHBoxLayout()
        btns.addStretch(1)
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        save = QPushButton("Save")
        save.setObjectName("primary")
        save.clicked.connect(self._save)
        btns.addWidget(cancel)
        btns.addWidget(save)
        outer.addLayout(btns)

        self._refresh_context(select=settings.context_profile)
        self._refresh_usage()

    def _fill_devices(self) -> None:
        try:
            from ..audio.capture import list_devices
            devs = list_devices()
        except Exception:
            devs = {"system": [], "mic": []}
        for combo, names, current in ((self.out_dev, devs.get("system", []), self.s.output_device),
                                      (self.in_dev, devs.get("mic", []), self.s.input_device)):
            combo.addItem("Windows default", "")
            for n in names:
                combo.addItem(n.replace(" [Loopback]", ""), n.replace(" [Loopback]", ""))
            if current and combo.findData(current) < 0:
                combo.addItem(f"{current} (not found)", current)
            combo.setCurrentIndex(max(0, combo.findData(current)))

    def _build_gpu(self, lay) -> None:
        from .. import gpu_setup
        from ..paths import pip_gpu_libraries_present
        lay.addWidget(_h("GPU acceleration"))
        running = self.asr_info or "model not loaded yet"
        pip_libs = pip_gpu_libraries_present()
        dl_libs = gpu_setup.libraries_present()
        libs = ("installed (Python packages)" if pip_libs else
                "installed (downloaded)" if dl_libs else "not installed")
        self.gpu_label = QLabel(f"Speech recognition: <b>{running}</b><br>NVIDIA GPU libraries: <b>{libs}</b>")
        self.gpu_label.setWordWrap(True)
        lay.addWidget(self.gpu_label)
        row = QHBoxLayout()
        self.gpu_btn = QPushButton("Download GPU libraries (~1 GB)")
        self.gpu_btn.setToolTip("Downloads NVIDIA cuBLAS and cuDNN from NVIDIA's official packages")
        self.gpu_btn.clicked.connect(self._download_gpu)
        self.gpu_btn.setVisible(gpu_setup.gpu_supported_platform() and not pip_libs and not dl_libs)
        row.addWidget(self.gpu_btn)
        self.restart_btn = QPushButton("Restart now")
        self.restart_btn.setVisible(False)
        self.restart_btn.clicked.connect(self._restart)
        row.addWidget(self.restart_btn)
        row.addStretch(1)
        lay.addLayout(row)
        self.gpu_bar = QProgressBar()
        self.gpu_bar.setRange(0, 1000)
        self.gpu_bar.setVisible(False)
        lay.addWidget(self.gpu_bar)
        self.gpu_msg = _hint("With an NVIDIA graphics card, captions are faster and more accurate on the GPU. "
                             "Without one, Meeting Copilot uses the CPU and a smaller model.")
        lay.addWidget(self.gpu_msg)

    def _build_about(self, lay) -> None:
        from .. import COPYRIGHT, DISPLAY_NAME, LICENSE_NAME, REPO_URL, __version__
        from ..about import PRIVACY_SUMMARY
        lay.addWidget(_h("About"))
        title = QLabel(f"<b>{DISPLAY_NAME}</b> &nbsp;version {__version__}")
        title.setTextInteractionFlags(Qt.TextSelectableByMouse)
        lay.addWidget(title)
        lay.addWidget(_hint("Live captions, translation and answer suggestions for online meetings. "
                            "Free and open source."))
        link = QLabel(f'Official page: <a style="color:#7dd3fc" href="{REPO_URL}">{REPO_URL.split("://", 1)[1]}</a>')
        link.setOpenExternalLinks(True)
        link.setTextInteractionFlags(Qt.TextBrowserInteraction)
        lay.addWidget(link)

        urow = QHBoxLayout()
        self.update_btn = QPushButton("Check for updates")
        self.update_btn.clicked.connect(self._check_updates)
        urow.addWidget(self.update_btn)
        self.download_btn = QPushButton("Download")
        self.download_btn.setObjectName("primary")
        self.download_btn.setVisible(False)
        self.download_btn.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(self._update_url)))
        urow.addWidget(self.download_btn)
        b_bug = QPushButton("Report a bug")
        b_bug.setToolTip("Opens GitHub Issues and copies system information (no API key or personal data) "
                         "to the clipboard so you can paste it into the report")
        b_bug.clicked.connect(self._report_bug)
        urow.addWidget(b_bug)
        b_logs = QPushButton("Open log folder")
        b_logs.setToolTip("app.log helps diagnose problems. Check it before attaching: it may contain "
                          "caption text.")
        b_logs.clicked.connect(lambda: self._open(Path(self.s.data_dir) / "logs"))
        urow.addWidget(b_logs)
        urow.addStretch(1)
        lay.addLayout(urow)
        self.about_msg = QLabel("")
        self.about_msg.setObjectName("hint")
        self.about_msg.setWordWrap(True)
        self.about_msg.setVisible(False)
        lay.addWidget(self.about_msg)
        self._update_url = ""

        lay.addWidget(QLabel(f"License: <b>{LICENSE_NAME}</b>"))
        lrow = QHBoxLayout()
        b_lic = QPushButton("View license")
        b_lic.clicked.connect(lambda: self._open_doc("LICENSE"))
        lrow.addWidget(b_lic)
        b_third = QPushButton("Third-party licenses")
        b_third.clicked.connect(lambda: self._open_doc("THIRD_PARTY_NOTICES.md"))
        lrow.addWidget(b_third)
        b_news = QPushButton("What's new")
        b_news.setToolTip("Changes in each version (CHANGELOG)")
        b_news.clicked.connect(lambda: self._open_doc("CHANGELOG.md"))
        lrow.addWidget(b_news)
        lrow.addStretch(1)
        lay.addLayout(lrow)
        lay.addWidget(_hint(f"<b>Privacy:</b> {PRIVACY_SUMMARY}"))
        lay.addWidget(_hint("Translation and answer suggestions are powered by Claude (Anthropic). "
                            "Speech recognition uses faster-whisper (OpenAI Whisper models)."))
        lay.addWidget(_hint(COPYRIGHT))

    def _check_updates(self) -> None:
        from ..about import check_for_updates
        self.update_btn.setEnabled(False)
        self.download_btn.setVisible(False)
        self.about_msg.setStyleSheet("color:#9ca3af")
        self.about_msg.setText("Checking GitHub for a newer version…")
        self.about_msg.setVisible(True)
        threading.Thread(target=lambda: self._sig.update_done.emit(check_for_updates()),
                         daemon=True, name="update-check").start()

    def _on_update_checked(self, res) -> None:
        self.update_btn.setEnabled(True)
        color = "#fcd34d" if res.newer else ("#86efac" if res.ok else "#fca5a5")
        self.about_msg.setStyleSheet(f"color:{color}")
        self.about_msg.setText(res.message)
        self._update_url = res.url
        self.download_btn.setVisible(bool(res.newer))

    def _report_bug(self) -> None:
        from ..about import ISSUES_NEW_URL, bug_report_text
        QGuiApplication.clipboard().setText(bug_report_text(self.s, self.asr_info))
        QDesktopServices.openUrl(QUrl(ISSUES_NEW_URL))
        self.about_msg.setStyleSheet("color:#86efac")
        self.about_msg.setVisible(True)
        self.about_msg.setText("System information copied to the clipboard. Paste it into the bug report "
                               "(Ctrl+V). A GitHub account is needed to open an issue.")

    def _open_doc(self, name: str) -> None:
        from ..about import CHANGELOG_URL, LICENSE_URL, NOTICES_URL
        from ..paths import doc_path
        p = doc_path(name) or doc_path(name + ".txt")
        if p is not None and not p.suffix and sys.platform == "win32":
            # Uzantısız dosya için Windows "Nasıl açılsın?" sorar; doğrudan Not Defteri ile aç.
            from PySide6.QtCore import QProcess
            QProcess.startDetached("notepad.exe", [str(p)])
        elif p is not None:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(p)))
        else:
            web = {"LICENSE": LICENSE_URL, "CHANGELOG.md": CHANGELOG_URL}.get(name, NOTICES_URL)
            QDesktopServices.openUrl(QUrl(web))

    def _download_gpu(self) -> None:
        from .. import gpu_setup
        self.gpu_btn.setEnabled(False)
        self.gpu_bar.setVisible(True)

        def work():
            try:
                gpu_setup.download_libraries(lambda m, p: self._sig.gpu_progress.emit(m, p))
                self._sig.gpu_done.emit(True, "GPU libraries installed. Restart Meeting Copilot to use the GPU.")
            except Exception as exc:
                self._sig.gpu_done.emit(False, f"Download failed: {exc}")

        threading.Thread(target=work, daemon=True, name="gpu-download").start()

    def _on_gpu_progress(self, msg: str, frac: float) -> None:
        self.gpu_msg.setText(msg)
        self.gpu_bar.setValue(int(frac * 1000))

    def _on_gpu_done(self, ok: bool, msg: str) -> None:
        self.gpu_msg.setText(msg)
        self.gpu_msg.setStyleSheet(f"color:{'#86efac' if ok else '#fca5a5'}")
        self.gpu_btn.setEnabled(not ok)
        self.gpu_btn.setVisible(not ok)
        self.restart_btn.setVisible(ok)
        if ok:
            self.gpu_bar.setValue(1000)

    def _restart(self) -> None:
        self.restart_requested = True
        self._save()

    def _open_wizard(self) -> None:
        self.run_wizard = True
        self.reject()

    @staticmethod
    def _money(value: float) -> QDoubleSpinBox:
        sp = QDoubleSpinBox()
        sp.setRange(0, 10000)
        sp.setDecimals(2)
        sp.setSingleStep(1.0)
        sp.setSpecialValueText("no limit")
        sp.setValue(float(value))
        sp.setMinimumWidth(120)
        return sp

    # ------------------------------------------------------------------
    def showEvent(self, e):
        super().showEvent(e)
        if self.s.hide_from_capture:
            set_capture_excluded(self, True)

    def _open(self, path: Path) -> None:
        path.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    def _browse(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "Choose context folder", self._context_folder)
        if d:
            self._context_folder = d
            self.path_label.setText(d)
            self._refresh_context()

    def _reset_folder(self) -> None:
        self._context_folder = str(Path(self.s.data_dir) / "context")
        self.path_label.setText(self._context_folder)
        self._refresh_context()

    def _edit_glossary(self) -> None:
        from ..ai.translator import GLOSSARY_TEMPLATE
        p = Path(self._context_folder) / "glossary.md"
        p.parent.mkdir(parents=True, exist_ok=True)
        if not p.exists():
            p.write_text(GLOSSARY_TEMPLATE, encoding="utf-8")
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(p)))

    def _refresh_context(self, select: str | None = None) -> None:
        folder = Path(self._context_folder)
        migrate_general_folder(folder)
        (folder / GENERAL).mkdir(parents=True, exist_ok=True)
        current = select if select is not None else (self.profile.currentData() or "")
        self.profile.blockSignals(True)
        self.profile.clear()
        self.profile.addItem("(only _general)", "")
        for p in list_profiles(folder):
            self.profile.addItem(p, p)
        i = self.profile.findData(current)
        self.profile.setCurrentIndex(max(0, i))
        self.profile.blockSignals(False)
        self._refresh_files()

    def _refresh_files(self) -> None:
        _, files = load_context(Path(self._context_folder), self.profile.currentData() or "")
        if not files:
            self.files_label.setText("No context files yet — put documents into the <b>_general</b> folder "
                                     "or a profile folder, then press Reload.")
            return
        total = sum(f.tokens for f in files)
        rows = []
        for f in files[:30]:
            note = " <span style='color:#fca5a5'>(could not read)</span>" if f.error else (
                " <span style='color:#fcd34d'>(truncated)</span>" if f.truncated else "")
            rows.append(f"• {f.path.as_posix()} — ~{f.tokens:,} tokens{note}")
        if len(files) > 30:
            rows.append(f"… and {len(files) - 30} more")
        rows.append(f"<b>Total ≈ {total:,} tokens</b> (cached; about ${total * 4 / 1e6:.3f} to load once with Sonnet)")
        self.files_label.setText("<br>".join(rows))

    def _refresh_usage(self) -> None:
        if self.ledger is None:
            self.usage_label.setText("")
            return
        d = self.ledger.data
        req = d["requests"]
        lines = []
        if self.session_cost is not None:
            lines.append(f"This session: <b>${self.session_cost.total:.4f}</b>")
        lines.append(f"This month: <b>${self.ledger.this_month:.4f}</b>")
        lines.append(f"All time: <b>${d['total_usd']:.4f}</b> — {req:,} request{'s' if req != 1 else ''}, "
                     f"{d['input_tokens']:,} input / {d['output_tokens']:,} output tokens")
        self.usage_label.setText("<br>".join(lines))

    def _test(self) -> None:
        key = self.key_edit.text().strip()
        self.test_btn.setEnabled(False)
        self.result.setStyleSheet("color:#9ca3af")
        self.result.setText("Testing…")
        model = self.tr_model.currentData()
        threading.Thread(target=lambda: self._sig.tested.emit(*test_connection(key, model)), daemon=True).start()

    def _on_tested(self, ok: bool, msg: str) -> None:
        self.test_btn.setEnabled(True)
        self.result.setStyleSheet(f"color:{'#86efac' if ok else '#fca5a5'}")
        self.result.setText(("✓ " if ok else "✗ ") + msg)

    def _save(self) -> None:
        key = self.key_edit.text().strip()
        if key != get_api_key():
            if not set_api_key(key):
                self.result.setStyleSheet("color:#fca5a5")
                self.result.setText("✗ Could not store the key in Windows Credential Manager")
                return
        self.saved_key = key
        self.s.translation_model = self.tr_model.currentData()
        self.s.translation_effort = self.tr_effort.currentData()
        self.s.answer_model = self.ans_model.currentData()
        self.s.answer_effort = self.ans_effort.currentData()
        self.s.translate_me = self.translate_me.isChecked()
        self.s.my_language = self.my_lang.currentData()
        self.new_output_device = self.out_dev.currentData() or ""
        self.new_input_device = self.in_dev.currentData() or ""
        default_ctx = str(Path(self.s.data_dir) / "context")
        self.s.context_folder = "" if self._context_folder == default_ctx else self._context_folder
        self.s.context_profile = self.profile.currentData() or ""
        self.s.hide_from_capture = self.hide_capture.isChecked()
        self.s.start_on_launch = self.start_on_launch.isChecked()
        self.s.demo_mode = self.demo.isChecked()
        self.s.monthly_limit_usd = round(self.monthly_limit.value(), 2)
        self.s.session_limit_usd = round(self.session_limit.value(), 2)
        self.s.save()
        self.accept()
