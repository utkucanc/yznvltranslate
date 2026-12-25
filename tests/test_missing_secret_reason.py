"""
tests/test_missing_secret_reason.py — Taşınan projelerde `__KEYRING__` yer tutucusu
ve eksik kimlik bilgisi tespiti testleri. Qt gerektirmez.
"""

import configparser
import sys
import types

import pytest

from core import secret_store


def _install_fake_keyring(monkeypatch):
    store: dict[tuple[str, str], str] = {}
    errors_mod = types.ModuleType("keyring.errors")
    errors_mod.KeyringError = type("KeyringError", (Exception,), {})
    errors_mod.NoKeyringError = type("NoKeyringError", (errors_mod.KeyringError,), {})
    errors_mod.PasswordDeleteError = type("PasswordDeleteError", (Exception,), {})

    fake_kr = types.ModuleType("keyring")
    fake_kr.get_keyring = lambda: type("_Backend", (), {})()
    fake_kr.set_keyring = lambda _kr: None
    fake_kr.get_password = lambda svc, name: store.get((svc, name))
    fake_kr.set_password = lambda svc, name, val: store.__setitem__((svc, name), val)
    fake_kr.delete_password = lambda svc, name: store.pop((svc, name), None)
    fake_kr.errors = errors_mod

    monkeypatch.setitem(sys.modules, "keyring", fake_kr)
    monkeypatch.setitem(sys.modules, "keyring.errors", errors_mod)
    secret_store._reset_warning_state_for_tests()
    return store


@pytest.mark.parametrize(
    "provider,option",
    [
        ("llm", "gemini_api_key"),
        ("deepl", "deepl_api"),
        ("yandex", "yandex_api"),
    ],
)
def test_placeholder_with_empty_keyring_returns_placeholder_without_secret(monkeypatch, tmp_path, provider, option):
    _install_fake_keyring(monkeypatch)
    cfg = configparser.ConfigParser()
    cfg["API"] = {option: secret_store.KEYRING_PLACEHOLDER}

    assert secret_store.missing_secret_reason(cfg, "MovedProj", provider=provider, base_dir=str(tmp_path)) == "placeholder_without_secret"


def test_secret_present_in_keyring_returns_none(monkeypatch, tmp_path):
    _install_fake_keyring(monkeypatch)
    secret_store.set_secret("project:GoodProj:gemini", "REAL_FAKE_KEY", base_dir=str(tmp_path))
    cfg = configparser.ConfigParser()
    cfg["API"] = {"gemini_api_key": secret_store.KEYRING_PLACEHOLDER}

    assert secret_store.missing_secret_reason(cfg, "GoodProj", provider="llm", base_dir=str(tmp_path)) is None


def test_no_placeholder_and_empty_returns_not_configured(monkeypatch, tmp_path):
    _install_fake_keyring(monkeypatch)
    cfg = configparser.ConfigParser()
    cfg["API"] = {"gemini_api_key": ""}

    assert secret_store.missing_secret_reason(cfg, "EmptyProj", provider="llm", base_dir=str(tmp_path)) == "not_configured"


def test_api_key_name_and_mcp_placeholder_files_detected(monkeypatch, tmp_path):
    _install_fake_keyring(monkeypatch)
    apikeys_dir = tmp_path / "AppConfigs" / "APIKeys"
    mcp_dir = apikeys_dir / "MCP"
    mcp_dir.mkdir(parents=True)
    (apikeys_dir / "MainKey.txt").write_text(secret_store.KEYRING_PLACEHOLDER, encoding="utf-8")
    (mcp_dir / "remote_ep.txt").write_text(secret_store.KEYRING_PLACEHOLDER, encoding="utf-8")

    cfg_named = configparser.ConfigParser()
    cfg_named["API"] = {"api_key_name": "MainKey"}
    assert secret_store.missing_secret_reason(cfg_named, "P1", provider="llm", base_dir=str(tmp_path)) == "placeholder_without_secret"

    cfg_mcp = configparser.ConfigParser()
    cfg_mcp["MCP"] = {"endpoint_id": "remote_ep"}
    assert secret_store.missing_secret_reason(cfg_mcp, "P2", provider="llm", base_dir=str(tmp_path)) == "placeholder_without_secret"


def test_google_provider_never_requires_secret(monkeypatch, tmp_path):
    _install_fake_keyring(monkeypatch)
    cfg = configparser.ConfigParser()
    assert secret_store.missing_secret_reason(cfg, "AnyProj", provider="google", base_dir=str(tmp_path)) is None
