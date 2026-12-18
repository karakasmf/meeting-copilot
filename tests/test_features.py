"""Sihirbaz, tepsi, demo modu, GPU indirme, yeniden başlatma ve paketli mod testleri."""

from __future__ import annotations

import io
import json
import os
import time
import zipfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QDialog

import app.config as config
from app.ai.demo import DemoClient
from app.asr.transcriber import TranscriptEvent
from app import __version__
from app.config import Settings


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "CONFIG_DIR", tmp_path / "cfg")
    monkeypatch.setattr(config, "CONFIG_FILE", tmp_path / "cfg" / "settings.json")
    from PySide6.QtGui import QDesktopServices
    monkeypatch.setattr(QDesktopServices, "openUrl", staticmethod(lambda url: True))


@pytest.fixture
def qapp():
    app = QApplication.instance() or QApplication([])
    app.setQuitOnLastWindowClosed(False)
    app.setProperty("restart_requested", False)
    return app


class FakeMic:
    name = description = "Fake"

    def __init__(self, device=""):
        self.running = False

    def start(self, cb):
        self.running = True

    def stop(self):
        self.running = False


@pytest.fixture
def env(tmp_path, qapp, monkeypatch):
    import app.session as session_mod
    from app.session import Session
    from app.ui import settings_dialog, wizard
    from app.ui.overlay import Overlay
    store = {"key": ""}
    monkeypatch.setattr(session_mod, "MicSource", FakeMic)
    monkeypatch.setattr(session_mod, "SystemAudioSource", FakeMic)
    for mod in (settings_dialog, wizard):
        monkeypatch.setattr(mod, "get_api_key", lambda: store["key"])
        monkeypatch.setattr(mod, "set_api_key", lambda k: store.__setitem__("key", k) or True)
    s = Settings(data_dir=str(tmp_path / "data"), translate_to="tr")
    s.ensure_dirs()
    sess = Session(s, lambda e: None, lambda t: None, asr_factory=lambda: None, api_key="")
    ui = Overlay(s, sess)
    ui.show()
    sess.start()
    yield {"s": s, "sess": sess, "ui": ui, "app": qapp, "store": store}
    ui.hotkeys.stop()
    sess.translator.shutdown()


def with_dialog(app, open_fn, act, wait=0.3, cls=QDialog):
    state = {"done": False}

    def do():
        for w in app.topLevelWidgets():
            if isinstance(w, cls) and w.isVisible():
                act(w)
                state["done"] = True
                return
    QTimer.singleShot(int(wait * 1000), do)
    open_fn()
    return state["done"]


def pump(app, s=0.3):
    end = time.time() + s
    while time.time() < end:
        app.processEvents()
        time.sleep(0.01)


# --- Sihirbaz ------------------------------------------------------------------
def test_wizard_applies_choices(env):
    from PySide6.QtWidgets import QWizard
    ui, s, sess, app, store = env["ui"], env["s"], env["sess"], env["app"], env["store"]

    def act(w):
        w.meeting_lang.setCurrentIndex(w.meeting_lang.findData("en"))
        w.my_lang.setCurrentIndex(w.my_lang.findData("tr"))
        w.target_lang.setCurrentIndex(w.target_lang.findData("tr"))
        w.key_edit.setText("test-key-wizard")
        w.hide_capture.setChecked(True)
        w.monthly.setValue(7)
        w.accept()

    assert with_dialog(app, ui.open_wizard, act, cls=QWizard)
    assert (s.language, s.my_language, s.translate_to) == ("en", "tr", "tr")
    assert s.first_run_done and s.hide_from_capture and s.monthly_limit_usd == 7
    assert store["key"] == "test-key-wizard" and sess.api_key == "test-key-wizard"
    assert ui.src_combo.currentData() == "en" and sess.transcriber.language_for("me") == "tr"
    loaded = Settings.load()
    assert loaded.first_run_done and loaded.language == "en"


def test_wizard_demo_mode_when_no_key(env):
    from PySide6.QtWidgets import QWizard
    ui, s, sess, app = env["ui"], env["s"], env["sess"], env["app"]

    def act(w):
        w.key_edit.setText("")
        w.demo.setChecked(True)
        w.accept()

    assert with_dialog(app, ui.open_wizard, act, cls=QWizard)
    assert s.demo_mode and sess.demo and sess.has_api_key


def test_wizard_skip_marks_done(env):
    from PySide6.QtWidgets import QWizard
    ui, s, app = env["ui"], env["s"], env["app"]
    assert with_dialog(app, ui.open_wizard, lambda w: w.reject(), cls=QWizard)
    assert s.first_run_done and Settings.load().first_run_done
    assert s.language == "auto"           # atlanınca seçimler değişmez


