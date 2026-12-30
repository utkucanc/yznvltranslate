import os

import pytest

from core.path_resolver import (
    get_project_dir,
    get_subfolder_path,
    is_old_project_structure,
    migrate_project_structure,
)


@pytest.mark.unit
def test_get_project_dir_new_structure(temp_dir):
    new_proj = os.path.join(temp_dir, "Project", "MyNovel")
    os.makedirs(new_proj, exist_ok=True)

    result = get_project_dir(temp_dir, "MyNovel")
    assert result == new_proj

@pytest.mark.unit
def test_get_project_dir_old_structure(temp_dir):
    old_proj = os.path.join(temp_dir, "MyOldNovel")
    os.makedirs(old_proj, exist_ok=True)

    result = get_project_dir(temp_dir, "MyOldNovel")
    assert result == old_proj

@pytest.mark.unit
def test_get_project_dir_create_if_new(temp_dir):
    result = get_project_dir(temp_dir, "BrandNew", create_if_new=True)
    assert result == os.path.join(temp_dir, "Project", "BrandNew")

@pytest.mark.unit
def test_get_subfolder_path(temp_dir):
    proj_dir = os.path.join(temp_dir, "Project", "TestNovel")
    dwnld_path = os.path.join(proj_dir, "dwnld")
    os.makedirs(dwnld_path, exist_ok=True)

    # Eski alias dwnld klasörü varsa onu bulmalı
    found_path = get_subfolder_path(proj_dir, "download")
    assert found_path == dwnld_path

    # Olmayan bir subfolder için varsayılan adı döner, create=True verilirse oluşturur
    comp_path = get_subfolder_path(proj_dir, "completed", create=True)
    assert comp_path == os.path.join(proj_dir, "completed")
    assert os.path.exists(comp_path)

@pytest.mark.unit
def test_is_old_project_structure(temp_dir):
    old_proj = os.path.join(temp_dir, "LegacyNovel")
    os.makedirs(os.path.join(old_proj, "dwnld"), exist_ok=True)

    assert is_old_project_structure(temp_dir, "LegacyNovel") is True

@pytest.mark.integration
def test_migrate_project_structure(temp_dir):
    old_proj = os.path.join(temp_dir, "LegacyNovel")
    dwnld_dir = os.path.join(old_proj, "dwnld")
    os.makedirs(dwnld_dir, exist_ok=True)

    sample_file = os.path.join(dwnld_dir, "001.txt")
    with open(sample_file, "w", encoding="utf-8") as f:
        f.write("Bölüm 1 metni")

    success, _msg = migrate_project_structure(temp_dir, "LegacyNovel")
    assert success is True

    new_proj = os.path.join(temp_dir, "Project", "LegacyNovel")
    new_download_file = os.path.join(new_proj, "download", "001.txt")
    assert os.path.exists(new_download_file)
    with open(new_download_file, "r", encoding="utf-8") as f:
        assert f.read() == "Bölüm 1 metni"
