"""
tests/test_secret_store.py — core/secret_store.py, anahtar rotasyonu ve göç testleri.

Qt gerektirmez. Sahte (in-memory) keyring arka ucu ve keyring yokluğu senaryolarını
test eder; hiçbir log kaydında gerçek anahtar değerinin geçmediğini doğrular.
"""

import configparser
import json
import logging
import sys
import types
from pathlib import Path

import pytest

from core import free_translators, llm_provider, secret_store


class _FakePasswordDeleteError(Exception):
    pass


class _FakeKeyringModule:
    """In-memory sahte keyring modülü."""

    def __init__(self, fail_on_set: bool = False, corrupt_verify: bool = False):
        self.store: dict[tuple[str, str], str] = {}
        self.fail_on_set = fail_on_set
        self.corrupt_verify = corrupt_verify

    class _Backend:
        pass

    def get_keyring(self):
        return self._Backend()

    def set_keyring(self, kr):
        pass

    def get_password(self, service: str, username: str):
        val = self.store.get((service, username))
        if self.corrupt_verify and val is not None:
            return "CORRUPTED_VALUE"
        return val

    def set_password(self, service: str, username: str, password: str):
        if self.fail_on_set:
            raise RuntimeError("Fake keyring write error")
        self.store[(service, username)] = password

    def delete_password(self, service: str, username: str):
        if (service, username) not in self.store:
            raise _FakePasswordDeleteError("not found")
        del self.store[(service, username)]


def _install_fake_keyring(monkeypatch, fail_on_set: bool = False, corrupt_verify: bool = False):
    fake_kr = _FakeKeyringModule(fail_on_set=fail_on_set, corrupt_verify=corrupt_verify)
    errors_mod = types.ModuleType("keyring.errors")

    class KeyringError(Exception):
        pass

    class NoKeyringError(KeyringError):
        pass

    errors_mod.KeyringError = KeyringError
    errors_mod.NoKeyringError = NoKeyringError
    errors_mod.PasswordDeleteError = _FakePasswordDeleteError

    fake_kr_pkg = types.ModuleType("keyring")
    fake_kr_pkg.get_keyring = fake_kr.get_keyring
    fake_kr_pkg.set_keyring = fake_kr.set_keyring
    fake_kr_pkg.get_password = fake_kr.get_password
    fake_kr_pkg.set_password = fake_kr.set_password
    fake_kr_pkg.delete_password = fake_kr.delete_password
    fake_kr_pkg.errors = errors_mod

    monkeypatch.setitem(sys.modules, "keyring", fake_kr_pkg)
    monkeypatch.setitem(sys.modules, "keyring.errors", errors_mod)
    secret_store._reset_warning_state_for_tests()
    return fake_kr


def _uninstall_keyring(monkeypatch):
    monkeypatch.setitem(sys.modules, "keyring", None)
    monkeypatch.setitem(sys.modules, "keyring.errors", None)
    secret_store._reset_warning_state_for_tests()


def test_secret_store_crud_with_fake_keyring(monkeypatch, tmp_path):
    fake_kr = _install_fake_keyring(monkeypatch)
    assert secret_store.is_keyring_available() is True

    assert secret_store.set_secret("apikey:AnaHesap", "PLACEHOLDER_KEY_1", base_dir=str(tmp_path)) is True
    assert fake_kr.store[(secret_store.SERVICE_NAME, "apikey:AnaHesap")] == "PLACEHOLDER_KEY_1"
    assert secret_store.get_secret("apikey:AnaHesap", base_dir=str(tmp_path)) == "PLACEHOLDER_KEY_1"

    assert secret_store.delete_secret("apikey:AnaHesap", base_dir=str(tmp_path)) is True
    assert secret_store.get_secret("apikey:AnaHesap", base_dir=str(tmp_path)) is None


