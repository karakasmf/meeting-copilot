"""Bildirim alanı (tepsi) simgesi: pencere görev çubuğunda görünmediği için kaybolmasın."""

from __future__ import annotations

from PySide6.QtGui import QAction, QIcon
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

from ..paths import resource_path


class Tray:
    def __init__(self, overlay):
        self.ui = overlay
        self.icon: QSystemTrayIcon | None = None
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        icon = QIcon(str(resource_path("assets", "icon.ico")))
        self.icon = QSystemTrayIcon(icon, overlay)
        self.icon.setToolTip("Meeting Copilot")
        menu = QMenu(overlay)
        self.act_show = QAction("Hide window", menu)
        self.act_show.triggered.connect(overlay._toggle_window)
        self.act_pause = QAction("Start listening", menu)
        self.act_pause.triggered.connect(lambda: overlay._on_hotkey("pause"))
        self.act_suggest = QAction("Suggest an answer", menu)
        self.act_suggest.triggered.connect(lambda: overlay._on_hotkey("suggest"))
        menu.addAction(self.act_show)
        menu.addAction(self.act_pause)
        menu.addAction(self.act_suggest)
        menu.addSeparator()
        for text, slot in (("Settings…", overlay._open_settings), ("Hotkeys…", overlay._show_hotkeys),
                           ("Setup wizard…", overlay.open_wizard), ("Open transcripts folder", overlay._open_transcripts)):
            a = QAction(text, menu)
            a.triggered.connect(slot)
            menu.addAction(a)
        menu.addSeparator()
        quit_act = QAction("Quit Meeting Copilot", menu)
        quit_act.triggered.connect(overlay.close)
        menu.addAction(quit_act)
        menu.aboutToShow.connect(self.refresh)
        self.menu = menu
        self.icon.setContextMenu(menu)
        self.icon.activated.connect(self._activated)
        self.icon.show()

    def _activated(self, reason) -> None:
        if reason in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick):
            self.ui._toggle_window()

    def refresh(self) -> None:
        if not self.icon:
            return
        self.act_show.setText("Hide window" if self.ui.isVisible() else "Show window")
        self.act_pause.setText("Stop listening" if self.ui.is_listening else "Start listening")

    def set_tooltip(self, text: str) -> None:
        if self.icon:
            self.icon.setToolTip(text[:120])

    def hide(self) -> None:
        if self.icon:
            self.icon.hide()