def test_settings_can_reopen_wizard(env, monkeypatch):
    ui, app = env["ui"], env["app"]
    opened = []
    monkeypatch.setattr(ui, "open_wizard", lambda: opened.append(True))
    assert with_dialog(app, ui._open_settings, lambda d: d._open_wizard())
    assert opened == [True]


# --- Demo modu -------------------------------------------------------------------
def test_demo_mode_toggle_from_settings(env):
    ui, s, sess, app = env["ui"], env["s"], env["sess"], env["app"]
    got = []
    sess._on_event = got.append

    def enable(d):
        d.demo.setChecked(True)
        d._save()

    assert with_dialog(app, ui._open_settings, enable)
    assert sess.demo and s.demo_mode
    pump(app, 0.6)
    assert "DEMO MODE" in ui.status.text()
    sess._handle_event(TranscriptEvent("them", 5, "Hello there", True, "en", time.time(), 0.1, 0.5))
    deadline = time.time() + 3
    while time.time() < deadline and not any(getattr(e, "target", None) for e in got):
        time.sleep(0.05)
    assert any(type(e).__name__ == "TranslationEvent" and e.text.startswith("DEMO") for e in got)

    def disable(d):
        d.demo.setChecked(False)
        d._save()

    assert with_dialog(app, ui._open_settings, disable)
    assert not sess.demo and not sess.has_api_key          # anahtar yok → çeviri yok
    assert not isinstance(sess.translator.client_factory, type(DemoClient))


# --- Tepsi -------------------------------------------------------------------------
def test_tray_menu_actions(env):
    ui, sess = env["ui"], env["sess"]
    tray = ui.tray
    if tray.icon is None:
        pytest.skip("system tray not available in this environment")
    tray.refresh()
    assert tray.act_show.text() == "Hide window"
    tray.act_show.trigger()
    assert not ui.isVisible()
    tray.refresh()
    assert tray.act_show.text() == "Show window"
    tray.act_show.trigger()
    assert ui.isVisible()
    tray.refresh()
    assert tray.act_pause.text() == "Stop listening"
    tray.act_pause.trigger()
    assert not sess.listening
    tray.refresh()
    assert tray.act_pause.text() == "Start listening"


def test_tray_toggle_logic_without_system_tray(env):
    """Tepsi yoksa (bazı Linux masaüstleri) program yine çalışır."""
    from app.ui.tray import Tray
    ui = env["ui"]
    t = Tray.__new__(Tray)
    t.ui, t.icon = ui, None
    t.refresh()
    t.set_tooltip("x")
    t.hide()
    t._activated(None)