def test_fallback_to_legacy_files_when_keyring_missing(monkeypatch, tmp_path, caplog):
    _uninstall_keyring(monkeypatch)

    with caplog.at_level(logging.WARNING):
        assert secret_store.is_keyring_available() is False
        assert any("eski dosya tabanlı" in rec.message for rec in caplog.records)

        assert secret_store.set_secret("apikey:Yedek", "LEGACY_SECRET_1", base_dir=str(tmp_path)) is True
        legacy_file = tmp_path / "AppConfigs" / "APIKeys" / "Yedek.txt"
        assert legacy_file.exists()
        assert legacy_file.read_text(encoding="utf-8") == "LEGACY_SECRET_1"
        assert secret_store.get_secret("apikey:Yedek", base_dir=str(tmp_path)) == "LEGACY_SECRET_1"

        assert secret_store.delete_secret("apikey:Yedek", base_dir=str(tmp_path)) is True
        assert not legacy_file.exists()
        assert secret_store.get_secret("apikey:Yedek", base_dir=str(tmp_path)) is None


def test_keypool_rotation_unchanged_with_keyring(monkeypatch, tmp_path):
    _install_fake_keyring(monkeypatch)
    monkeypatch.setattr(llm_provider, "MCP_KEYS_FOLDER", str(tmp_path / "AppConfigs" / "APIKeys" / "MCP"))
    monkeypatch.chdir(tmp_path)

    llm_provider.save_api_keys("ep_test", ["K_ONE", "K_TWO", "K_THREE"])
    mcp_file = tmp_path / "AppConfigs" / "APIKeys" / "MCP" / "ep_test.txt"
    assert mcp_file.read_text(encoding="utf-8") == secret_store.KEYRING_PLACEHOLDER

    pool_rot = llm_provider.KeyPool("ep_test", use_rotation=True)
    assert pool_rot.has_keys() is True
    assert [pool_rot.get_key() for _ in range(4)] == ["K_ONE", "K_TWO", "K_THREE", "K_ONE"]

    pool_no_rot = llm_provider.KeyPool("ep_test", use_rotation=False)
    assert [pool_no_rot.get_key() for _ in range(3)] == ["K_ONE", "K_ONE", "K_ONE"]


def test_free_translators_config_uses_keyring_and_placeholder(monkeypatch, tmp_path):
    _install_fake_keyring(monkeypatch)
    settings_path = tmp_path / "AppConfigs" / "app_settings.json"
    monkeypatch.setattr(free_translators, "_SETTINGS_PATH", str(settings_path))
    monkeypatch.chdir(tmp_path)

    ok = free_translators.save_free_translators_config(
        {
            "deepl_keys": ["DEEPL_TEST_A", "DEEPL_TEST_B"],
            "deepl_use_rotation": True,
            "yandex_keys": ["YANDEX_TEST_A"],
            "yandex_use_rotation": False,
        }
    )
    assert ok is True

    raw = json.loads(settings_path.read_text(encoding="utf-8"))
    assert raw["deepl_keys"] == [secret_store.KEYRING_PLACEHOLDER]
    assert raw["deepl_api_key"] == secret_store.KEYRING_PLACEHOLDER
    assert raw["yandex_keys"] == [secret_store.KEYRING_PLACEHOLDER]
    assert "DEEPL_TEST_A" not in settings_path.read_text(encoding="utf-8")
    assert "YANDEX_TEST_A" not in settings_path.read_text(encoding="utf-8")

    loaded = free_translators.load_free_translators_config()
    assert loaded["deepl_keys"] == ["DEEPL_TEST_A", "DEEPL_TEST_B"]
    assert loaded["yandex_keys"] == ["YANDEX_TEST_A"]


