"""
core/lang_utils.py — Dil kodu normalleştirme ve CJK tespiti yardımcıları.
"""

from __future__ import annotations

_LANG_ALIASES = {
    "kr": "ko",
    "kor": "ko",
    "jp": "ja",
    "jpn": "ja",
    "chi": "zh",
    "zho": "zh",
    "cmn": "zh",
    "yue": "zh",
}

_CJK_BASE_LANGS = frozenset({"zh", "ja", "ko"})
DEFAULT_SOURCE_LANG = "en"


def normalize_lang(code: str | None) -> str:
    """
    Verilen dil kodunu küçük harfli taban koda dönüştürür.
    Örnekler:
      'zh-cn', 'zh-CN', 'zh_TW', 'zh-hans' -> 'zh'
      'kr', 'ko-KR' -> 'ko'
      'jp', 'ja-JP' -> 'ja'
    """
    if not isinstance(code, str):
        return ""
    cleaned = code.strip().lower().replace("_", "-")
    if not cleaned:
        return ""
    base = cleaned.split("-", 1)[0]
    return _LANG_ALIASES.get(base, base)


def is_cjk(code: str | None) -> bool:
    """Dil kodunun Çince, Japonca veya Korece (CJK) olup olmadığını döndürür."""
    return normalize_lang(code) in _CJK_BASE_LANGS
