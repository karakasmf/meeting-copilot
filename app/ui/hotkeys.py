"""Global kısayollar ve "Hotkeys" yardım penceresi.

Kısayollar pencere odakta olmasa da çalışır (ör. Zoom öndeyken). pynput
kullanılır; yüklenemezse kısayollar sadece pencere odaktayken çalışır.
"""

from __future__ import annotations

import logging
import sys

from PySide6.QtCore import QAbstractNativeEventFilter, QCoreApplication, QObject, Qt, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QDialog, QGridLayout, QLabel, QPushButton, QVBoxLayout

log = logging.getLogger(__name__)

ACTIONS = [
    ("suggest", "Suggest an answer (AI) for the latest question"),
    ("ask", "Ask Claude something — jumps to the question box"),
    ("pause", "Start / stop listening"),
    ("translate", "Translation on / off"),
    ("mic", "Transcribe my voice (Me) on / off"),
    ("toggle_window", "Show / hide this window"),
]
LOCAL_ONLY = [
    ("F1", "Open this help"),
    ("Enter", "In the question box: send the question"),
    ("Esc", "Stop the current suggestion"),
]


_PYNPUT_TO_QT = {
    "space": "Space", "enter": "Enter", "esc": "Esc", "tab": "Tab", "up": "Up", "down": "Down",
    "left": "Left", "right": "Right", "home": "Home", "end": "End", "page_up": "PgUp", "page_down": "PgDown",
    "insert": "Ins", "delete": "Del", "backspace": "Backspace", "pause": "Pause", "print_screen": "Print",
}
_MODS = {"ctrl": "Ctrl", "alt": "Alt", "shift": "Shift", "cmd": "Win"}


def pretty(combo: str) -> str:
    """'<ctrl>+<alt>+<space>' → 'Ctrl+Alt+Space'"""
    if not combo:
        return ""
    parts = []
    for p in combo.split("+"):
        k = p.strip().strip("<>")
        if k in _MODS:
            parts.append(_MODS[k])
        elif k in _PYNPUT_TO_QT:
            parts.append(_PYNPUT_TO_QT[k])
        elif len(k) > 1 and k[0] == "f" and k[1:].isdigit():
            parts.append(k.upper())
        else:
            parts.append(k.upper() if len(k) == 1 else k.capitalize())
    return "+".join(parts)


def to_qt(combo: str) -> str:
    """Görünen adı Qt'nin anladığı ada çevirir (Enter → Return, Win → Meta)."""
    qt_names = {"Enter": "Return", "Win": "Meta"}
    return "+".join(qt_names.get(p, p) for p in pretty(combo).split("+")) if combo else ""


# Windows RegisterHotKey için
_MOD_FLAGS = {"<alt>": 0x1, "<ctrl>": 0x2, "<shift>": 0x4, "<cmd>": 0x8}
_VK = {
    "<space>": 0x20, "<enter>": 0x0D, "<esc>": 0x1B, "<tab>": 0x09, "<up>": 0x26, "<down>": 0x28,
    "<left>": 0x25, "<right>": 0x27, "<home>": 0x24, "<end>": 0x23, "<page_up>": 0x21, "<page_down>": 0x22,
    "<insert>": 0x2D, "<delete>": 0x2E, "<backspace>": 0x08, "<pause>": 0x13, "<print_screen>": 0x2C,
}


def parse_combo(combo: str) -> tuple[int, int] | None:
    """'<ctrl>+<alt>+a' → (MOD_CONTROL|MOD_ALT, VK_A). Geçersiz/boşsa None."""
    if not combo:
        return None
    mods, vk = 0, None
    for part in combo.split("+"):
        part = part.strip()
        if part in _MOD_FLAGS:
            mods |= _MOD_FLAGS[part]
        elif part in _VK:
            vk = _VK[part]
        elif part.startswith("<f") and part[2:-1].isdigit():
            n = int(part[2:-1])
            if 1 <= n <= 24:
                vk = 0x70 + n - 1
        elif len(part) == 1:
            ch = part.upper()
            if ch.isascii() and (ch.isalpha() or ch.isdigit()):
                vk = ord(ch)
            else:
                vk = _vk_for_char(part)
    if vk is None:
        return None
    return mods, vk


def _vk_for_char(ch: str) -> int | None:
    try:
        import ctypes
        res = ctypes.windll.user32.VkKeyScanW(ord(ch))
        return None if res == -1 else res & 0xFF
    except Exception:
        return None


