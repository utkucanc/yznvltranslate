import os
import sys
from unittest.mock import MagicMock, patch

import pytest

from core import app_paths


def test_source_mode_uses_cwd(tmp_path, monkeypatch):
    monkeypatch.delenv("NCA_DATA_DIR", raising=False)
    monkeypatch.delattr(sys, "frozen", raising=False)
    monkeypatch.chdir(tmp_path)

    assert os.path.normpath(app_paths.get_data_root()) == os.path.normpath(str(tmp_path))
    assert os.path.normpath(app_paths.get_appconfigs_dir()) == os.path.normpath(str(tmp_path / "AppConfigs"))
    assert os.path.normpath(app_paths.get_projects_root()) == os.path.normpath(str(tmp_path / "Project"))
    assert os.path.normpath(app_paths.get_log_path()) == os.path.normpath(str(tmp_path / "AppConfigs" / "app.log"))


def test_frozen_windows_uses_localappdata(tmp_path, monkeypatch):
    exe_dir = tmp_path / "ProgramFiles" / "NovelCeviriAraci"
    exe_dir.mkdir(parents=True)
    local_app_data = tmp_path / "LocalAppData"

    monkeypatch.delenv("NCA_DATA_DIR", raising=False)
    monkeypatch.setenv("LOCALAPPDATA", str(local_app_data))
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(exe_dir / "CeviriUygulamasi.exe"))
    monkeypatch.setattr(sys, "platform", "win32")

    expected_root = local_app_data / "NovelCeviriAraci"
    assert os.path.normpath(app_paths.get_data_root()) == os.path.normpath(str(expected_root))
    assert os.path.normpath(app_paths.get_appconfigs_dir()) == os.path.normpath(str(expected_root / "AppConfigs"))
    assert os.path.normpath(app_paths.get_log_path()) == os.path.normpath(
        str(expected_root / "AppConfigs" / "app.log")
    )


def test_portable_flag_uses_exe_dir_over_localappdata(tmp_path, monkeypatch):
    exe_dir = tmp_path / "PortableBuild"
    exe_dir.mkdir(parents=True)
    (exe_dir / "portable.flag").write_text("", encoding="utf-8")
    local_app_data = tmp_path / "LocalAppData"

    monkeypatch.delenv("NCA_DATA_DIR", raising=False)
    monkeypatch.setenv("LOCALAPPDATA", str(local_app_data))
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(exe_dir / "CeviriUygulamasi.exe"))
    monkeypatch.setattr(sys, "platform", "win32")

    assert os.path.normpath(app_paths.get_data_root()) == os.path.normpath(str(exe_dir))


def test_nca_data_dir_overrides_portable_and_frozen(tmp_path, monkeypatch):
    exe_dir = tmp_path / "PortableBuild"
    exe_dir.mkdir(parents=True)
    (exe_dir / "portable.flag").write_text("", encoding="utf-8")
    custom_dir = tmp_path / "CustomData"

    monkeypatch.setenv("NCA_DATA_DIR", str(custom_dir))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "LocalAppData"))
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(exe_dir / "CeviriUygulamasi.exe"))
    monkeypatch.setattr(sys, "platform", "win32")

    assert os.path.normpath(app_paths.get_data_root()) == os.path.normpath(str(custom_dir))


def test_get_resource_path_prefers_data_root_then_exe_dir(tmp_path, monkeypatch):
    exe_dir = tmp_path / "ProgramFiles" / "NovelCeviriAraci"
    local_app_data = tmp_path / "LocalAppData"
    data_root = local_app_data / "NovelCeviriAraci"
    (exe_dir / "AppConfigs" / "locales").mkdir(parents=True)
    (exe_dir / "AppConfigs" / "locales" / "tr.json").write_text("{}", encoding="utf-8")

    monkeypatch.delenv("NCA_DATA_DIR", raising=False)
    monkeypatch.setenv("LOCALAPPDATA", str(local_app_data))
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(exe_dir / "CeviriUygulamasi.exe"))
    monkeypatch.setattr(sys, "platform", "win32")

    # Veri klasöründe yoksa exe klasöründen gelir
    assert os.path.normpath(app_paths.get_resource_path("AppConfigs", "locales", "tr.json")) == os.path.normpath(
        str(exe_dir / "AppConfigs" / "locales" / "tr.json")
    )

    # Veri klasöründe varsa veri klasörü önceliklidir
    (data_root / "AppConfigs" / "locales").mkdir(parents=True)
    (data_root / "AppConfigs" / "locales" / "tr.json").write_text('{"custom": 1}', encoding="utf-8")
    assert os.path.normpath(app_paths.get_resource_path("AppConfigs", "locales", "tr.json")) == os.path.normpath(
        str(data_root / "AppConfigs" / "locales" / "tr.json")
    )


