import os
import pytest
from core.workers.token_counter import (
    estimate_tokens,
    get_local_token_count_approx,
    load_token_data,
    save_token_data,
)

@pytest.mark.unit
def test_estimate_tokens_empty():
    assert estimate_tokens("") == 0
    assert estimate_tokens(None) == 0

@pytest.mark.unit
def test_estimate_tokens_latin():
    text = "Hello world, this is a simple English sentence for token estimation testing."
    # 76 chars / 4.0 = 19
    count = estimate_tokens(text)
    assert count > 10
    assert count < 30

@pytest.mark.unit
def test_estimate_tokens_cjk():
    cjk_text = "玄幻修真小説の翻訳テスト"
    count = estimate_tokens(cjk_text)
    assert count > 0

@pytest.mark.unit
def test_get_local_token_count_approx():
    text = "Test metni token sayısı"
    count = get_local_token_count_approx(text)
    assert count > 0

@pytest.mark.unit
def test_load_save_token_data(temp_dir):
    data = {
        "file_token_data": {"001.txt": 1500},
        "total_original_tokens": 1500,
        "total_translated_tokens": 0,
        "total_combined_tokens": 1500
    }
    save_token_data(temp_dir, data)
    loaded = load_token_data(temp_dir)
    assert loaded["total_original_tokens"] == 1500
    assert loaded["file_token_data"]["001.txt"] == 1500