class _WinHotkeyFilter(QAbstractNativeEventFilter):
    """WM_HOTKEY mesajlarını yakalar."""

    def __init__(self, callback):
        super().__init__()
        self.callback = callback

    def nativeEventFilter(self, event_type, message):
        try:
            et = bytes(event_type.data()) if hasattr(event_type, "data") else bytes(event_type)
        except Exception:
            et = b""
        if et in (b"windows_generic_MSG", b"windows_dispatcher_MSG"):
            try:
                import ctypes.wintypes
                msg = ctypes.wintypes.MSG.from_address(int(message))
                if msg.message == 0x0312:  # WM_HOTKEY
                    self.callback(int(msg.wParam))
                    return True, 0
            except Exception:
                pass
        return False, 0


class GlobalHotkeys(QObject):
    """Pencere odakta olmasa da çalışan kısayollar.

    Windows: RegisterHotKey (en güvenilir yol; başka programın kullandığı
    kombinasyonu da bildirir). Diğer sistemler: pynput. İkisi de olmazsa
    kısayollar yalnızca pencere odaktayken çalışır.
    """

    triggered = Signal(str)
    _next_id = 0xB000

    def __init__(self, mapping: dict[str, str], parent_widget=None):
        super().__init__()
        self.mapping = mapping
        self._parent = parent_widget
        self._listener = None
        self._shortcuts: list[QShortcut] = []
        self._win_ids: dict[int, str] = {}
        self._win_hwnd = 0
        self._filter = None
        self.global_ok = False
        self.backend = "none"
        self.failed: dict[str, str] = {}   # işlem → sebep (ör. başka program kullanıyor)

    def active_mapping(self) -> dict[str, str]:
        return {a: c for a, c in self.mapping.items() if c and parse_combo(c) is not None}

    def start(self) -> None:
        mapping = self.active_mapping()
        for action, combo in self.mapping.items():
            if combo and action not in mapping:
                self.failed[action] = "invalid key combination"
        if sys.platform == "win32" and self._start_windows(mapping):
            return
        if self._start_pynput(mapping):
            return
        self._start_local(mapping)

    def _start_windows(self, mapping: dict[str, str]) -> bool:
        try:
            import ctypes
            user32 = ctypes.windll.user32
            app = QCoreApplication.instance()
            if app is None or self._parent is None:
                return False
            self._win_hwnd = int(self._parent.winId())
            self._filter = _WinHotkeyFilter(self._on_win_hotkey)
            app.installNativeEventFilter(self._filter)
            ok_any = False
            for action, combo in mapping.items():
                mods, vk = parse_combo(combo)
                hk_id = GlobalHotkeys._next_id
                GlobalHotkeys._next_id += 1
                if user32.RegisterHotKey(self._win_hwnd, hk_id, mods | 0x4000, vk):  # MOD_NOREPEAT
                    self._win_ids[hk_id] = action
                    ok_any = True
                else:
                    self.failed[action] = "already used by another program"
                    log.warning("Kısayol kaydedilemedi (başka program kullanıyor olabilir): %s", pretty(combo))
            self.global_ok = ok_any or not mapping
            self.backend = "windows"
            log.info("Global kısayollar (Windows): %s", {a: pretty(c) for a, c in mapping.items()
                                                        if a not in self.failed})
            return True
        except Exception as exc:
            log.warning("Windows kısayolları başlatılamadı: %s", exc)
            self._stop_windows()
            return False

    def _on_win_hotkey(self, hk_id: int) -> None:
        action = self._win_ids.get(hk_id)
        if action:
            self.triggered.emit(action)

    def _start_pynput(self, mapping: dict[str, str]) -> bool:
        try:
            from pynput import keyboard  # type: ignore
            handlers = {combo: (lambda a=action: self.triggered.emit(a)) for action, combo in mapping.items()}
            if handlers:
                self._listener = keyboard.GlobalHotKeys(handlers)
                self._listener.daemon = True
                self._listener.start()
            self.global_ok = True
            self.backend = "pynput"
            log.info("Global kısayollar (pynput): %s", {a: pretty(c) for a, c in mapping.items()})
            return True
        except Exception as exc:
            log.warning("Global kısayollar başlatılamadı (%s); yalnızca pencere odaktayken çalışacak", exc)
            return False

    def _start_local(self, mapping: dict[str, str]) -> None:
        self.backend = "local"
        if self._parent is None:
            return
        for action, combo in mapping.items():
            sc = QShortcut(QKeySequence(to_qt(combo)), self._parent)
            sc.setContext(Qt.ApplicationShortcut)
            sc.activated.connect(lambda a=action: self.triggered.emit(a))
            self._shortcuts.append(sc)

    def _stop_windows(self) -> None:
        try:
            import ctypes
            for hk_id in list(self._win_ids):
                ctypes.windll.user32.UnregisterHotKey(self._win_hwnd, hk_id)
        except Exception:
            pass
        self._win_ids.clear()
        if self._filter is not None:
            app = QCoreApplication.instance()
            if app is not None:
                app.removeNativeEventFilter(self._filter)
            self._filter = None

    def stop(self) -> None:
        self._stop_windows()
        if self._listener is not None:
            try:
                self._listener.stop()
            except Exception:
                pass
            self._listener = None
        for sc in self._shortcuts:
            sc.setEnabled(False)
            sc.deleteLater()
        self._shortcuts.clear()


