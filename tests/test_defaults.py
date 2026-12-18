"""0.4.1: tarafsız varsayılan çeviri dili ve _genel → _general klasör taşıma."""

from __future__ import annotations

import pytest

from app.ai.context import GENERAL, OLD_GENERAL, list_profiles, load_context, migrate_general_folder
from app.ai.demo import DemoClient
from app.ai.assistant import AnswerAssistant
from app.config import Settings
from app.languages import fallback_target, suggested_target


# --- Varsayılan çeviri dili ---------------------------------------------------
def test_translation_is_off_by_default():
    assert Settings().translate_to == "off"


@pytest.mark.parametrize("loc, expected", [
    ("tr-TR", "tr"), ("de_DE", "de"), ("ja", "ja"), ("pt-BR", "pt"),
    ("en-US", "off"), ("en-GB", "off"),          # İngilizce sistemde çeviri önerilmez
    ("pl-PL", "off"), ("", "off"),                # listede olmayan dil / bilinmeyen sistem
])
def test_suggested_target_follows_system_language(loc, expected):
    assert suggested_target(loc) == expected


@pytest.mark.parametrize("loc, expected", [("tr-TR", "tr"), ("en-US", "en"), ("", "en")])
def test_fallback_target(loc, expected):
    assert fallback_target(loc) == expected


def test_saved_turkish_setting_is_kept(tmp_path, monkeypatch):
    import app.config as config
    monkeypatch.setattr(config, "CONFIG_DIR", tmp_path)
    monkeypatch.setattr(config, "CONFIG_FILE", tmp_path / "settings.json")
    Settings(translate_to="tr").save()
    assert Settings.load().translate_to == "tr"


def test_demo_gist_line_follows_language(tmp_path):
    def answer(native):
        a = AnswerAssistant(DemoClient, None, lambda e: None, native=native)
        req = a.build_request([("Them", "What is the timeline?")])
        with DemoClient().messages.stream(**req) as st:
            return "".join(st.text_stream)
    assert "German: " in answer("de")
    assert "Turkish" not in answer("off") and "Bu bir demo" not in answer("off")


# --- _genel → _general --------------------------------------------------------
def test_old_general_folder_is_renamed(tmp_path):
    (tmp_path / OLD_GENERAL).mkdir()
    (tmp_path / OLD_GENERAL / "cv.md").write_text("CV", encoding="utf-8")
    migrate_general_folder(tmp_path)
    assert not (tmp_path / OLD_GENERAL).exists()
    assert (tmp_path / GENERAL / "cv.md").read_text(encoding="utf-8") == "CV"


def test_both_folders_merge_without_overwriting(tmp_path):
    old, new = tmp_path / OLD_GENERAL, tmp_path / GENERAL
    old.mkdir()
    new.mkdir()
    (old / "intro.md").write_text("old intro", encoding="utf-8")
    (old / "cv.md").write_text("old cv", encoding="utf-8")
    (new / "cv.md").write_text("new cv", encoding="utf-8")
    migrate_general_folder(tmp_path)
    assert (new / "intro.md").read_text(encoding="utf-8") == "old intro"
    assert (new / "cv.md").read_text(encoding="utf-8") == "new cv"       # üzerine yazılmadı
    assert (old / "cv.md").read_text(encoding="utf-8") == "old cv"       # eski yerinde kaldı
    text, files = load_context(tmp_path)                                  # ve hâlâ okunuyor
    assert "old cv" in text and "new cv" in text and "old intro" in text
    assert OLD_GENERAL not in list_profiles(tmp_path) and GENERAL not in list_profiles(tmp_path)


def test_failed_move_keeps_files_readable(tmp_path, monkeypatch):
    from pathlib import Path
    (tmp_path / OLD_GENERAL).mkdir()
    (tmp_path / OLD_GENERAL / "cv.md").write_text("locked cv", encoding="utf-8")

    def boom(self, target):
        raise PermissionError("file is open")
    monkeypatch.setattr(Path, "rename", boom)
    migrate_general_folder(tmp_path)                                      # hata fırlatmaz
    assert (tmp_path / OLD_GENERAL / "cv.md").exists()
    text, _ = load_context(tmp_path)
    assert "locked cv" in text


def test_ensure_dirs_migrates(tmp_path):
    s = Settings(data_dir=str(tmp_path / "data"))
    old = s.context_dir / OLD_GENERAL
    old.mkdir(parents=True)
    (old / "cv.md").write_text("CV", encoding="utf-8")
    s.ensure_dirs()
    assert (s.context_dir / GENERAL / "cv.md").exists() and not old.exists()


def test_nothing_to_migrate_is_harmless(tmp_path):
    migrate_general_folder(tmp_path)
    migrate_general_folder(tmp_path / "missing")
    assert not (tmp_path / GENERAL).exists()
