import pytest

from core.workers.text_utils import TextUtils


@pytest.mark.unit
def test_split_into_paragraphs_basic():
    text = (
        "Bu birinci paragraf ve yeterince uzun bir paragraftır.\n\n"
        "Bu ikinci paragraf da yeterince uzun cümle içeriyor.\n\n"
        "Bu da üçüncü paragraf örneğidir."
    )
    paragraphs = TextUtils.split_into_paragraphs(text, min_length=20)
    assert len(paragraphs) == 3
    assert "birinci" in paragraphs[0]
    assert "ikinci" in paragraphs[1]
    assert "üçüncü" in paragraphs[2]

@pytest.mark.unit
def test_split_into_paragraphs_min_length_merging():
    text = "Kısa.\n\nBiraz daha kısa.\n\nBu nihayet min_length sınırını geçen bir paragraftır."
    paragraphs = TextUtils.split_into_paragraphs(text, min_length=30)
    assert len(paragraphs) == 1
    assert "Kısa." in paragraphs[0]
    assert "nihayet" in paragraphs[0]

@pytest.mark.unit
def test_split_into_paragraphs_empty_text():
    paragraphs = TextUtils.split_into_paragraphs("")
    assert paragraphs == [""]