ALTGR_LETTERS_TR = set("qetwias<>1234567890ğüşi,.*-")  # Türkçe Q klavyede AltGr ile işaret üreten tuşlar
_QT_TO_PYNPUT = {
    "space": "<space>", "return": "<enter>", "enter": "<enter>", "esc": "<esc>", "tab": "<tab>",
    "up": "<up>", "down": "<down>", "left": "<left>", "right": "<right>", "home": "<home>", "end": "<end>",
    "pgup": "<page_up>", "pgdown": "<page_down>", "ins": "<insert>", "del": "<delete>",
    "backspace": "<backspace>", "pause": "<pause>", "print": "<print_screen>",
}


def from_qt(seq: str) -> str:
    """'Ctrl+Alt+Space' (Qt) → '<ctrl>+<alt>+<space>' (pynput)."""
    if not seq:
        return ""
    parts = seq.split("+") if seq != "+" else ["+"]
    out = []
    for p in parts:
        k = p.strip().lower()
        if k in ("ctrl", "alt", "shift"):
            out.append(f"<{k}>")
        elif k == "meta":
            out.append("<cmd>")
        elif k in _QT_TO_PYNPUT:
            out.append(_QT_TO_PYNPUT[k])
        elif len(k) > 1 and k[0] == "f" and k[1:].isdigit():
            out.append(f"<{k}>")
        else:
            out.append(k)
    return "+".join(out)


def validate(mapping: dict[str, str]) -> list[str]:
    """Kısayol listesinde sorunları bulur (çakışma, değiştiricisiz tuş, AltGr çakışması)."""
    problems = []
    seen: dict[str, str] = {}
    names = dict(ACTIONS)
    for action, combo in mapping.items():
        if not combo:
            continue
        label = names.get(action, action)
        if combo in seen:
            problems.append(f"{pretty(combo)} is used twice ({names.get(seen[combo], seen[combo])} / {label}).")
        seen[combo] = action
        parts = combo.split("+")
        mods = [p for p in parts if p in ("<ctrl>", "<alt>", "<shift>", "<cmd>")]
        key = parts[-1]
        is_fkey = key.startswith("<f") and key[2:-1].isdigit()
        if not mods and not is_fkey:
            problems.append(f"{pretty(combo)} has no Ctrl/Alt — it would fire while typing ({label}).")
        if "<ctrl>" in mods and "<alt>" in mods and len(key) == 1 and key in ALTGR_LETTERS_TR:
            problems.append(f"{pretty(combo)} equals AltGr+{key.upper()} on Turkish keyboards (types a symbol) ({label}).")
    return problems


