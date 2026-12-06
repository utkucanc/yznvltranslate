"""
tests/test_file_deletion.py — plan_deletion, format_deletion_preview ve move_to_trash testleri.
Qt gerektirmez.
"""

import sys
import types

from core.file_deletion import format_deletion_preview, move_to_trash, plan_deletion


def _sample_entries():
    return [
        {
            "sort_key": "chapter_001",
            "original_file_name": "chapter_001.txt",
            "original_file_path": "/proj/download/chapter_001.txt",
            "translated_file_name": "translated_chapter_001.txt",
            "translated_file_path": "/proj/translate/translated_chapter_001.txt",
            "translation_status": "Çevrildi",
            "display_status": "Çevrildi",
        },
        {
            "sort_key": "chapter_002",
            "original_file_name": "Orijinali Yok",
            "original_file_path": "",
            "translated_file_name": "translated_chapter_002.txt",
            "translated_file_path": "/proj/translate/translated_chapter_002.txt",
            "translation_status": "Orijinali Yok",
            "display_status": "Orijinali Yok, Çevrildi",
        },
        {
            "sort_key": "chapter_003",
            "original_file_name": "chapter_003.txt",
            "original_file_path": "/proj/download/chapter_003.txt",
            "translated_file_name": "",
            "translated_file_path": "",
            "translation_status": "Çevrilmedi",
            "display_status": "İndirildi",
        },
        {
            "sort_key": "merged_novel",
            "original_file_name": "N/A",
            "original_file_path": "",
            "translated_file_name": "novel.epub",
            "translated_file_path": "/proj/completed/novel.epub",
            "translation_status": "Birleştirildi",
            "display_status": "Birleştirildi",
        },
    ]


def test_plan_deletion_modes_and_missing_and_merged():
    entries = _sample_entries()

    # 1. original modu: yalnızca geçerli orijinaller; birleştirilmiş veya orijinali olmayanlar dahil edilmez
    assert plan_deletion(entries, "original") == [
        "/proj/download/chapter_001.txt",
        "/proj/download/chapter_003.txt",
    ]

    # 2. translated modu: çevrilmiş + birleştirilmiş dosyalar; çevirisi olmayanlar dahil edilmez
    assert plan_deletion(entries, "translated") == [
        "/proj/translate/translated_chapter_001.txt",
        "/proj/translate/translated_chapter_002.txt",
        "/proj/completed/novel.epub",
    ]

    # 3. both modu: mevcut olan tüm orijinal, çevrilmiş ve birleştirilmiş yollar
    assert plan_deletion(entries, "both") == [
        "/proj/download/chapter_001.txt",
        "/proj/translate/translated_chapter_001.txt",
        "/proj/translate/translated_chapter_002.txt",
        "/proj/download/chapter_003.txt",
        "/proj/completed/novel.epub",
    ]

    # 4. completed modu: birleştirilmiş/çevrilmiş dosya yolu
    assert plan_deletion([entries[3]], "completed") == ["/proj/completed/novel.epub"]


def test_format_deletion_preview_truncates_after_limit():
    paths = [f"/tmp/f{i}.txt" for i in range(7)]
    count, preview = format_deletion_preview(paths, max_names=3)
    assert count == 7
    assert "• f0.txt" in preview
    assert "• f2.txt" in preview
    assert "f3.txt" not in preview
    assert "+4" in preview


def test_move_to_trash_uses_send2trash_and_preserves_file_on_failure(monkeypatch, tmp_path):
    f1 = tmp_path / "a.txt"
    f2 = tmp_path / "b.txt"
    missing = tmp_path / "missing.txt"
    f1.write_text("hello", encoding="utf-8")
    f2.write_text("world", encoding="utf-8")

    trashed_calls = []
    fake_mod = types.ModuleType("send2trash")

    def _fake_send2trash(path):
        if path == str(f2):
            raise OSError("Recycle bin error")
        trashed_calls.append(path)

    fake_mod.send2trash = _fake_send2trash
    monkeypatch.setitem(sys.modules, "send2trash", fake_mod)

    trashed, failed = move_to_trash([str(f1), str(f2), str(missing)])
    assert trashed == [str(f1)]
    assert trashed_calls == [str(f1)]
    assert len(failed) == 1
    assert failed[0][0] == str(f2)
    # Başarısız olan dosya kalıcı olarak silinmemiş olmalı
    assert f2.exists()
