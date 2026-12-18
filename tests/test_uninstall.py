"""Kaldırma sırasında kişisel verileri isteğe bağlı silme (onay kutulu pencere)."""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication

import app.cleanup as cleanup
import app.config as config
import app.paths as paths
from app.config import Settings


@pytest.fixture
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def world(tmp_path, monkeypatch):
    """Sahte bir kullanıcı: Belgeler\\MeetingCopilot, %LOCALAPPDATA%\\MeetingCopilot, kayıtlı API anahtarı."""
    local = tmp_path / "Local" / "MeetingCopilot"
    monkeypatch.setattr(config, "CONFIG_DIR", local)
    monkeypatch.setattr(config, "CONFIG_FILE", local / "settings.json")
    monkeypatch.setattr(paths, "local_data_dir", lambda: local)
    monkeypatch.setattr(paths, "cuda_dir", lambda: local / "cuda")
    keystore = {"key": "sk-test"}
    import app.ai.keys as keys
    monkeypatch.setattr(keys, "stored_key_present", lambda: bool(keystore["key"]))
    monkeypatch.setattr(keys, "set_api_key", lambda k: keystore.__setitem__("key", k) or True)

    s = Settings(data_dir=str(tmp_path / "Documents" / "MeetingCopilot"))
    s.ensure_dirs()
    s.save()
    data = tmp_path / "Documents" / "MeetingCopilot"
    (data / "transcripts" / "meeting_1.md").write_text("hello", encoding="utf-8")
    (data / "transcripts" / "meeting_2.md").write_text("world", encoding="utf-8")
    (data / "models" / "small").mkdir(parents=True)
    (data / "models" / "small" / "model.bin").write_bytes(b"\0" * 5000)
    (data / "logs").mkdir()
    (data / "logs" / "app.log").write_text("log", encoding="utf-8")
    (local / "cuda").mkdir(parents=True)
    (local / "cuda" / "cublas64_12.dll").write_bytes(b"\0" * 3000)
    (local / "usage.json").write_text("{}", encoding="utf-8")
    return {"s": s, "data": data, "local": local, "keystore": keystore, "tmp": tmp_path}


def items_by_key(items):
    return {it.key: it for it in items}


def test_collect_items_reports_what_exists(world):
    items = items_by_key(cleanup.collect_items(world["s"]))
    assert list(items) == ["transcripts", "context", "models", "gpu", "settings", "api_key"]
    assert items["transcripts"].available and items["transcripts"].files == 2
    assert items["models"].size == 5000 and items["models"].files == 0
    assert items["gpu"].size == 3000
    assert items["api_key"].available and items["api_key"].summary == "stored"
    assert "2 files" in items["transcripts"].summary


def test_nothing_selected_deletes_nothing(world):
    items = cleanup.collect_items(world["s"])
    errors = cleanup.remove_items(items, set(), world["s"])
    assert errors == []
    assert (world["data"] / "transcripts" / "meeting_1.md").exists()
    assert (world["local"] / "cuda" / "cublas64_12.dll").exists()
    assert world["keystore"]["key"] == "sk-test"


def test_only_selected_items_are_deleted(world):
    items = cleanup.collect_items(world["s"])
    errors = cleanup.remove_items(items, {"models", "gpu"}, world["s"])
    assert errors == []
    assert not (world["data"] / "models").exists()
    assert not (world["local"] / "cuda").exists()
    assert (world["data"] / "transcripts" / "meeting_1.md").exists()       # seçilmedi → kaldı
    assert (world["local"] / "settings.json").exists()
    assert world["keystore"]["key"] == "sk-test"


def test_select_everything_removes_all_and_empty_folders(world):
    items = cleanup.collect_items(world["s"])
    cleanup.remove_items(items, {it.key for it in items}, world["s"])
    assert not world["data"].exists()                    # boş kalan Belgeler\MeetingCopilot da gider
    assert not world["local"].exists()
    assert world["keystore"]["key"] == ""


def test_unknown_files_keep_parent_folder(world):
    """Kullanıcının kendi koyduğu bir dosya varsa ana klasör silinmez."""
    (world["data"] / "my-notes.txt").write_text("mine", encoding="utf-8")
    items = cleanup.collect_items(world["s"])
    cleanup.remove_items(items, {it.key for it in items}, world["s"])
    assert (world["data"] / "my-notes.txt").exists()


def test_custom_context_folder_is_never_deleted(world):
    own = world["tmp"] / "MyProjects" / "context"
    own.mkdir(parents=True)
    (own / "cv.md").write_text("cv", encoding="utf-8")
    world["s"].context_folder = str(own)
    items = items_by_key(cleanup.collect_items(world["s"]))
    assert "never deleted" in items["context"].note
    cleanup.remove_items(list(items.values()), set(items), world["s"])
    assert (own / "cv.md").exists()


