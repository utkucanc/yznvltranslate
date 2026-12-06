"""
tests/test_dwnld_path_resolution.py — Hem eski (dwnld) hem yeni (download) proje
yapısında örnek metin okuma, PromptGenerator ContextBuilder ve TranslationErrorCheckWorker
kaynak klasör çözümlemesi testleri.
"""

import pytest

from core.workers.prompt_generator import ContextBuilder
from core.workers.translation_error_check_worker import TranslationErrorCheckWorker
from terminology.terminology_manager import TerminologyManager


@pytest.mark.parametrize("folder_name", ["dwnld", "download"])
def test_terminology_and_prompt_and_error_check_support_both_folders(tmp_path, folder_name):
    proj_dir = tmp_path / f"proj_{folder_name}"
    src_dir = proj_dir / folder_name
    tr_dir = proj_dir / ("trslt" if folder_name == "dwnld" else "translate")
    src_dir.mkdir(parents=True)
    tr_dir.mkdir(parents=True)

    (src_dir / "ch001.txt").write_text("First chapter sample text.\nSecond line.", encoding="utf-8")
    (src_dir / "ch002.txt").write_text("Second chapter sample text.\nAnother line.", encoding="utf-8")
    (tr_dir / "translated_ch001.txt").write_text("Birinci bölüm çeviri metni.", encoding="utf-8")

    # 1. TerminologyManager.get_sample_text_from_project
    tm = TerminologyManager(str(proj_dir))
    sample = tm.get_sample_text_from_project()
    assert "First chapter sample text." in sample

    # 2. ContextBuilder.get_sample_chapters
    cb = ContextBuilder(str(proj_dir), sample_count=2)
    chapters_text, acc_tokens = cb.get_sample_chapters(token_limit=5000)
    assert acc_tokens > 0
    assert "First chapter sample text." in chapters_text
    assert "Second chapter sample text." in chapters_text

    # 3. TranslationErrorCheckWorker kaynak klasör çözümlemesi
    worker = TranslationErrorCheckWorker(str(tr_dir), source_lang="en", target_lang="tr")
    assert worker.dwnld_folder == str(src_dir)
