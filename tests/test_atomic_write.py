"""
tests/test_atomic_write.py — atomic_open, atomic_write_text, atomic_write_json,
cleanup_stale_atomic_tmp ve FileListManager .atomic.tmp filtreleme testleri.
"""

import json
import os
import time

import pytest

from core.file_list_manager import FileListManager
from core.utils import (
    atomic_open,
    atomic_write_json,
    atomic_write_text,
    cleanup_stale_atomic_tmp,
)


def test_atomic_write_text_and_json_success(tmp_path):
    txt = tmp_path / "sub" / "hello.txt"
    atomic_write_text(txt, "Merhaba Dünya\nSatır 2")
    assert txt.read_text(encoding="utf-8") == "Merhaba Dünya\nSatır 2"

    js = tmp_path / "data.json"
    payload = {"ad": "Deneme", "sayı": 42}
    atomic_write_json(js, payload)
    raw = js.read_text(encoding="utf-8")
    assert json.loads(raw) == payload
    assert '"ad": "Deneme"' in raw  # ensure_ascii=False ve indent=4
    assert not list(tmp_path.rglob("*.atomic.tmp"))


def test_atomic_write_preserves_existing_file_and_cleans_tmp_on_exception(monkeypatch, tmp_path):
    target = tmp_path / "errors.json"
    target.write_text('{"eski": "veri"}', encoding="utf-8")

    def _boom(_obj, f, **_kw):
        f.write('{"yarim": ')
        raise RuntimeError("disk dolu simülasyonu")

    monkeypatch.setattr(json, "dump", _boom)

    with pytest.raises(RuntimeError, match="disk dolu"):
        atomic_write_json(target, {"yeni": "veri"})

    assert target.read_text(encoding="utf-8") == '{"eski": "veri"}'
    assert not list(tmp_path.rglob("*.atomic.tmp"))


def test_atomic_open_partial_write_interrupt_leaves_no_half_txt(tmp_path):
    tr_dir = tmp_path / "translate"
    tr_dir.mkdir()
    target = tr_dir / "translated_ch01.txt"

    with pytest.raises(OSError, match="kesinti"):
        with atomic_open(target, "w", encoding="utf-8") as f:
            f.write("yarım içerik")
            raise OSError("kesinti")

    assert not target.exists()
    assert not list(tr_dir.glob("*.atomic.tmp"))
    assert not list(tr_dir.glob("*.txt"))


def test_atomic_replace_retries_permission_error_and_succeeds_on_third_attempt(monkeypatch, tmp_path):
    target = tmp_path / "retry.txt"
    real_replace = os.replace
    attempts = {"n": 0}

    def _flaky_replace(src, dst):
        attempts["n"] += 1
        if attempts["n"] < 3:
            raise PermissionError("file locked")
        return real_replace(src, dst)

    monkeypatch.setattr(os, "replace", _flaky_replace)
    monkeypatch.setattr(time, "sleep", lambda _s: None)

    atomic_write_text(target, "üçüncü denemede tamam")
    assert attempts["n"] == 3
    assert target.read_text(encoding="utf-8") == "üçüncü denemede tamam"


def test_atomic_tmp_ignored_by_file_list_manager(tmp_path):
    proj = tmp_path / "Proj"
    dwnld = proj / "download"
    tr = proj / "translate"
    cmplt = proj / "completed"
    dwnld.mkdir(parents=True)
    tr.mkdir(parents=True)
    cmplt.mkdir(parents=True)

    (dwnld / "ch01.txt").write_text("orig", encoding="utf-8")
    (tr / "translated_ch01.txt").write_text("trans", encoding="utf-8")
    (tr / ".translated_ch02.txt.abcdef123456.atomic.tmp").write_text("partial", encoding="utf-8")
    (cmplt / ".merged.txt.abcdef123456.atomic.tmp").write_text("partial", encoding="utf-8")

    entries = FileListManager(str(proj)).get_file_list_data_legacy()["sorted_entries"]
    assert len(entries) == 1
    assert entries[0]["original_file_name"] == "ch01.txt"
    assert entries[0]["translated_file_name"] == "translated_ch01.txt"


def test_cleanup_stale_atomic_tmp_removes_only_old_tmp(tmp_path):
    old_tmp = tmp_path / ".old.txt.111111.atomic.tmp"
    fresh_tmp = tmp_path / ".fresh.txt.222222.atomic.tmp"
    normal_txt = tmp_path / "chapter.txt"

    old_tmp.write_text("old", encoding="utf-8")
    fresh_tmp.write_text("fresh", encoding="utf-8")
    normal_txt.write_text("keep", encoding="utf-8")

    two_days_ago = time.time() - (2 * 86400)
    os.utime(old_tmp, (two_days_ago, two_days_ago))

    removed = cleanup_stale_atomic_tmp(str(tmp_path), max_age_seconds=86400)
    assert removed == 1
    assert not old_tmp.exists()
    assert fresh_tmp.exists()
    assert normal_txt.exists()
