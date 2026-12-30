import pytest

from core.workers.translation_quality_checker import (
    TranslationQualityChecker,
    normalize_text,
)


@pytest.mark.unit
def test_normalize_text():
    raw = "  This   is a   SAMPLE  text. \n\n "
    normalized = normalize_text(raw)
    assert normalized == "this is a sample text."

@pytest.mark.unit
def test_empty_or_too_short():
    checker = TranslationQualityChecker()
    orig = "Bu orijinal metin yeterince uzundur ve elli karakterden daha fazla yer kaplar."
    assert checker.is_translation_failed(orig, "") is True
    assert checker.is_translation_failed(orig, "Kısa") is True

@pytest.mark.unit
def test_excessive_cjk():
    checker = TranslationQualityChecker(cjk_threshold=0.5)
    orig = "Sample English text that was supposed to be translated."
    # CJK characters > 50% (Chinese/Korean)
    cjk_trans = "玄幻修真小説: 안녕하세요. 안녕하세요. 안녕하세요."
    assert checker.is_translation_failed(orig, cjk_trans) is True

@pytest.mark.unit
def test_untranslated_high_similarity():
    checker = TranslationQualityChecker(similarity_threshold=0.8)
    orig = "This is a long sentence that remains identical in the translation output."
    trans = "This is a long sentence that remains identical in the translation output."
    assert checker.is_translation_failed(orig, trans) is True

@pytest.mark.unit
def test_successful_translation():
    checker = TranslationQualityChecker(similarity_threshold=0.8, use_langdetect=False)
    orig = "This is a long chapter about a young warrior who went into the deep forest to find a hidden magical relic."
    trans = "Bu, saklı bir büyülü kalıntıyı bulmak için derin ormana giden genç bir savaşçı hakkında uzun bir bölümdür."
    assert checker.is_translation_failed(orig, trans) is False
