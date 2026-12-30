import os

import pytest

from core.temizlik import temizle_ve_kaydet


@pytest.mark.unit
def test_temizle_ve_kaydet_success(temp_dir):
    file_path = os.path.join(temp_dir, "test_chapter.txt")
    content = (
        "Gereksiz site reklamları...\n"
        "Çevirmen Notu: Lütfen destekleyin.\n\n"
        "**Bölüm 12: Yeni Bir Başlangıç**\n"
        "Güneş yavaşça yükseliyordu."
    )
    with open(file_path, "w", encoding="utf-8") as f:
        f.write(content)

    success, message = temizle_ve_kaydet(file_path)
    assert success is True
    assert "**Bölüm 12:" in message or "**Bölüm" in message

    with open(file_path, "r", encoding="utf-8") as f:
        cleaned_content = f.read()

    assert cleaned_content.startswith("**Bölüm 12: Yeni Bir Başlangıç**")
    assert "Gereksiz site reklamları" not in cleaned_content
    assert "Güneş yavaşça yükseliyordu." in cleaned_content

@pytest.mark.unit
def test_temizle_ve_kaydet_no_chapter_header(temp_dir):
    file_path = os.path.join(temp_dir, "no_header.txt")
    content = "Bu metinde herhangi bir bölüm başlığı etiketi bulunmamaktadır.\nİkinci satır."
    with open(file_path, "w", encoding="utf-8") as f:
        f.write(content)

    success, message = temizle_ve_kaydet(file_path)
    assert success is False
    assert "bulunamadı" in message

    with open(file_path, "r", encoding="utf-8") as f:
        assert f.read() == content

@pytest.mark.unit
def test_temizle_ve_kaydet_nonexistent_file(temp_dir):
    file_path = os.path.join(temp_dir, "nonexistent.txt")
    success, message = temizle_ve_kaydet(file_path)
    assert success is False
    assert "bulunamadı" in message