# --- GPU indirme -----------------------------------------------------------------
def _wheel_bytes(files: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, data in files.items():
            z.writestr(name, data)
    return buf.getvalue()


def test_gpu_download_extracts_only_dlls(tmp_path):
    from app import gpu_setup
    wheels = {
        "cublas.whl": _wheel_bytes({"nvidia/cublas/bin/cublas64_12.dll": b"A" * 1000,
                                     "nvidia/cublas/bin/cublasLt64_12.dll": b"B" * 1000,
                                     "nvidia/cublas/include/cublas.h": b"h"}),
        "cudnn.whl": _wheel_bytes({"nvidia/cudnn/bin/cudnn64_9.dll": b"C" * 1000,
                                    "nvidia/cudnn/bin/cudnn_ops64_9.dll": b"D" * 1000}),
    }
    meta = {
        "nvidia-cublas-cu12": {"releases": {
            "12.9.1.4": [{"filename": "x-win_amd64.whl", "url": "https://x/cublas.whl", "size": 2000}],
            "12.4.5.8": [{"filename": "old-win_amd64.whl", "url": "https://x/old.whl", "size": 1}],
            "13.0.0": [{"filename": "new-win_amd64.whl", "url": "https://x/new.whl", "size": 1}]}},
        "nvidia-cudnn-cu12": {"releases": {
            "9.10.2.21": [{"filename": "y-manylinux.whl", "url": "https://x/linux.whl", "size": 1},
                          {"filename": "y-win_amd64.whl", "url": "https://x/cudnn.whl", "size": 2000}]}},
    }

    def fetch(url, timeout=0):
        if url.startswith("https://pypi.org/pypi/"):
            pkg = url.split("/")[4]
            return io.BytesIO(json.dumps(meta[pkg]).encode())
        name = url.rsplit("/", 1)[1]
        assert name in wheels, f"wrong wheel chosen: {url}"
        return io.BytesIO(wheels[name])

    progress = []
    target = tmp_path / "cuda"
    gpu_setup.download_libraries(lambda m, p: progress.append(p), fetch=fetch, target=target)
    names = sorted(p.name for p in target.iterdir())
    assert names == ["cublas64_12.dll", "cublasLt64_12.dll", "cudnn64_9.dll", "cudnn_ops64_9.dll"]
    assert progress[-1] == 1.0 and all(0 <= p <= 1 for p in progress)


def test_gpu_download_failure_leaves_no_partial_files(tmp_path):
    from app import gpu_setup

    def fetch(url, timeout=0):
        raise OSError("network down")

    target = tmp_path / "cuda"
    with pytest.raises(OSError):
        gpu_setup.download_libraries(fetch=fetch, target=target)
    assert not target.exists()


@pytest.mark.parametrize("windows, pip_libs, downloaded, expect_button, expect_text", [
    (True, False, False, True, "not installed"),         # Windows, kütüphane yok → indirme düğmesi
    (True, True, False, False, "Python packages"),       # pip ile kurulu
    (True, False, True, False, "downloaded"),            # uygulama içinden indirilmiş
    (False, False, False, False, "not installed"),       # Windows dışı → düğme yok
])
def test_settings_gpu_section_shows_status(env, monkeypatch, windows, pip_libs, downloaded,
                                           expect_button, expect_text):
    import app.gpu_setup as gpu_setup
    import app.paths as paths
    monkeypatch.setattr(gpu_setup, "gpu_supported_platform", lambda: windows)
    monkeypatch.setattr(gpu_setup, "libraries_present", lambda *a, **k: downloaded)
    monkeypatch.setattr(paths, "pip_gpu_libraries_present", lambda: pip_libs)
    ui, app = env["ui"], env["app"]
    seen = {}

    def act(d):
        seen["label"] = d.gpu_label.text()
        seen["btn_visible"] = not d.gpu_btn.isHidden()
        d.reject()

    assert with_dialog(app, ui._open_settings, act)
    assert "Speech recognition" in seen["label"] and "GPU libraries" in seen["label"]
    assert expect_text in seen["label"]
    assert seen["btn_visible"] is expect_button


# --- Yeniden başlatma, odak, paketli mod ------------------------------------------
def test_restart_sets_flag_and_closes(env):
    ui, app = env["ui"], env["app"]
    ui.restart()
    assert app.property("restart_requested") is True
    app.setProperty("restart_requested", False)


def test_restart_command_dev_and_frozen(monkeypatch):
    import sys
    from app import paths
    prog, args = paths.restart_command()
    assert args == ["-m", "app"]
    monkeypatch.setattr(paths, "FROZEN", True)
    monkeypatch.setattr(sys, "executable", "C:/Program/MeetingCopilot.exe")
    assert paths.restart_command() == ("C:/Program/MeetingCopilot.exe", [])


def test_ask_hotkey_focuses_question_box(env):
    ui, app = env["ui"], env["app"]
    ui.hide()
    ui._on_hotkey("ask")
    pump(app, 0.2)
    assert ui.isVisible()


def test_resource_path_works_when_frozen(monkeypatch, tmp_path):
    import sys
    from app import paths
    (tmp_path / "app" / "assets").mkdir(parents=True)
    (tmp_path / "app" / "assets" / "icon.ico").write_bytes(b"x")
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path), raising=False)
    assert paths.resource_path("assets", "icon.ico").exists()
    monkeypatch.delattr(sys, "_MEIPASS")
    assert paths.resource_path("assets", "icon.ico").exists()   # geliştirme modunda da


def test_version_flag(capsys):
    from app.__main__ import main
    with pytest.raises(SystemExit) as e:
        main(["--version"])
    assert e.value.code == 0
    assert f"Meeting Copilot {__version__}" in capsys.readouterr().out


# --- Hakkında: lisans, güncelleme kontrolü, hata bildirimi -------------------------
def test_version_parsing_and_comparison():
    from app.about import is_newer, parse_version
    assert parse_version("v0.3.0") == (0, 3, 0)
    assert parse_version("1.2") == (1, 2, 0)
    assert parse_version("V2.0.1-beta") == (2, 0, 1)
    assert parse_version("latest") == ()
    assert is_newer("v0.4.0", "0.3.0") and is_newer("0.3.1", "0.3.0") and is_newer("1.0", "0.9.9")
    assert not is_newer("v0.3.0", "0.3.0") and not is_newer("0.2.9", "0.3.0")
    assert not is_newer("nightly", "0.3.0")