def test_migration_copies_verifies_replaces_and_logs_no_secrets(monkeypatch, tmp_path, caplog):
    fake_kr = _install_fake_keyring(monkeypatch)

    # 1. AppConfigs/APIKeys/Main.txt
    apikeys_dir = tmp_path / "AppConfigs" / "APIKeys"
    apikeys_dir.mkdir(parents=True)
    (apikeys_dir / "Main.txt").write_text("SECRET_MAIN_999", encoding="utf-8")

    # 2. AppConfigs/APIKeys/MCP/ep1.txt
    mcp_dir = apikeys_dir / "MCP"
    mcp_dir.mkdir(parents=True)
    (mcp_dir / "ep1.txt").write_text("SECRET_MCP_1\nSECRET_MCP_2", encoding="utf-8")

    # 3. AppConfigs/app_settings.json
    settings_path = tmp_path / "AppConfigs" / "app_settings.json"
    settings_path.write_text(
        json.dumps({"deepl_keys": ["SECRET_DEEPL_1"], "yandex_api_key": "SECRET_YANDEX_1"}),
        encoding="utf-8",
    )

    # 4. Project/Roman1/config/config.ini
    proj_cfg_dir = tmp_path / "Project" / "Roman1" / "config"
    proj_cfg_dir.mkdir(parents=True)
    cfg = configparser.ConfigParser()
    cfg["API"] = {"gemini_api_key": "SECRET_PROJ_GEMINI", "api_key_name": "Main"}
    cfg["DEEPL"] = {"deepl_api": "SECRET_PROJ_DEEPL"}
    with open(proj_cfg_dir / "config.ini", "w", encoding="utf-8") as f:
        cfg.write(f)

    with caplog.at_level(logging.INFO):
        summary = secret_store.migrate_plaintext_secrets(base_dir=str(tmp_path))

    assert summary["keyring_available"] is True
    assert summary["migrated"] == 6
    assert summary["failed"] == 0

    # Dosyalar yer tutucuyla değişmiş olmalı
    assert (apikeys_dir / "Main.txt").read_text(encoding="utf-8") == secret_store.KEYRING_PLACEHOLDER
    assert (mcp_dir / "ep1.txt").read_text(encoding="utf-8") == secret_store.KEYRING_PLACEHOLDER

    settings_after = json.loads(settings_path.read_text(encoding="utf-8"))
    assert settings_after["deepl_keys"] == [secret_store.KEYRING_PLACEHOLDER]
    assert settings_after["yandex_keys"] == [secret_store.KEYRING_PLACEHOLDER]
    assert settings_after["yandex_api_key"] == secret_store.KEYRING_PLACEHOLDER

    cfg_after = configparser.ConfigParser()
    cfg_after.read(proj_cfg_dir / "config.ini", encoding="utf-8")
    assert cfg_after.get("API", "gemini_api_key") == secret_store.KEYRING_PLACEHOLDER
    assert cfg_after.get("API", "api_key_name") == "Main"
    assert cfg_after.get("DEEPL", "deepl_api") == secret_store.KEYRING_PLACEHOLDER

    # Keyring'de doğrula
    assert fake_kr.store[(secret_store.SERVICE_NAME, "apikey:Main")] == "SECRET_MAIN_999"
    assert fake_kr.store[(secret_store.SERVICE_NAME, "mcp:ep1")] == "SECRET_MCP_1\nSECRET_MCP_2"
    assert secret_store.resolve_project_api_key(cfg_after, "Roman1", provider="llm", base_dir=str(tmp_path)) == "SECRET_PROJ_GEMINI"
    assert secret_store.resolve_project_api_key(cfg_after, "Roman1", provider="deepl", base_dir=str(tmp_path)) == "SECRET_PROJ_DEEPL"

    # İkinci çalıştırmada atlanmalı
    summary2 = secret_store.migrate_plaintext_secrets(base_dir=str(tmp_path))
    assert summary2["migrated"] == 0

    # Hiçbir log kaydında gerçek anahtar değeri olmamalı
    all_logs = "\n".join(rec.getMessage() for rec in caplog.records)
    for secret_val in (
        "SECRET_MAIN_999",
        "SECRET_MCP_1",
        "SECRET_MCP_2",
        "SECRET_DEEPL_1",
        "SECRET_YANDEX_1",
        "SECRET_PROJ_GEMINI",
        "SECRET_PROJ_DEEPL",
    ):
        assert secret_val not in all_logs


def test_migration_does_not_touch_file_if_verification_fails(monkeypatch, tmp_path):
    _install_fake_keyring(monkeypatch, corrupt_verify=True)

    apikeys_dir = tmp_path / "AppConfigs" / "APIKeys"
    apikeys_dir.mkdir(parents=True)
    key_file = apikeys_dir / "KeepMe.txt"
    key_file.write_text("DO_NOT_OVERWRITE", encoding="utf-8")

    summary = secret_store.migrate_plaintext_secrets(base_dir=str(tmp_path))
    assert summary["failed"] == 1
    assert summary["migrated"] == 0
    assert key_file.read_text(encoding="utf-8") == "DO_NOT_OVERWRITE"
