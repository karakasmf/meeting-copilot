"""Canlı altyazı alanı: metin seçilip kopyalanabilir.

Altyazı her yeni kelimede yeniden çizilir. Altyazıya tıklanınca liste durur; dışarı tıklanınca
seçim kalkar ve liste yine en alttaki yeni satırları takip eder.
 Düz bir QTextBrowser bu sırada seçimi
kaybeder; bu sınıf seçimi ve kaydırma konumunu korur, fareyle seçim sürerken
yeniden çizimi erteler ve sağ tık menüsüyle tek cümleyi kopyalamayı ya da o cümleye
cevap önerisi istemeyi sağlar.
Kopyalanan metin biçimsiz düz metindir (Word'e, e-postaya renkli yapışmaz).
"""

from __future__ import annotations

import logging
from typing import Callable

from PySide6.QtCore import QMimeData, Qt, Signal
from PySide6.QtGui import QGuiApplication, QTextCursor
from PySide6.QtWidgets import QApplication, QMenu, QTextBrowser, QToolButton

log = logging.getLogger(__name__)

_SEPARATORS = {" ": "\n", " ": "\n", "\xa0": " "}


def plain(text: str) -> str:
    for a, b in _SEPARATORS.items():
        text = text.replace(a, b)
    return text


class TranscriptView(QTextBrowser):
    released = Signal()          # fare bırakıldı: ertelenen çizim yapılabilir

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setOpenLinks(False)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setTextInteractionFlags(Qt.TextSelectableByMouse | Qt.TextSelectableByKeyboard)
        self.selecting = False
        self.rows: list[dict | None] = []          # blok sırası → cümle (None: ara metin / bilgi satırı)
        self.translation_of: Callable[[dict], str] = lambda row: ""
        self.label_of: Callable[[dict], str] = lambda row: ""
        self.on_suggest: Callable[[str, str], None] | None = None   # (metin, konuşan) → öneri iste
        self.follow = True               # en alttaki yeni satırları takip et
        self.menu_open = False           # sağ tık menüsü açıkken odak kaybı "dışarı tıklandı" sayılmaz
        self._programmatic = False
        self._jump = QToolButton(self.viewport())
        self._jump.setText("↓ Latest")
        self._jump.setToolTip("Jump to the newest lines and keep following them")
        self._jump.setCursor(Qt.PointingHandCursor)
        self._jump.setStyleSheet("QToolButton { background: rgba(37,99,235,0.85); color: white; border: none; "
                                 "border-radius: 10px; padding: 3px 10px; }")
        self._jump.clicked.connect(lambda: self.resume_follow("Latest button"))
        self._jump.hide()
        self.verticalScrollBar().valueChanged.connect(self._scrolled)
        # Qt satır yerleşimini metin eklendikten sonra parça parça bitirir; kaydırma alanı her uzadığında
        # (yerleşim bitti, çeviri geldi, pencere daraldı) takip modundaysak yeniden en alta sabitle.
        self.verticalScrollBar().rangeChanged.connect(self._range_changed)

    # --- Çizim: seçimi ve kaydırmayı koru ------------------------------------
    def _locate(self, pos: int):
        """Belgedeki konumu (cümle kimliği, cümle içindeki konum) olarak döndürür; cümle değilse None.
        Karakter konumu yerine bunu saklıyoruz: üstteki satırlara çeviri eklenince konumlar kayar,
        cümle kimliği kaymaz."""
        block = self.document().findBlock(pos)
        n = block.blockNumber()
        row = self.rows[n] if 0 <= n < len(self.rows) else None
        if not row:
            return None
        return row["id"], pos - block.position()

    def _position(self, loc) -> int | None:
        key, offset = loc
        for n, row in enumerate(self.rows):
            if row and row["id"] == key:
                block = self.document().findBlockByNumber(n)
                return block.position() + min(offset, max(0, block.length() - 1))
        return None                    # cümle artık listede yok

    def _block_y(self, pos: int) -> float:
        block = self.document().findBlock(pos)
        return self.document().documentLayout().blockBoundingRect(block).y()

    def set_rows_html(self, html_text: str, rows: list[dict | None]) -> None:
        prev = self._programmatic
        self._programmatic = True       # aşağıdaki kaydırmalar kullanıcıdan gelmiyor
        try:
            self._set_rows_html(html_text, rows)
        finally:
            self._programmatic = prev

    def _set_rows_html(self, html_text: str, rows: list[dict | None]) -> None:
        sb = self.verticalScrollBar()
        old_value = sb.value()
        cur = self.textCursor()
        sel = None
        if cur.hasSelection():
            a, p = self._locate(cur.anchor()), self._locate(cur.position())
            if a and p:
                sel = (a, p, self._block_y(cur.anchor()) - old_value)   # seçili satırın ekrandaki yeri
        self.rows = rows
        self.setHtml(html_text)
        if sel:
            a, p = self._position(sel[0]), self._position(sel[1])
            if a is not None and p is not None:
                c = QTextCursor(self.document())
                c.setPosition(a)
                c.setPosition(p, QTextCursor.KeepAnchor)
                self.setTextCursor(c)
                if not self.follow:
                    sb.setValue(int(self._block_y(a) - sel[2]))   # seçili satır ekranda yerinde kalsın
            else:
                sel = None
        if self.follow and not self.menu_open:   # menü açıkken satırlar altından kaymasın
            sb.setValue(sb.maximum())          # yeni satırları takip et
        elif not sel or self.menu_open:
            sb.setValue(old_value)             # kullanıcının okuduğu yerde kal
        self._update_jump()

    def has_selection(self) -> bool:
        return self.textCursor().hasSelection()

    # --- Takip modu ----------------------------------------------------------------
    # Altyazıya tıklayınca, metin seçince ya da yukarı kaydırınca liste durur (okumak/kopyalamak için).
    # Altyazı dışında bir yere tıklanınca (öneri paneli, düğmeler, masaüstü) ya da en alta inilince
    # seçim kalkar ve liste yine en alttaki yeni satırları takip eder. "↓ Latest" düğmesi de aynı işi yapar.
    def at_bottom(self) -> bool:
        sb = self.verticalScrollBar()
        return sb.value() >= sb.maximum() - 4

    def pause_follow(self, why: str = "") -> None:
        if self.follow:
            self.follow = False
            log.info("Transcript paused (%s)", why or "user")
            self._update_jump()

    def resume_follow(self, why: str = "") -> None:
        """Seçimi kaldırır ve en alta iner; yeni satırlar yine takip edilir."""
        if not self.follow:
            log.info("Transcript follows again (%s)", why or "unknown")
        c = self.textCursor()
        if c.hasSelection():
            c.clearSelection()
            self.setTextCursor(c)
        self.follow = True
        sb = self.verticalScrollBar()
        prev = self._programmatic
        self._programmatic = True
        try:
            sb.setValue(sb.maximum())
        finally:
            self._programmatic = prev
        self._update_jump()

    def _update_jump(self) -> None:
        if self._jump is None:
            return
        show = not self.follow and self.verticalScrollBar().maximum() > 0
        self._jump.setVisible(show)
        if show:
            self._place_jump()

    def _place_jump(self) -> None:
        vp = self.viewport()
        self._jump.adjustSize()
        self._jump.move(vp.width() - self._jump.width() - 8, vp.height() - self._jump.height() - 8)
        self._jump.raise_()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self._jump is not None and self._jump.isVisible():
            self._place_jump()

    def _range_changed(self, _minimum: int, maximum: int) -> None:
        if self.follow and not self.menu_open and not self.selecting:
            prev = self._programmatic
            self._programmatic = True
            try:
                self.verticalScrollBar().setValue(maximum)
            finally:
                self._programmatic = prev

    def _scrolled(self, _value: int) -> None:
        if self._programmatic or self.menu_open:
            return
        sb = self.verticalScrollBar()
        if self.at_bottom() and not self.has_selection():
            if not self.follow:
                self.follow = True          # kullanıcı kendisi en alta indi
                log.info("Transcript follows again (scrolled to bottom: %d/%d)", sb.value(), sb.maximum())
                self._update_jump()
        else:
            self.pause_follow(f"scrolled: {sb.value()}/{sb.maximum()}")   # kullanıcı yukarı kaydırdı

    def wheelEvent(self, e):
        super().wheelEvent(e)
        if self.at_bottom() and not self.has_selection():
            if not self.follow:
                log.info("Transcript follows again (wheel to bottom)")
            self.follow = True
            self._update_jump()
        else:
            self.pause_follow("wheel")

    def focusOutEvent(self, e):
        super().focusOutEvent(e)
        # Sağ tık menüsü açılınca odak geçici olarak gider. Windows bunu bazen "pencere değişti" olarak
        # bildiriyor; bu yüzden nedene ek olarak menünün açık olup olmadığına da bakıyoruz.
        popup = QApplication.activePopupWidget()
        log.debug("Transcript focus out: reason=%s menu_open=%s popup=%s", e.reason(), self.menu_open, popup)
        if self.menu_open or popup is not None:
            return
        if e.reason() not in (Qt.PopupFocusReason, Qt.MenuBarFocusReason):
            self.resume_follow(f"focus out: {e.reason()}")

    # --- Fareyle seçim sürerken çizimi ertele ----------------------------------
    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.selecting = True
        if e.button() in (Qt.LeftButton, Qt.RightButton):
            self.pause_follow(f"{e.button()} click")   # altyazıyla ilgileniyor: liste dursun
        super().mousePressEvent(e)

    def mouseReleaseEvent(self, e):
        super().mouseReleaseEvent(e)
        if e.button() == Qt.LeftButton:
            self.selecting = False
            self.released.emit()

    # --- Kopyalama: düz metin ----------------------------------------------------
    def createMimeDataFromSelection(self):
        md = QMimeData()
        md.setText(plain(self.textCursor().selectedText()).strip())
        return md

    def row_at(self, pos) -> dict | None:
        block = self.cursorForPosition(pos).block().blockNumber()
        return self.rows[block] if 0 <= block < len(self.rows) else None

    def copy_text(self, text: str) -> None:
        QGuiApplication.clipboard().setText(text)

    def whole_text(self) -> str:
        out = []
        for row in self.rows:
            if row is None:
                continue
            out.append(f"{self.label_of(row)}: {row['text']}")
            tr = self.translation_of(row)
            if tr:
                out.append(f"  {tr}")
        return "\n".join(out)

    def selected_plain(self) -> str:
        return plain(self.textCursor().selectedText()).strip()

    def contextMenuEvent(self, e):
        self.pause_follow("context menu")
        self.menu_open = True
        sb = self.verticalScrollBar()
        log.debug("Transcript menu opened at %d/%d", sb.value(), sb.maximum())
        try:
            self._show_menu(self.build_menu(e.pos()), e.globalPos())
        finally:
            self.menu_open = False
            log.debug("Transcript menu closed at %d/%d (follow=%s)", sb.value(), sb.maximum(), self.follow)

    def _show_menu(self, menu: QMenu, global_pos) -> None:
        menu.exec(global_pos)

    def build_menu(self, pos) -> QMenu:
        menu = QMenu(self)
        row = self.row_at(pos)
        if self.on_suggest:
            sel = self.selected_plain()
            if sel:
                menu.addAction("Suggest a reply to the selected text", lambda: self.on_suggest(sel, ""))
            a_sug = menu.addAction("Suggest a reply to this sentence",
                                   lambda: self.on_suggest(row["text"], self.label_of(row)))
            a_sug.setEnabled(row is not None)
            menu.addSeparator()
        act = menu.addAction("Copy", self.copy)
        act.setShortcut("Ctrl+C")
        act.setEnabled(self.has_selection())
        a_line = menu.addAction("Copy this sentence", lambda: self.copy_text(row["text"]))
        tr = self.translation_of(row) if row else ""
        a_both = menu.addAction("Copy sentence + translation",
                                lambda: self.copy_text(f"{row['text']}\n{tr}"))
        a_line.setEnabled(row is not None)
        a_both.setEnabled(bool(row and tr))
        menu.addSeparator()
        a_all = menu.addAction("Copy whole transcript", lambda: self.copy_text(self.whole_text()))
        a_all.setEnabled(any(r is not None for r in self.rows))
        menu.addAction("Select all", self.selectAll)
        return menu