def test_update_check_results():
    import urllib.error

    from app import REPO_URL
    from app.about import RELEASES_API, RELEASES_URL, check_for_updates
    seen = []

    def newer(url):
        seen.append(url)
        return {"tag_name": "v0.4.0", "html_url": f"{REPO_URL}/releases/tag/v0.4.0"}

    r = check_for_updates(newer, current="0.3.0")
    assert seen == [RELEASES_API] and RELEASES_API.startswith("https://api.github.com/repos/")
    assert r.ok and r.newer and r.latest == "0.4.0" and r.url.endswith("/releases/tag/v0.4.0")
    assert "0.4.0" in r.message

    r = check_for_updates(lambda u: {"tag_name": "v0.3.0"}, current="0.3.0")
    assert r.ok and not r.newer and "latest version" in r.message

    # Depo dışına giden bir bağlantı asla açılmaz
    r = check_for_updates(lambda u: {"tag_name": "v9.0.0", "html_url": "https://example.com/x"}, current="0.3.0")
    assert r.newer and r.url == RELEASES_URL

    def http(code):
        def f(url):
            raise urllib.error.HTTPError(url, code, "x", {}, None)
        return f

    r = check_for_updates(http(404))
    assert r.ok and not r.newer and "No releases" in r.message
    r = check_for_updates(http(403))
    assert not r.ok and "try again later" in r.message
    r = check_for_updates(http(500))
    assert not r.ok and "500" in r.message

    def offline(url):
        raise urllib.error.URLError("no network")
    r = check_for_updates(offline)
    assert not r.ok and "internet" in r.message
    r = check_for_updates(lambda u: {"tag_name": "nightly"})
    assert not r.ok
    r = check_for_updates(lambda u: None)            # bozuk yanıt programı çökertmez
    assert not r.ok


def test_system_info_has_no_personal_data(tmp_path, monkeypatch):
    from app.about import bug_report_text, system_info
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-secret-123")
    s = Settings(data_dir=str(tmp_path / "data"))
    s.model = str(tmp_path / "my-model")               # yerel model yolu gizlenmeli
    info = system_info(s, "large-v3-turbo · CUDA")
    assert f"Meeting Copilot {__version__}" in info and "large-v3-turbo · CUDA" in info
    assert "custom (local path)" in info
    for secret in ("sk-ant", str(tmp_path), os.path.expanduser("~"), os.environ.get("USER", "\0"),
                   os.environ.get("USERNAME", "\0")):
        assert secret not in info
    report = bug_report_text(s)
    assert "What happened?" in report and f"Meeting Copilot {__version__}" in report


def test_license_and_docs_found():
    from app.paths import doc_path
    lic = doc_path("LICENSE")
    assert lic is not None and "GNU GENERAL PUBLIC LICENSE" in lic.read_text(encoding="utf-8")[:200]
    assert "Version 3" in lic.read_text(encoding="utf-8")[:200]
    notices = doc_path("THIRD_PARTY_NOTICES.md")
    assert notices is not None and "GNU General Public License v3.0" in notices.read_text(encoding="utf-8")
    assert doc_path("does-not-exist.txt") is None


def test_settings_about_section(env, monkeypatch):
    from PySide6.QtGui import QDesktopServices, QGuiApplication

    import app.about as about
    from app import REPO_URL
    from app.ui import settings_dialog
    ui, app = env["ui"], env["app"]
    opened = []
    monkeypatch.setattr(QDesktopServices, "openUrl", staticmethod(lambda url: opened.append(url.toString()) or True))
    monkeypatch.setattr(about, "_http_get_json",
                        lambda url, timeout=8.0: {"tag_name": "v9.9.9", "html_url": f"{REPO_URL}/releases/tag/v9.9.9"})
    monkeypatch.setattr(settings_dialog.sys, "platform", "linux")   # Not Defteri yerine varsayılan uygulama
    seen = {}

    def act(d):
        texts = " ".join(lab.text() for lab in d.findChildren(settings_dialog.QLabel))
        seen["texts"] = texts
        d._check_updates()
        deadline = time.time() + 3
        while d.update_btn.isEnabled() is False and time.time() < deadline:
            app.processEvents()
            time.sleep(0.01)
        seen["msg"] = d.about_msg.text()
        seen["download"] = not d.download_btn.isHidden()
        d.download_btn.click()
        d._report_bug()
        seen["clip"] = QGuiApplication.clipboard().text()
        seen["bug_msg"] = d.about_msg.text()
        d._open_doc("LICENSE")
        d._open_doc("THIRD_PARTY_NOTICES.md")
        d.reject()

    assert with_dialog(app, ui._open_settings, act)
    assert f"version {__version__}" in seen["texts"] and "github.com/karakasmf/meeting-copilot" in seen["texts"]
    assert "GNU General Public License v3.0" in seen["texts"]
    assert "© 2026 Meeting Copilot contributors" in seen["texts"]
    assert "no telemetry" in seen["texts"].lower()
    assert "9.9.9" in seen["msg"] and seen["download"]
    assert f"{REPO_URL}/releases/tag/v9.9.9" in opened
    assert f"{REPO_URL}/issues/new" in opened
    assert f"Meeting Copilot {__version__}" in seen["clip"] and "sk-ant" not in seen["clip"]
    assert "clipboard" in seen["bug_msg"]
    assert any(u.startswith("file://") and u.endswith("/LICENSE") for u in opened)
    assert any(u.endswith("THIRD_PARTY_NOTICES.md") for u in opened)