class HotkeysDialog(QDialog):
    """Kısayolları gösterir ve yeniden atamaya izin verir."""

    def __init__(self, mapping: dict[str, str], global_ok: bool, parent=None, defaults: dict[str, str] | None = None,
                 failed: dict[str, str] | None = None):
        from PySide6.QtWidgets import QHBoxLayout, QKeySequenceEdit

        super().__init__(parent)
        self.defaults = dict(defaults or mapping)
        self.result_mapping: dict[str, str] | None = None
        self.setWindowTitle("Meeting Copilot — Hotkeys")
        self.setWindowFlag(Qt.WindowStaysOnTopHint, True)
        self.setMinimumWidth(560)
        self.setStyleSheet("""
            QDialog { background: #16181d; }
            QLabel { color: #e5e7eb; }
            QLabel#key { color: #f9fafb; background: #2a2e36; border: 1px solid #3f4652;
                         border-radius: 5px; padding: 3px 8px; font-family: Consolas, monospace; }
            QLabel#h { font-weight: 600; color: #f9fafb; }
            QLabel#hint { color: #9ca3af; }
            QLabel#warn { color: #fcd34d; }
            QKeySequenceEdit, QLineEdit { color: #f9fafb; background: #22252c; border: 1px solid #374151;
                         border-radius: 5px; padding: 3px 6px; font-family: Consolas, monospace; }
            QPushButton { color: #e5e7eb; background: #2a2e36; border: 1px solid #3f4652;
                          border-radius: 6px; padding: 5px 12px; }
            QPushButton:hover { background: #343944; }
            QPushButton#primary { background: #2563eb; border-color: #2563eb; color: white; }
        """)
        lay = QVBoxLayout(self)
        lay.addWidget(self._label("Global hotkeys — work even while Zoom/Teams is in front", "h"))
        hint = self._label("Click a box and press the new key combination. "
                           "Use Ctrl+Alt or Ctrl+Shift with a key, or an F-key.", "hint")
        hint.setWordWrap(True)
        lay.addWidget(hint)
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(6)
        self.edits: dict[str, QKeySequenceEdit] = {}
        for r, (action, desc) in enumerate(ACTIONS):
            edit = QKeySequenceEdit(QKeySequence(to_qt(mapping.get(action, ""))))
            try:
                edit.setMaximumSequenceLength(1)
            except AttributeError:
                pass
            edit.setMinimumWidth(170)
            edit.keySequenceChanged.connect(lambda _=None: self._check())
            self.edits[action] = edit
            clear = QPushButton("✕")
            clear.setToolTip("Remove this hotkey")
            clear.setFixedWidth(30)
            clear.clicked.connect(lambda _=False, e=edit: e.clear())
            grid.addWidget(edit, r, 0)
            grid.addWidget(clear, r, 1)
            grid.addWidget(QLabel(desc), r, 2)
        grid.setColumnStretch(2, 1)
        lay.addLayout(grid)
        self.warn = self._label("", "warn")
        self.warn.setWordWrap(True)
        lay.addWidget(self.warn)

        lay.addSpacing(4)
        lay.addWidget(self._label("Inside this window", "h"))
        grid2 = QGridLayout()
        grid2.setHorizontalSpacing(14)
        for i, (key, desc) in enumerate(LOCAL_ONLY):
            grid2.addWidget(self._label(key, "key"), i, 0, Qt.AlignLeft)
            grid2.addWidget(QLabel(desc), i, 1)
        grid2.setColumnStretch(1, 1)
        lay.addLayout(grid2)
        if failed:
            names = dict(ACTIONS)
            txt = "\n".join(f"⚠ {pretty(mapping.get(a, ''))} ({names.get(a, a)}): {why} — choose another combination."
                            for a, why in failed.items())
            lay.addWidget(self._label(txt, "warn"))
        if not global_ok:
            lay.addWidget(self._label("Global hotkeys are unavailable on this system — they work only while "
                                      "this window is focused.", "warn"))

        btns = QHBoxLayout()
        reset = QPushButton("Reset to defaults")
        reset.clicked.connect(self._reset)
        btns.addWidget(reset)
        btns.addStretch(1)
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        save = QPushButton("Save")
        save.setObjectName("primary")
        save.clicked.connect(self._save)
        btns.addWidget(cancel)
        btns.addWidget(save)
        lay.addSpacing(6)
        lay.addLayout(btns)
        self._check()

    @staticmethod
    def _label(text: str, name: str) -> QLabel:
        lab = QLabel(text)
        lab.setObjectName(name)
        return lab

    def current(self) -> dict[str, str]:
        return {a: from_qt(e.keySequence().toString(QKeySequence.PortableText)) for a, e in self.edits.items()}

    def _check(self) -> list[str]:
        problems = validate(self.current())
        self.warn.setText("\n".join("⚠ " + p for p in problems))
        return problems

    def _reset(self) -> None:
        for a, e in self.edits.items():
            e.setKeySequence(QKeySequence(to_qt(self.defaults.get(a, ""))))
        self._check()

    def _save(self) -> None:
        problems = self._check()
        if any("used twice" in p or "no Ctrl/Alt" in p for p in problems):
            return  # kesin hatalar düzeltilmeden kaydetme; AltGr uyarısı sadece uyarı
        self.result_mapping = self.current()
        self.accept()
