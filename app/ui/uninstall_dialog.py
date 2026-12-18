"""Kaldırma sırasında açılan pencere: kişisel verilerden hangileri de silinsin?

Varsayılan olarak hiçbir kutu işaretli değildir; pencere kapatılırsa hiçbir şey silinmez.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox, QDialog, QHBoxLayout, QLabel, QMessageBox, QPushButton, QVBoxLayout,
)

from ..cleanup import CleanupItem, remove_items


class UninstallDialog(QDialog):
    def __init__(self, items: list[CleanupItem], settings, parent=None):
        super().__init__(parent)
        from ..paths import resource_path
        from .settings_dialog import STYLE
        self.items = items
        self.settings = settings
        self.errors: list[str] = []
        self.deleted: set[str] = set()
        self.setWindowTitle("Uninstall Meeting Copilot")
        self.setWindowFlag(Qt.WindowStaysOnTopHint, True)
        self.setWindowFlag(Qt.WindowContextHelpButtonHint, False)
        self.setStyleSheet(STYLE.replace("CHECK_SVG", resource_path("assets", "check.svg").as_posix())
                           + "QLabel#warn { color: #fca5a5; }")
        self.setMinimumWidth(520)

        lay = QVBoxLayout(self)
        lay.setSpacing(6)
        head = QLabel("Meeting Copilot is being removed from this computer.")
        head.setObjectName("h")
        lay.addWidget(head)
        intro = QLabel("Your personal data is <b>kept</b> unless you select it below, so nothing is lost if you "
                       "install Meeting Copilot again. Select anything you also want to delete:")
        intro.setWordWrap(True)
        lay.addWidget(intro)
        lay.addSpacing(4)

        self.boxes: dict[str, QCheckBox] = {}
        for it in items:
            cb = QCheckBox(f"{it.label}  ({it.summary})")
            cb.setEnabled(it.available)
            cb.toggled.connect(self._update)
            self.boxes[it.key] = cb
            lay.addWidget(cb)
            hint_parts = []
            if it.paths and not it.is_api_key:
                hint_parts.extend(str(p) for p in it.paths)
            if it.note:
                hint_parts.append(it.note)
            if hint_parts:
                hint = QLabel("<br>".join(_esc(h) for h in hint_parts))
                hint.setObjectName("hint")
                hint.setWordWrap(True)
                hint.setContentsMargins(26, 0, 0, 4)
                hint.setTextInteractionFlags(Qt.TextSelectableByMouse)
                lay.addWidget(hint)

        lay.addSpacing(4)
        self.select_all = QCheckBox("Select all")
        self.select_all.setEnabled(any(it.available for it in items))
        self.select_all.toggled.connect(self._toggle_all)
        lay.addWidget(self.select_all)
        self.warn = QLabel("Selected items are deleted permanently.")
        self.warn.setObjectName("warn")
        self.warn.setVisible(False)
        lay.addWidget(self.warn)

        btns = QHBoxLayout()
        btns.addStretch(1)
        self.ok = QPushButton("Continue")
        self.ok.setObjectName("primary")
        self.ok.setDefault(True)
        self.ok.clicked.connect(self._continue)
        btns.addWidget(self.ok)
        lay.addLayout(btns)
        self._update()

    # ------------------------------------------------------------------
    def selected(self) -> set[str]:
        return {k for k, cb in self.boxes.items() if cb.isChecked() and cb.isEnabled()}

    def _toggle_all(self, on: bool) -> None:
        for cb in self.boxes.values():
            if cb.isEnabled():
                cb.blockSignals(True)
                cb.setChecked(on)
                cb.blockSignals(False)
        self._update()

    def _update(self) -> None:
        chosen = self.selected()
        self.warn.setVisible(bool(chosen))
        self.ok.setText("Delete selected and continue" if chosen else "Keep my data and continue")
        enabled = [cb for cb in self.boxes.values() if cb.isEnabled()]
        self.select_all.blockSignals(True)
        self.select_all.setChecked(bool(enabled) and all(cb.isChecked() for cb in enabled))
        self.select_all.blockSignals(False)

    def _continue(self) -> None:
        chosen = self.selected()
        if chosen:
            self.errors = remove_items(self.items, chosen, self.settings)
            self.deleted = chosen
            if self.errors:
                box = QMessageBox(QMessageBox.Warning, "Uninstall Meeting Copilot",
                                  "Some items could not be deleted (they may be open in another program). "
                                  "You can delete them manually:\n\n" + "\n".join(self.errors), parent=self)
                box.setWindowFlag(Qt.WindowStaysOnTopHint, True)
                box.exec()
        self.accept()


def _esc(text: str) -> str:
    import html
    return html.escape(text)


def run_uninstall_dialog() -> int:
    """``--uninstall-dialog``: kaldırıcı tarafından çağrılır. Her durumda 0 döner (kaldırma sürer)."""
    import sys

    from PySide6.QtWidgets import QApplication

    from ..cleanup import collect_items
    from ..config import Settings
    app = QApplication.instance() or QApplication(sys.argv)
    try:
        settings = Settings.load()
        dlg = UninstallDialog(collect_items(settings), settings)
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()
        dlg.exec()
    except Exception:          # kaldırma asla bu pencere yüzünden yarıda kalmamalı
        import logging
        logging.getLogger(__name__).exception("Kaldırma penceresi açılamadı")
    del app
    return 0