def test_settings_log_folder_button(env, monkeypatch):
    from PySide6.QtGui import QDesktopServices
    from PySide6.QtWidgets import QPushButton
    ui, app = env["ui"], env["app"]
    opened = []
    monkeypatch.setattr(QDesktopServices, "openUrl", staticmethod(lambda url: opened.append(url.toString()) or True))

    def act(d):
        btn = next(b for b in d.findChildren(QPushButton) if b.text() == "Open log folder")
        btn.click()
        d.reject()

    assert with_dialog(app, ui._open_settings, act)
    assert any(u.endswith("/data/logs") for u in opened)


# --- Sürüm notları ---------------------------------------------------------------
def test_changelog_has_current_version_and_release_notes():
    import importlib.util
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent
    spec = importlib.util.spec_from_file_location("release_notes", root / "packaging" / "release_notes.py")
    rn = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rn)
    changelog = (root / "CHANGELOG.md").read_text(encoding="utf-8")
    notes = rn.section(changelog, f"v{__version__}")         # sürüm notu yazılmadan yayımlanmaz
    assert "### " in notes and "## [" not in notes and "releases/tag" not in notes
    assert "First public release" in notes
    with pytest.raises(SystemExit):
        rn.section(changelog, "v99.0.0")
    from app.paths import doc_path
    assert doc_path("CHANGELOG.md") is not None


def test_settings_whats_new_opens_changelog(env, monkeypatch):
    from PySide6.QtGui import QDesktopServices
    from PySide6.QtWidgets import QPushButton

    from app.ui import settings_dialog
    ui, app = env["ui"], env["app"]
    opened = []
    monkeypatch.setattr(QDesktopServices, "openUrl", staticmethod(lambda url: opened.append(url.toString()) or True))
    monkeypatch.setattr(settings_dialog.sys, "platform", "linux")

    def act(d):
        next(b for b in d.findChildren(QPushButton) if b.text() == "What's new").click()
        d.reject()

    assert with_dialog(app, ui._open_settings, act)
    assert any(u.endswith("CHANGELOG.md") for u in opened)


def test_wizard_suggests_system_language_on_first_run(env, monkeypatch):
    from PySide6.QtWidgets import QWizard
    from app.ui import wizard
    ui, s, app = env["ui"], env["s"], env["app"]
    s.translate_to, s.first_run_done = "off", False
    monkeypatch.setattr(wizard, "suggested_target", lambda: "de")
    seen = {}

    def act(w):
        seen["target"] = w.target_lang.currentData()
        w.reject()

    assert with_dialog(app, ui.open_wizard, act, cls=QWizard)
    assert seen["target"] == "de"


def test_wizard_keeps_choice_after_first_run(env, monkeypatch):
    from PySide6.QtWidgets import QWizard
    from app.ui import wizard
    ui, s, app = env["ui"], env["s"], env["app"]
    s.translate_to, s.first_run_done = "off", True      # kullanıcı bilerek kapatmış
    monkeypatch.setattr(wizard, "suggested_target", lambda: "de")
    seen = {}

    def act(w):
        seen["target"] = w.target_lang.currentData()
        w.reject()

    assert with_dialog(app, ui.open_wizard, act, cls=QWizard)
    assert seen["target"] == "off"


def test_log_records_version_at_start(tmp_path):
    import logging
    from app import __version__
    from app.__main__ import setup_logging
    root = logging.getLogger()
    old = root.handlers[:]
    for h in old:
        root.removeHandler(h)
    try:
        log_file = setup_logging(Settings(data_dir=str(tmp_path)), debug=False)
        for h in root.handlers:
            h.flush()
        assert f"Meeting Copilot {__version__} starting" in log_file.read_text(encoding="utf-8")
    finally:
        for h in root.handlers[:]:
            root.removeHandler(h)
            h.close()
        for h in old:
            root.addHandler(h)
