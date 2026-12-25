"""
tests/test_error_persistence.py — _save_errors_now hata loglama/uyarı,
load_translation_errors_checked, should_proceed_with_errors_file ve
requeue_error_marker_files yeniden okuma testleri.
"""

import json
import logging

from core import translation_error_utils
from core.workers import translation_worker as tw_mod
from core.workers.translation_worker import TranslationWorker


def test_save_errors_now_logs_sets_flag_and_emits_warning_on_oserror(monkeypatch, tmp_path, caplog):
    in_dir = tmp_path / "download"
    out_dir = tmp_path / "translate"
    in_dir.mkdir()
    out_dir.mkdir()

    worker = TranslationWorker(
        input_folder=str(in_dir),
        output_folder=str(out_dir),
        api_key="TEST_KEY",
        startpromt="Translate:",
        project_path=str(tmp_path),
        cache_enabled=False,
        terminology_enabled=False,
    )

    def _boom(*_a, **_kw):
        raise OSError("No space left on device")

    monkeypatch.setattr(tw_mod, "atomic_write_json", _boom)

    emitted = []
    worker.error.connect(emitted.append)

    with caplog.at_level(logging.ERROR):
        worker._record_error("ch01.txt", "Test hata")
        worker._emit_errors_persist_warning_if_needed()

    assert worker.errors_persist_failed is True
    assert any("translation_errors.json" in r.getMessage() for r in caplog.records)
    assert len(emitted) == 1
    assert "translation_errors.json" in emitted[0]


def test_load_translation_errors_checked_and_should_proceed(tmp_path, caplog):
    # Dosya yok -> ({}, True)
    data, ok = translation_error_utils.load_translation_errors_checked(str(tmp_path))
    assert data == {} and ok is True
    assert translation_error_utils.should_proceed_with_errors_file(str(tmp_path), confirm_cb=lambda: False) is True

    # Geçerli dict -> (data, True)
    err_path = tmp_path / "translation_errors.json"
    err_path.write_text(json.dumps({"ch01.txt": "hata"}), encoding="utf-8")
    data, ok = translation_error_utils.load_translation_errors_checked(str(tmp_path))
    assert data == {"ch01.txt": "hata"} and ok is True

    # Bozuk JSON -> ({}, False) + onay sorulur
    err_path.write_text("{bozuk json", encoding="utf-8")
    with caplog.at_level(logging.WARNING):
        data, ok = translation_error_utils.load_translation_errors_checked(str(tmp_path))
    assert data == {} and ok is False
    assert any("translation_errors.json" in r.getMessage() for r in caplog.records)

    asked = []
    assert translation_error_utils.should_proceed_with_errors_file(
        str(tmp_path), confirm_cb=lambda: (asked.append(1), False)[1]
    ) is False
    assert asked == [1]
    assert translation_error_utils.should_proceed_with_errors_file(
        str(tmp_path), confirm_cb=lambda: True
    ) is True

    # Liste (dict değil) -> ({}, False)
    err_path.write_text("[1, 2, 3]", encoding="utf-8")
    data, ok = translation_error_utils.load_translation_errors_checked(str(tmp_path))
    assert data == {} and ok is False


def test_requeue_error_marker_files_reloads_before_write(monkeypatch, tmp_path):
    tr_dir = tmp_path / "translate"
    tr_dir.mkdir()
    marker = tr_dir / "translated_ch05.txt"
    marker.write_text("Çeviri hatası: 429", encoding="utf-8")
    err_path = tr_dir / "translation_errors.json"
    err_path.write_text(json.dumps({"initial.txt": "eski"}), encoding="utf-8")

    # move_to_trash sırasında başka bir worker'ın yazdığı yeni kaydı simüle et
    def _fake_trash(paths):
        err_path.write_text(
            json.dumps({"initial.txt": "eski", "concurrent.txt": "yeni"}),
            encoding="utf-8",
        )
        for p in paths:
            if p and __import__("os").path.exists(p):
                __import__("os").remove(p)
        return paths, []

    monkeypatch.setattr("core.file_deletion.move_to_trash", _fake_trash)

    requeued = translation_error_utils.requeue_error_marker_files(str(tmp_path), [str(marker)])
    assert requeued == 1

    saved = json.loads(err_path.read_text(encoding="utf-8"))
    assert "initial.txt" in saved
    assert "concurrent.txt" in saved
    assert "ch05.txt" in saved