def test_locked_file_is_reported_not_fatal(world, monkeypatch):
    real = cleanup._remove_path

    def flaky(p):
        if p.name == "logs":
            raise PermissionError(13, "The process cannot access the file", str(p))
        real(p)
    monkeypatch.setattr(cleanup, "_remove_path", flaky)
    items = cleanup.collect_items(world["s"])
    errors = cleanup.remove_items(items, {"settings", "transcripts"}, world["s"])
    assert len(errors) == 1 and "logs" in errors[0]
    assert not (world["data"] / "transcripts").exists()


def test_human_size():
    assert cleanup.human_size(512) == "512 bytes"
    assert cleanup.human_size(1536) == "1.5 KB"
    assert cleanup.human_size(int(1.5 * 1024 ** 3)) == "1.5 GB"


def test_dialog_defaults_keep_everything(qapp, world):
    from app.ui.uninstall_dialog import UninstallDialog
    items = cleanup.collect_items(world["s"])
    d = UninstallDialog(items, world["s"])
    assert d.selected() == set()
    assert d.ok.text() == "Keep my data and continue" and d.warn.isHidden()
    d.ok.click()
    from PySide6.QtWidgets import QDialog
    assert d.result() == QDialog.DialogCode.Accepted and d.deleted == set()
    assert (world["data"] / "transcripts" / "meeting_1.md").exists()


def test_dialog_checkboxes_delete_selection(qapp, world):
    from app.ui.uninstall_dialog import UninstallDialog
    items = cleanup.collect_items(world["s"])
    d = UninstallDialog(items, world["s"])
    d.boxes["transcripts"].setChecked(True)
    d.boxes["api_key"].setChecked(True)
    assert d.ok.text() == "Delete selected and continue" and not d.warn.isHidden()
    d.ok.click()
    assert d.deleted == {"transcripts", "api_key"}
    assert not (world["data"] / "transcripts").exists()
    assert world["keystore"]["key"] == ""
    assert (world["data"] / "models" / "small" / "model.bin").exists()


def test_dialog_select_all_and_unavailable_items(qapp, world):
    import shutil

    from app.ui.uninstall_dialog import UninstallDialog
    shutil.rmtree(world["local"] / "cuda")
    world["keystore"]["key"] = ""
    items = cleanup.collect_items(world["s"])
    d = UninstallDialog(items, world["s"])
    assert not d.boxes["gpu"].isEnabled() and not d.boxes["api_key"].isEnabled()
    assert "nothing to delete" in d.boxes["gpu"].text() and "not stored" in d.boxes["api_key"].text()
    d.select_all.setChecked(True)
    assert "gpu" not in d.selected() and "api_key" not in d.selected()
    assert {"transcripts", "models", "settings"} <= d.selected()
    d.boxes["models"].setChecked(False)
    assert not d.select_all.isChecked()                 # biri kaldırılınca "Select all" işareti kalkar
    assert "transcripts" in d.selected()                # ama diğerleri seçili kalır
    d.select_all.setChecked(True)
    d.select_all.setChecked(False)
    assert d.selected() == set()


def test_uninstall_mode_via_command_line(qapp, world, monkeypatch):
    """--uninstall-dialog günlük dosyası açmadan pencereyi gösterir ve 0 döner."""
    from app import __main__ as main_mod
    from app.ui import uninstall_dialog
    shown = {}

    def fake_exec(self):
        shown["labels"] = [cb.text() for cb in self.boxes.values()]
        self.reject()                     # pencere kapatıldı → hiçbir şey silinmez
        return 0
    monkeypatch.setattr(uninstall_dialog.UninstallDialog, "exec", fake_exec)
    monkeypatch.setattr(main_mod, "setup_logging", lambda *a: pytest.fail("log opened"))
    monkeypatch.setattr(config.Settings, "load", classmethod(lambda cls: world["s"]))
    assert main_mod.main(["--uninstall-dialog"]) == 0
    assert any(t.startswith("Meeting transcripts") for t in shown["labels"])
    assert (world["data"] / "transcripts" / "meeting_1.md").exists()


def test_uninstall_mode_never_blocks_on_error(qapp, monkeypatch):
    from app.ui import uninstall_dialog
    monkeypatch.setattr(config.Settings, "load", classmethod(lambda cls: (_ for _ in ()).throw(ValueError("x"))))
    assert uninstall_dialog.run_uninstall_dialog() == 0


def test_installer_script_runs_dialog_and_cleans_upgrades():
    from pathlib import Path
    iss = (Path(__file__).resolve().parent.parent / "packaging" / "installer.iss").read_text(encoding="utf-8")
    assert "--uninstall-dialog" in iss and "UninstallSilent()" in iss and "usUninstall" in iss
    assert 'Type: filesandordirs; Name: "{app}\\_internal"' in iss
    assert "CloseApplications=yes" in iss
    assert all(ord(c) < 128 for c in iss)
