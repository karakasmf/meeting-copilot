"""Fare tekerleği menüleri ve sayı kutularını değiştirmemeli, sayfayı kaydırmalı."""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QWheelEvent
from PySide6.QtWidgets import QApplication, QComboBox, QDoubleSpinBox, QScrollArea, QVBoxLayout, QWidget

import app.config as config
from app.config import Settings
from app.ui import wheelguard


@pytest.fixture
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def guard(qapp):
    g = wheelguard.WheelGuard()
    qapp.installEventFilter(g)
    yield g
    qapp.removeEventFilter(g)


def wheel(widget, dy=-120):
    """Tekerleği aşağı çevirir (dy<0)."""
    pos = QPointF(widget.rect().center())
    ev = QWheelEvent(pos, QPointF(widget.mapToGlobal(pos.toPoint())), QPoint(0, 0), QPoint(0, dy),
                     Qt.NoButton, Qt.NoModifier, Qt.NoScrollPhase, False)
    QApplication.sendEvent(widget, ev)


def make_page():
    area = QScrollArea()
    area.setWidgetResizable(True)
    page = QWidget()
    lay = QVBoxLayout(page)
    combo = QComboBox()
    combo.addItems(["Haiku", "Sonnet", "Opus"])
    spin = QDoubleSpinBox()
    spin.setRange(0, 100)
    spin.setValue(5)
    lay.addWidget(combo)
    lay.addWidget(spin)
    for _ in range(40):                       # sayfa kaydırılabilecek kadar uzun olsun
        lay.addWidget(QComboBox())
    area.setWidget(page)
    area.resize(300, 200)
    area.show()
    QApplication.processEvents()
    return area, combo, spin


def test_without_guard_wheel_changes_values(qapp):
    """Kontrol: koruma yokken Qt gerçekten tekerlekle değeri değiştiriyor (test boşa geçmesin)."""
    area, combo, spin = make_page()
    wheel(combo)
    wheel(spin.lineEdit())
    assert combo.currentIndex() == 1 or spin.value() != 5
    area.close()


def test_guard_blocks_wheel_and_scrolls_page(qapp, guard):
    area, combo, spin = make_page()
    bar = area.verticalScrollBar()
    assert bar.maximum() > 0 and bar.value() == 0
    wheel(combo)
    assert combo.currentIndex() == 0
    after_combo = bar.value()
    assert after_combo > 0                      # sayfa aşağı kaydı
    wheel(spin)
    wheel(spin.lineEdit())                      # sayı kutusunun iç metin alanı da korunur
    assert spin.value() == 5
    assert bar.value() > after_combo
    wheel(combo, dy=120)                        # yukarı
    assert combo.currentIndex() == 0
    area.close()


def test_scrollbar_itself_still_scrolls(qapp, guard):
    area, combo, spin = make_page()
    bar = area.verticalScrollBar()
    wheel(bar)
    assert bar.value() > 0
    area.close()


def test_combo_without_scroll_area_does_not_change(qapp, guard):
    """Ana penceredeki dil menüleri gibi: kaydırılacak alan yok, değer de değişmez."""
    combo = QComboBox()
    combo.addItems(["English", "Deutsch", "Türkçe"])
    combo.show()
    QApplication.processEvents()
    wheel(combo)
    wheel(combo, dy=120)
    assert combo.currentIndex() == 0
    combo.close()


def test_click_and_keyboard_still_change_values(qapp, guard):
    area, combo, spin = make_page()
    combo.setCurrentIndex(2)
    spin.stepUp()
    assert combo.currentIndex() == 2 and spin.value() == 6
    area.close()


def test_settings_dialog_values_ignore_wheel(qapp, guard, tmp_path, monkeypatch):
    from app.ui import settings_dialog
    monkeypatch.setattr(config, "CONFIG_DIR", tmp_path / "cfg")
    monkeypatch.setattr(config, "CONFIG_FILE", tmp_path / "cfg" / "settings.json")
    monkeypatch.setattr(settings_dialog, "get_api_key", lambda: "")
    s = Settings(data_dir=str(tmp_path / "data"))
    s.ensure_dirs()
    s.monthly_limit_usd = 5.0
    d = settings_dialog.SettingsDialog(s)
    d.show()
    QApplication.processEvents()
    tr, ans, lim = d.tr_model.currentIndex(), d.ans_model.currentIndex(), d.monthly_limit.value()
    for w in (d.tr_model, d.ans_model, d.monthly_limit, d.monthly_limit.lineEdit(), d.session_limit,
              d.my_lang, d.profile, d.out_dev):
        wheel(w)
        wheel(w, dy=120)
    assert (d.tr_model.currentIndex(), d.ans_model.currentIndex(), d.monthly_limit.value()) == (tr, ans, lim)
    assert d.findChild(QScrollArea) is not None
    d.reject()


def test_install_helper(qapp):
    g = wheelguard.install(qapp)
    try:
        assert qapp.property("_wheel_guard_installed") is True
    finally:
        qapp.removeEventFilter(g)
