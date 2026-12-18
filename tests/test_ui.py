"""Arayüz testleri (ekransız Qt): iletişim kutuları programı kapatmamalı."""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QDialog

import app.config as config
from app.config import Settings


@pytest.fixture(autouse=True)
def isolated_config(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "CONFIG_DIR", tmp_path / "cfg")
    monkeypatch.setattr(config, "CONFIG_FILE", tmp_path / "cfg" / "settings.json")


@pytest.mark.parametrize("opener", ["_show_hotkeys", "_open_settings"])
def test_cancelling_dialogs_keeps_program_open(tmp_path, opener):
    from app.ui.overlay import Overlay

    app = QApplication.instance() or QApplication([])
    app.setQuitOnLastWindowClosed(False)  # __main__ ile aynı ayar
    ui = Overlay(Settings(data_dir=str(tmp_path / "data")), None)
    ui.show()
    state = {"alive": False}

    def cancel():
        for w in app.topLevelWidgets():
            if isinstance(w, QDialog) and w.isVisible():
                w.reject()

    def check():
        state["alive"] = True
        app.quit()

    QTimer.singleShot(100, getattr(ui, opener))
    QTimer.singleShot(400, cancel)
    QTimer.singleShot(800, check)
    app.exec()
    ui.hotkeys.stop()
    assert state["alive"]


def test_saving_settings_keeps_program_open(tmp_path, monkeypatch):
    from app.session import Session
    from app.ui import settings_dialog
    from app.ui.overlay import Overlay

    monkeypatch.setattr(settings_dialog, "get_api_key", lambda: "")
    app = QApplication.instance() or QApplication([])
    app.setQuitOnLastWindowClosed(False)
    s = Settings(data_dir=str(tmp_path / "data"))
    sess = Session(s, lambda e: None, lambda t: None, asr_factory=lambda: None, api_key="")
    ui = Overlay(s, sess)
    ui.show()
    state = {"alive": False, "saved": False}

    def save():
        for w in app.topLevelWidgets():
            if isinstance(w, settings_dialog.SettingsDialog) and w.isVisible():
                w.monthly_limit.setValue(3.0)
                w._save()
                state["saved"] = True

    def check():
        state["alive"] = True
        app.quit()

    QTimer.singleShot(100, ui._open_settings)
    QTimer.singleShot(400, save)
    QTimer.singleShot(900, check)
    app.exec()
    ui.hotkeys.stop()
    sess.translator.shutdown()
    assert state["saved"] and state["alive"]
    assert Settings.load().monthly_limit_usd == 3.0
