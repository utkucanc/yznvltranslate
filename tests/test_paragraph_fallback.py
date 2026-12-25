"""
tests/test_paragraph_fallback.py — _translate_paragraphs (OK/NOT_APPLICABLE/MISMATCH/FAILED),
yedek yol davranışı ve api_request_count doğrulaması.
"""

import json
from unittest.mock import MagicMock

from core.workers.translation_worker import TranslationWorker


def _make_worker(tmp_path):
    in_dir = tmp_path / "download"
    out_dir = tmp_path / "translate"
    in_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)

    worker = TranslationWorker(
        input_folder=str(in_dir),
        output_folder=str(out_dir),
        api_key="TEST_KEY",
        startpromt="Translate:",
        max_retries=2,
        project_path=str(tmp_path),
        cache_enabled=False,
        terminology_enabled=False,
        auto_terminology_extraction=False,
    )
    return worker, in_dir, out_dir


def test_paragraph_failed_does_not_trigger_full_file_fallback(monkeypatch, tmp_path):
    worker, in_dir, out_dir = _make_worker(tmp_path)
    (in_dir / "ch01.txt").write_text("First paragraph.\n\nSecond paragraph.", encoding="utf-8")
    monkeypatch.setattr(
        "core.workers.translation_worker.TextUtils.split_into_paragraphs",
        lambda _c: ["First paragraph.", "Second paragraph."],
    )

    fake_provider = MagicMock()
    fake_provider.ep_id = "default_gemini"
    fake_provider.generate.side_effect = RuntimeError("API 400 bad request")
    worker.provider = fake_provider

    worker._process_single_file(0, "ch01.txt", 1)

    # FAILED durumunda yedek yola geçilmemeli: yalnızca 1 gerçek istek
    assert fake_provider.generate.call_count == 1
    assert worker.api_request_count == 1
    assert not (out_dir / "translated_ch01.txt").exists()
    err_data = json.loads((out_dir / "translation_errors.json").read_text(encoding="utf-8"))
    assert "ch01.txt" in err_data


def test_single_paragraph_returns_not_applicable_and_uses_full_file(monkeypatch, tmp_path):
    worker, in_dir, out_dir = _make_worker(tmp_path)
    (in_dir / "ch02.txt").write_text("Single paragraph only.", encoding="utf-8")

    status, text = worker._translate_paragraphs("Single paragraph only.")
    assert status == "NOT_APPLICABLE"
    assert text is None
    assert worker.api_request_count == 0

    fake_provider = MagicMock()
    fake_provider.ep_id = "default_gemini"
    fake_provider.generate.return_value = "Yalnızca tek paragraf."
    worker.provider = fake_provider
    monkeypatch.setattr(worker, "is_translation_failed", lambda *_a, **_kw: False)

    worker._process_single_file(0, "ch02.txt", 1)

    assert fake_provider.generate.call_count == 1
    assert worker.api_request_count == 1
    assert (out_dir / "translated_ch02.txt").read_text(encoding="utf-8") == "Yalnızca tek paragraf."


def test_paragraph_count_mismatch_rejected_and_falls_back(monkeypatch, tmp_path):
    worker, in_dir, out_dir = _make_worker(tmp_path)
    content = "Paragraph one.\n\nParagraph two.\n\nParagraph three."
    (in_dir / "ch03.txt").write_text(content, encoding="utf-8")
    monkeypatch.setattr(
        "core.workers.translation_worker.TextUtils.split_into_paragraphs",
        lambda _c: ["Paragraph one.", "Paragraph two.", "Paragraph three."],
    )

    responses = iter([
        "Birinci ve ikinci birleşti.",  # ===PARAGRAPH_BREAK=== yok -> 1 != 3 -> MISMATCH
        "Birinci paragraf.\n\nİkinci paragraf.\n\nÜçüncü paragraf.",  # Tam dosya yedek yolu
    ])
    fake_provider = MagicMock()
    fake_provider.ep_id = "default_gemini"
    fake_provider.generate.side_effect = lambda _p, **_kw: next(responses)
    worker.provider = fake_provider
    monkeypatch.setattr(worker, "is_translation_failed", lambda *_a, **_kw: False)

    worker._process_single_file(0, "ch03.txt", 1)

    assert fake_provider.generate.call_count == 2
    assert worker.api_request_count == 2
    saved = (out_dir / "translated_ch03.txt").read_text(encoding="utf-8")
    assert "Birinci ve ikinci birleşti." not in saved
    assert "Üçüncü paragraf." in saved


def test_paragraph_ok_succeeds_without_fallback(monkeypatch, tmp_path):
    worker, in_dir, out_dir = _make_worker(tmp_path)
    (in_dir / "ch04.txt").write_text("Para A.\n\nPara B.", encoding="utf-8")
    monkeypatch.setattr(
        "core.workers.translation_worker.TextUtils.split_into_paragraphs",
        lambda _c: ["Para A.", "Para B."],
    )

    fake_provider = MagicMock()
    fake_provider.ep_id = "default_gemini"
    fake_provider.generate.return_value = "Paragraf A.\n\n===PARAGRAPH_BREAK===\n\nParagraf B."
    worker.provider = fake_provider
    monkeypatch.setattr(worker, "is_translation_failed", lambda *_a, **_kw: False)

    worker._process_single_file(0, "ch04.txt", 1)

    assert fake_provider.generate.call_count == 1
    assert worker.api_request_count == 1
    assert (out_dir / "translated_ch04.txt").read_text(encoding="utf-8") == "Paragraf A.\n\nParagraf B."