def test_frozen_migration_copies_without_deleting_and_asks_only_once(tmp_path, monkeypatch):
    exe_dir = tmp_path / "ProgramFiles" / "NovelCeviriAraci"
    local_app_data = tmp_path / "LocalAppData"

    (exe_dir / "AppConfigs").mkdir(parents=True)
    (exe_dir / "AppConfigs" / "app_settings.json").write_text('{"language": "tr"}', encoding="utf-8")
    (exe_dir / "AppConfigs" / "app.log").write_text("old log", encoding="utf-8")
    (exe_dir / "Project" / "Roman1" / "config").mkdir(parents=True)
    (exe_dir / "Project" / "Roman1" / "config" / "config.ini").write_text("[API]\n", encoding="utf-8")

    monkeypatch.delenv("NCA_DATA_DIR", raising=False)
    monkeypatch.setenv("LOCALAPPDATA", str(local_app_data))
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(exe_dir / "CeviriUygulamasi.exe"))
    monkeypatch.setattr(sys, "platform", "win32")

    should_ask, src, dst = app_paths.needs_frozen_data_migration()
    assert should_ask is True
    assert os.path.normpath(src) == os.path.normpath(str(exe_dir))
    assert os.path.normpath(dst) == os.path.normpath(str(local_app_data / "NovelCeviriAraci"))

    result = app_paths.copy_legacy_data_to_data_root(src, dst)
    assert result["copied"] == ["AppConfigs", "Project"]
    assert (local_app_data / "NovelCeviriAraci" / "AppConfigs" / "app_settings.json").exists()
    assert (local_app_data / "NovelCeviriAraci" / "Project" / "Roman1" / "config" / "config.ini").exists()
    assert (local_app_data / "NovelCeviriAraci" / "migrated_from.txt").exists()

    # Eski dosyalar silinmemiş veya taşınmamış olmalı
    assert (exe_dir / "AppConfigs" / "app_settings.json").exists()
    assert (exe_dir / "Project" / "Roman1" / "config" / "config.ini").exists()

    # İkinci kez sorulmamalı
    should_ask_again, _, _ = app_paths.needs_frozen_data_migration()
    assert should_ask_again is False


def test_ensure_app_structure_creates_dirs_in_fake_localappdata(tmp_path, monkeypatch):
    exe_dir = tmp_path / "ReadOnlyProgramFiles"
    exe_dir.mkdir(parents=True)
    local_app_data = tmp_path / "LocalAppData"

    monkeypatch.delenv("NCA_DATA_DIR", raising=False)
    monkeypatch.setenv("LOCALAPPDATA", str(local_app_data))
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(exe_dir / "CeviriUygulamasi.exe"))
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.chdir(exe_dir)

    from main_window import MainWindow

    fake_win = MagicMock()
    fake_win.startup_data = {"secret_migration": {}}
    fake_win._maybe_migrate_frozen_data = MagicMock()

    with patch("core.llm_provider.save_endpoints"):
        MainWindow._ensure_app_structure(fake_win)

    target_root = local_app_data / "NovelCeviriAraci"
    assert (target_root / "AppConfigs").is_dir()
    assert (target_root / "AppConfigs" / "Promts").is_dir()
    assert (target_root / "AppConfigs" / "APIKeys").is_dir()
    assert (target_root / "AppConfigs" / "APIKeys" / "MCP").is_dir()
    assert (target_root / "AppConfigs" / "themes").is_dir()
    assert not (exe_dir / "AppConfigs").exists()
