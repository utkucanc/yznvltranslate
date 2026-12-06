"""
tests/test_translation_error_handling.py — LLM/klasik çeviri hata yönetimi, anında
translation_errors.json kaydı, kalite kontrol, merging/epub filtreleme ve eski
işaretçi tespiti testleri.
"""

import json
import sys
import time
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from core import translation_error_utils
from core.workers.merging_worker import MergingWorker
from core.workers.translation_worker import TranslationWorker


def _make_worker(tmp_path, provider_name="llm", max_retries=2):
    in_dir = tmp_path / "download"
    out_dir = tmp_path / "translate"
    in_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)

    worker = TranslationWorker(
        input_folder=str(in_dir),
        output_folder=str(out_dir),
        api_key="TEST_KEY",
        startpromt="Translate:",
        max_retries=max_retries,
        project_path=str(tmp_path),
        cache_enabled=False,
        terminology_enabled=False,
        translation_provider=provider_name,
    )
    return worker, in_dir, out_dir


def test_llm_error_does_not_write_translated_file_and_writes_errors_json_immediately(monkeypatch, tmp_path):
    worker, in_dir, out_dir = _make_worker(tmp_path, provider_name="llm")
    (in_dir / "ch01.txt").write_text("Hello world content.", encoding="utf-8")

    fake_provider = MagicMock()
    fake_provider.ep_id = "default_gemini"
    fake_provider.generate.side_effect = RuntimeError("API failure 400")
    worker.provider = fake_provider

    # _process_single_file doğrudan çağrılır (finally bloğu olmadan)
    worker._process_single_file(0, "ch01.txt", 1)

    translated_file = out_dir / "translated_ch01.txt"
    assert not translated_file.exists(), "Hatalı LLM çevirisi translated_*.txt olarak yazılmamalı"

    err_json = out_dir / "translation_errors.json"
    assert err_json.exists(), "translation_errors.json anında yazılmış olmalı"
    data = json.loads(err_json.read_text(encoding="utf-8"))
    assert "ch01.txt" in data
    assert "API failure 400" in data["ch01.txt"]


def test_classic_chunk_failure_does_not_write_original_text_to_output(monkeypatch, tmp_path):
    worker, in_dir, out_dir = _make_worker(tmp_path, provider_name="google", max_retries=2)
    (in_dir / "ch02.txt").write_text("Original Korean text line.", encoding="utf-8")

    fake_engine = MagicMock()
    fake_engine.translate.side_effect = RuntimeError("Network timeout")
    worker.free_engine = fake_engine

    monkeypatch.setattr(time, "sleep", lambda _s: None)
    worker._run_free_translation()

    translated_file = out_dir / "translated_ch02.txt"
    assert not translated_file.exists(), "Başarısız klasik çeviride orijinal metin çıktı olarak yazılmamalı"

    err_json = out_dir / "translation_errors.json"
    assert err_json.exists()
    data = json.loads(err_json.read_text(encoding="utf-8"))
    assert "ch02.txt" in data


def test_classic_quota_456_stops_immediately_without_retries(monkeypatch, tmp_path):
    from core.llm_errors import DailyQuotaError

    worker, in_dir, out_dir = _make_worker(tmp_path, provider_name="deepl", max_retries=3)
    (in_dir / "ch03.txt").write_text("Chunk one.\n\nChunk two.", encoding="utf-8")

    fake_engine = MagicMock()
    fake_engine.translate.side_effect = DailyQuotaError("DeepL Kota Hatası (456): Çeviri kotanız doldu.")
    worker.free_engine = fake_engine

    paused_msgs = []
    worker.quota_paused.connect(lambda msg: (paused_msgs.append(msg), worker.stop()))

    monkeypatch.setattr(time, "sleep", lambda _s: None)
    worker._run_free_translation()

    assert fake_engine.translate.call_count == 1, "456 kota hatasında yeniden deneme yapılmadan duraklatılmalı"
    assert len(paused_msgs) == 1
    assert "456" in (worker.global_error or "")
    assert not (out_dir / "translated_ch03.txt").exists()


def test_classic_quality_check_failure_prevents_saving(monkeypatch, tmp_path):
    worker, in_dir, out_dir = _make_worker(tmp_path, provider_name="google", max_retries=1)
    (in_dir / "ch04.txt").write_text("Same untranslated text.", encoding="utf-8")

    fake_engine = MagicMock()
    fake_engine.translate.return_value = "Same untranslated text."
    worker.free_engine = fake_engine

    monkeypatch.setattr(time, "sleep", lambda _s: None)
    monkeypatch.setattr(worker, "is_translation_failed", lambda *_a, **_kw: True)
    worker._run_free_translation()

    assert not (out_dir / "translated_ch04.txt").exists()
    data = json.loads((out_dir / "translation_errors.json").read_text(encoding="utf-8"))
    assert "ch04.txt" in data


def test_merging_worker_skips_error_marker_and_errors_json_files(tmp_path):
    tr_dir = tmp_path / "translate"
    out_dir = tmp_path / "completed"
    tr_dir.mkdir()
    out_dir.mkdir()

    good = tr_dir / "translated_ch01.txt"
    marker = tr_dir / "translated_ch02.txt"
    in_err = tr_dir / "translated_ch03.txt"

    good.write_text("Başarılı bölüm 1", encoding="utf-8")
    marker.write_text("Çeviri hatası: Kota aşıldı\n\nOrijinal Metin:\n...", encoding="utf-8")
    in_err.write_text("Bozuk bölüm 3", encoding="utf-8")

    (tr_dir / "translation_errors.json").write_text(
        json.dumps({"ch03.txt": "Önceki hata"}), encoding="utf-8"
    )

    mw = MergingWorker([str(good), str(marker), str(in_err)], str(out_dir))
    mw.run()

    assert mw.skipped_count == 2
    merged_files = list(out_dir.glob("merged_translation_*.txt"))
    assert len(merged_files) == 1
    merged_content = merged_files[0].read_text(encoding="utf-8")
    assert "Başarılı bölüm 1" in merged_content
    assert "Çeviri hatası" not in merged_content
    assert "Bozuk bölüm 3" not in merged_content


def test_legacy_error_marker_detection_and_requeue(monkeypatch, tmp_path):
    tr_dir = tmp_path / "translate"
    tr_dir.mkdir()
    marker = tr_dir / "translated_ch05.txt"
    good = tr_dir / "translated_ch06.txt"
    marker.write_text("Çeviri hatası: 429\n\nOrijinal Metin:\nabc", encoding="utf-8")
    good.write_text("Normal çeviri", encoding="utf-8")

    found = translation_error_utils.find_legacy_error_marker_files(str(tmp_path))
    assert found == [str(marker)]
    # Tespit tek başına dosyayı silmemeli
    assert marker.exists()

    requeued = translation_error_utils.requeue_error_marker_files(str(tmp_path), found)
    assert requeued == 1
    assert not marker.exists()
    assert good.exists()
    err_data = json.loads((tr_dir / "translation_errors.json").read_text(encoding="utf-8"))
    assert "ch05.txt" in err_data
