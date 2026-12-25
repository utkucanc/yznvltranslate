"""
tests/test_project_deletion.py — Proje silme akışı, geri dönüşüm kutusu,
kalıcı silme onayı ve project:<ad>:* keyring temizliği testleri. Qt gerektirmez.
"""

import configparser
import sys
import types

from core import secret_store
from core.file_deletion import delete_project_safe


class _FakePasswordDeleteError(Exception):
    pass


def _install_fake_keyring(monkeypatch):
    store: dict[tuple[str, str], str] = {}
    errors_mod = types.ModuleType("keyring.errors")

    class KeyringError(Exception):
        pass

    class NoKeyringError(KeyringError):
        pass

    errors_mod.KeyringError = KeyringError
    errors_mod.NoKeyringError = NoKeyringError
    errors_mod.PasswordDeleteError = _FakePasswordDeleteError

    fake_kr = types.ModuleType("keyring")

    class _Backend:
        pass

    fake_kr.get_keyring = lambda: _Backend()
    fake_kr.set_keyring = lambda _kr: None
    fake_kr.get_password = lambda svc, name: store.get((svc, name))

    def _set_pw(svc, name, val):
        store[(svc, name)] = val

    def _del_pw(svc, name):
        if (svc, name) not in store:
            raise _FakePasswordDeleteError("not found")
        del store[(svc, name)]

    fake_kr.set_password = _set_pw
    fake_kr.delete_password = _del_pw
    fake_kr.errors = errors_mod

    monkeypatch.setitem(sys.modules, "keyring", fake_kr)
    monkeypatch.setitem(sys.modules, "keyring.errors", errors_mod)
    secret_store._reset_warning_state_for_tests()
    return store


def _install_fake_send2trash(monkeypatch, should_fail=False):
    calls = []
    mod = types.ModuleType("send2trash")

    def _fake(path):
        if should_fail:
            raise OSError("Recycle bin unavailable")
        calls.append(path)

    mod.send2trash = _fake
    monkeypatch.setitem(sys.modules, "send2trash", mod)
    return calls


def test_delete_project_secrets_exact_match_and_missing_safe(monkeypatch, tmp_path):
    store = _install_fake_keyring(monkeypatch)
    svc = secret_store.SERVICE_NAME

    secret_store.set_secret("project:Roman:gemini", "G1", base_dir=str(tmp_path))
    secret_store.set_secret("project:Roman:deepl", "D1", base_dir=str(tmp_path))
    secret_store.set_secret("project:Roman:yandex", "Y1", base_dir=str(tmp_path))
    # Başka proje (benzer ad) — dokunulmamalı!
    secret_store.set_secret("project:Roman2:gemini", "G2", base_dir=str(tmp_path))

    deleted = secret_store.delete_project_secrets("Roman", base_dir=str(tmp_path))
    assert deleted == [
        "project:Roman:gemini",
        "project:Roman:deepl",
        "project:Roman:yandex",
    ]
    assert (svc, "project:Roman:gemini") not in store
    assert (svc, "project:Roman:deepl") not in store
    assert (svc, "project:Roman:yandex") not in store
    # Diğer proje korunmalı
    assert store[(svc, "project:Roman2:gemini")] == "G2"

    # Tekrar çağrıldığında hata vermemeli, boş liste dönmeli
    assert secret_store.delete_project_secrets("Roman", base_dir=str(tmp_path)) == []


def test_delete_project_safe_trashes_folder_and_cleans_secrets(monkeypatch, tmp_path):
    store = _install_fake_keyring(monkeypatch)
    trashed = _install_fake_send2trash(monkeypatch, should_fail=False)

    proj_dir = tmp_path / "Project" / "MyNovel"
    proj_dir.mkdir(parents=True)
    secret_store.set_secret("project:MyNovel:gemini", "OLD_KEY", base_dir=str(tmp_path))
    secret_store.set_secret("project:Other:gemini", "KEEP_KEY", base_dir=str(tmp_path))

    ok, status, err = delete_project_safe("MyNovel", str(proj_dir), base_dir=str(tmp_path))
    assert ok is True
    assert status == "trashed"
    assert err == ""
    assert trashed == [str(proj_dir)]
    assert (secret_store.SERVICE_NAME, "project:MyNovel:gemini") not in store
    assert store[(secret_store.SERVICE_NAME, "project:Other:gemini")] == "KEEP_KEY"


def test_delete_project_safe_cancel_preserves_folder_and_secrets(monkeypatch, tmp_path):
    store = _install_fake_keyring(monkeypatch)
    _install_fake_send2trash(monkeypatch, should_fail=True)

    proj_dir = tmp_path / "Project" / "KeepNovel"
    proj_dir.mkdir(parents=True)
    secret_store.set_secret("project:KeepNovel:gemini", "KEEP_SECRET", base_dir=str(tmp_path))

    ok, status, _ = delete_project_safe(
        "KeepNovel",
        str(proj_dir),
        confirm_permanent=lambda *_a: False,
        base_dir=str(tmp_path),
    )
    assert ok is False
    assert status == "cancelled"
    assert proj_dir.exists()
    assert store[(secret_store.SERVICE_NAME, "project:KeepNovel:gemini")] == "KEEP_SECRET"


def test_delete_project_safe_permanent_after_explicit_confirm(monkeypatch, tmp_path):
    store = _install_fake_keyring(monkeypatch)
    _install_fake_send2trash(monkeypatch, should_fail=True)

    proj_dir = tmp_path / "Project" / "PermNovel"
    proj_dir.mkdir(parents=True)
    secret_store.set_secret("project:PermNovel:deepl", "DEL_SECRET", base_dir=str(tmp_path))

    ok, status, err = delete_project_safe(
        "PermNovel",
        str(proj_dir),
        confirm_permanent=lambda *_a: True,
        base_dir=str(tmp_path),
    )
    assert ok is True
    assert status == "permanent"
    assert err == ""
    assert not proj_dir.exists()
    assert (secret_store.SERVICE_NAME, "project:PermNovel:deepl") not in store


def test_recreating_project_with_same_name_does_not_inherit_old_key(monkeypatch, tmp_path):
    _install_fake_keyring(monkeypatch)

    # Eski projeden kalma anahtar
    secret_store.set_secret("project:Reborn:gemini", "STALE_OLD_KEY", base_dir=str(tmp_path))

    # new_project_clicked içindeki savunmacı temizlik + store_project_api_keys
    secret_store.delete_project_secrets("Reborn", base_dir=str(tmp_path))
    stored = secret_store.store_project_api_keys("Reborn", api_key="", base_dir=str(tmp_path))

    cfg = configparser.ConfigParser()
    cfg["API"] = {"gemini_api_key": stored["gemini_api_key"], "api_key_name": ""}
    assert secret_store.resolve_project_api_key(cfg, "Reborn", provider="llm", base_dir=str(tmp_path)) == ""
