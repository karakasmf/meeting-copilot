"""Windows'a özgü pencere yardımcıları."""

from __future__ import annotations

import logging
import sys

log = logging.getLogger(__name__)

WDA_NONE = 0x00
WDA_EXCLUDEFROMCAPTURE = 0x11  # Windows 10 2004 (20H1) ve sonrası


def set_capture_excluded(widget, on: bool) -> bool:
    """Pencereyi ekran paylaşımı, kayıt ve ekran görüntülerinden gizler.

    Zoom, Teams, Meet (tarayıcı) ve OBS gibi Windows yakalama API'lerini
    kullanan uygulamalarda pencere görünmez; sizin ekranınızda normal görünür.
    """
    if sys.platform != "win32":
        return False
    try:
        import ctypes
        hwnd = int(widget.winId())
        ok = bool(ctypes.windll.user32.SetWindowDisplayAffinity(hwnd, WDA_EXCLUDEFROMCAPTURE if on else WDA_NONE))
        if not ok:
            log.warning("SetWindowDisplayAffinity başarısız (hata %s)", ctypes.GetLastError())
        return ok
    except Exception:
        log.exception("Ekran yakalamadan gizleme uygulanamadı")
        return False


def bring_to_front(widget) -> None:
    """Pencereyi öne getirip klavye odağını verir.

    Windows, arka plandaki bir programın odağı almasını kısıtlar. Global kısayol mesajını
    alan program buna izinlidir; yine de olmazsa ön plandaki pencerenin iş parçacığına
    geçici olarak bağlanıp odak alınır (AttachThreadInput yöntemi).
    """
    widget.show()
    widget.raise_()
    widget.activateWindow()
    if sys.platform != "win32":
        return
    try:
        import ctypes
        user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
        hwnd = int(widget.winId())
        user32.ShowWindow(hwnd, 5)  # SW_SHOW
        if user32.SetForegroundWindow(hwnd):
            return
        fg = user32.GetForegroundWindow()
        fg_thread = user32.GetWindowThreadProcessId(fg, None)
        cur_thread = kernel32.GetCurrentThreadId()
        if fg_thread and fg_thread != cur_thread:
            user32.AttachThreadInput(fg_thread, cur_thread, True)
            try:
                user32.BringWindowToTop(hwnd)
                user32.SetForegroundWindow(hwnd)
                user32.SetFocus(hwnd)
            finally:
                user32.AttachThreadInput(fg_thread, cur_thread, False)
    except Exception:
        log.exception("Pencere öne getirilemedi")
