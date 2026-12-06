"""
tests/test_lang_utils_and_cjk.py — CJK terim enjeksiyonu ve dil kodu normalleştirme testleri.
"""

import pytest

from core.lang_utils import is_cjk, normalize_lang
from terminology.terminology_manager import TerminologyManager


@pytest.mark.parametrize(
    "raw,expected,cjk",
    [
        ("zh-cn", "zh", True),
        ("zh-CN", "zh", True),
        ("zh_TW", "zh", True),
        ("zh-hans", "zh", True),
        ("kr", "ko", True),
        ("ko-KR", "ko", True),
        ("jp", "ja", True),
        ("ja-JP", "ja", True),
        ("en", "en", False),
        ("en-US", "en", False),
        ("tr", "tr", False),
    ],
)
def test_normalize_lang_and_is_cjk(raw, expected, cjk):
    assert normalize_lang(raw) == expected
    assert is_cjk(raw) is cjk


def _make_manager(tmp_path, terms):
    mgr = TerminologyManager(str(tmp_path))
    mgr.terms = list(terms)
    mgr._invalidate_pattern_cache()
    return mgr


@pytest.mark.parametrize("lang_code", ["zh-cn", "zh-tw", "zh-CN", "zh_TW", "zh"])
def test_cjk_chinese_variants_inject_inside_sentence_and_spaced(tmp_path, lang_code):
    mgr = _make_manager(
        tmp_path,
        [{"source": "林动", "target": "Lin Dong", "ambiguous": False}],
    )
    # Hem boşlukla ayrılmış hem CJK karakterlerle çevrili geçişler
    src = "林动来了，林动和朋友一起走了，这是 林动 的故事。"
    out = mgr.build_injected_source(src, source_lang=lang_code)
    assert out == "Lin Dong来了，Lin Dong和朋友一起走了，这是 Lin Dong 的故事。"


def test_cjk_japanese_and_korean_inject_inside_sentence(tmp_path):
    mgr_ja = _make_manager(tmp_path, [{"source": "魔法", "target": "Büyü", "ambiguous": False}])
    assert mgr_ja.build_injected_source("古代の魔法を使う。", source_lang="ja") == "古代のBüyüを使う。"
    assert mgr_ja.build_injected_source("古代の魔法を使う。", source_lang="ja-JP") == "古代のBüyüを使う。"

    mgr_ko = _make_manager(tmp_path, [{"source": "마법", "target": "Büyü", "ambiguous": False}])
    assert mgr_ko.build_injected_source("고대의마법을 사용했다.", source_lang="ko") == "고대의Büyü을 사용했다."
    assert mgr_ko.build_injected_source("고대의마법을 사용했다.", source_lang="kr") == "고대의Büyü을 사용했다."


def test_english_word_boundary_longest_match_and_case_insensitive(tmp_path):
    mgr = _make_manager(
        tmp_path,
        [
            {"source": "Fire", "target": "Ateş", "ambiguous": False},
            {"source": "Fire Ball", "target": "Ateş Topu", "ambiguous": False},
            {"source": "Secret", "target": "Gizli", "ambiguous": True},
        ],
    )
    # En uzun eşleşme önceliği, büyük/küçük harf duyarsızlık, \b sınırı ('Firewall' değişmez), ambiguous süzülmesi
    src = "He cast fire ball and FIRE near the Firewall. Secret stays."
    out = mgr.build_injected_source(src, source_lang="en")
    assert out == "He cast Ateş Topu and Ateş near the Firewall. Secret stays."
