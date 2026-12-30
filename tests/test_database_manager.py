import os

import pytest

from core.database_manager import DatabaseManager


@pytest.mark.unit
def test_database_manager_init(sample_project_dir):
    db_mgr = DatabaseManager(sample_project_dir)
    assert db_mgr.db_exists() is False

    db_mgr.init_db()
    assert db_mgr.db_exists() is True

@pytest.mark.unit
def test_database_manager_upsert_and_get(sample_project_dir):
    db_mgr = DatabaseManager(sample_project_dir)
    test_data = [
        {
            "sort_key": "001.txt",
            "original_file_name": "001.txt",
            "original_file_path": "/path/to/001.txt",
            "translated_file_name": "001_tr.txt",
            "translated_file_path": "/path/to/001_tr.txt",
            "translation_status": "Completed",
            "is_translated": True,
            "display_status": "Tamamlandı"
        }
    ]

    db_mgr.upsert_files(test_data)
    files = db_mgr.get_all_files()
    assert len(files) == 1
    assert files[0]["sort_key"] == "001.txt"
    assert files[0]["is_translated"] is True

@pytest.mark.unit
def test_database_manager_delete(sample_project_dir):
    db_mgr = DatabaseManager(sample_project_dir)
    test_data = [
        {"sort_key": "001.txt", "original_file_name": "001.txt", "is_translated": False},
        {"sort_key": "002.txt", "original_file_name": "002.txt", "is_translated": True}
    ]
    db_mgr.upsert_files(test_data)
    assert len(db_mgr.get_all_files()) == 2

    deleted = db_mgr.delete_file("001.txt")
    assert deleted is True
    files = db_mgr.get_all_files()
    assert len(files) == 1
    assert files[0]["sort_key"] == "002.txt"

@pytest.mark.unit
def test_database_manager_path_resolver_integration(temp_dir):
    from core.path_resolver import get_project_dir
    project_path = get_project_dir(temp_dir, "MyTestProject", create_if_new=True)
    db_mgr = DatabaseManager(project_path)
    assert db_mgr.db_exists() is False
    db_mgr.init_db()
    assert db_mgr.db_exists() is True
    assert os.path.exists(os.path.join(project_path, "config", "project_data.db"))
