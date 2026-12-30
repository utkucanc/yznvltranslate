import pytest

from core.utils import format_file_size, natural_sort_key


@pytest.mark.unit
def test_format_file_size_bytes():
    assert format_file_size(500) == "500 B"

@pytest.mark.unit
def test_format_file_size_kilobytes():
    assert format_file_size(1024) == "1.00 KB"
    assert format_file_size(1536) == "1.50 KB"

@pytest.mark.unit
def test_format_file_size_megabytes():
    assert format_file_size(1024 * 1024) == "1.00 MB"
    assert format_file_size(2.5 * 1024 * 1024) == "2.50 MB"

@pytest.mark.unit
def test_format_file_size_gigabytes():
    assert format_file_size(1024 * 1024 * 1024) == "1.00 GB"

@pytest.mark.unit
def test_natural_sort_key_numeric_ordering():
    files = ["chapter_10.txt", "chapter_1.txt", "chapter_2.txt", "chapter_20.txt"]
    sorted_files = sorted(files, key=natural_sort_key)
    assert sorted_files == ["chapter_1.txt", "chapter_2.txt", "chapter_10.txt", "chapter_20.txt"]

@pytest.mark.unit
def test_natural_sort_key_mixed():
    items = ["v1.0", "v1.2", "v1.10", "v1.1"]
    sorted_items = sorted(items, key=natural_sort_key)
    assert sorted_items == ["v1.0", "v1.1", "v1.2", "v1.10"]
