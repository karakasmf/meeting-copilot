"""Fare tekerleğiyle yanlışlıkla değer değiştirmeyi engeller.

Açılır menüler (model, dil, profil, aygıt) ve sayı kutuları (harcama limitleri) tekerlekle
değişmez; yalnızca tıklayarak veya klavyeyle değiştirilir. İmleç böyle bir kutunun üzerindeyken
tekerlek, kutunun içinde bulunduğu kaydırılabilir alanı (Ayarlar sayfası, sihirbaz) kaydırır.
Açılmış bir menü listesinin içinde tekerlek normal çalışır.
"""

from __future__ import annotations

from PySide6.QtCore import QEvent, QObject
from PySide6.QtWidgets import (
    QAbstractScrollArea, QAbstractSlider, QAbstractSpinBox, QComboBox, QScrollBar, QWidget,
)

GUARDED = (QComboBox, QAbstractSpinBox, QAbstractSlider)


def _guarded_widget(obj) -> QWidget | None:
    """Tekerleğin değer değiştireceği kutu: kendisi ya da (sayı kutusunun iç metin alanı gibi) atası."""
    w = obj if isinstance(obj, QWidget) else None
    while w is not None:
        if isinstance(w, QScrollBar):          # kaydırma çubukları normal çalışır
            return None
        if isinstance(w, GUARDED):
            return w
        if w.isWindow():
            return None
        w = w.parentWidget()
    return None


def _scroll_area_of(w: QWidget) -> QAbstractScrollArea | None:
    p = w.parentWidget()
    while p is not None:
        if isinstance(p, QAbstractScrollArea) and not isinstance(p.parentWidget(), QComboBox):
            return p
        if p.isWindow():
            return None
        p = p.parentWidget()
    return None


class WheelGuard(QObject):
    """QApplication'a takılan olay filtresi."""

    def eventFilter(self, obj, event):  # noqa: N802 (Qt adı)
        if event.type() != QEvent.Wheel:
            return False
        w = _guarded_widget(obj)
        if w is None:
            return False
        area = _scroll_area_of(w)
        if area is not None:
            delta = event.angleDelta()
            bar = area.verticalScrollBar() if abs(delta.y()) >= abs(delta.x()) else area.horizontalScrollBar()
            step = delta.y() if bar is area.verticalScrollBar() else delta.x()
            if step:
                bar.setValue(bar.value() - round(step / 120 * bar.singleStep() * 3))
        return True                        # kutunun değeri değişmez


def install(app) -> WheelGuard:
    guard = WheelGuard(app)
    app.installEventFilter(guard)
    app.setProperty("_wheel_guard_installed", True)
    return guard
