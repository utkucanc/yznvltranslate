"""
tests/test_validators.py — validate_project_name ve slugify_endpoint_id parametreli testleri.
Qt gerektirmez.
"""

import pytest

from core.project_manager import ProjectManager
from core.validators import slugify_endpoint_id, validate_project_name


@pytest.mark.parametrize(
    "name",
    [
        "Novel",
        "Benim Projem 1",
        "Ölümsüz Çağrı",
        "Şehir_İçindeki-Gölgeler",
        "Ğüzel_İsim_2026",
        "Çeviri-Denemesi",
        "日本語タイトル",
        "a",
        "A" * 64,
        "123_456-789",
    ],
)
def test_validate_project_name_valid(name):
    ok, reason = validate_project_name(name)
    assert ok is True
    assert reason == ""


@pytest.mark.parametrize(
    "name",
    [
        "",
        "   ",
        "\t\n",
        "A" * 65,
        "a/b",
        "a\\b",
        "../secret",
        "..\\x",
        "foo..bar",
        "proje.",
        "proje ",
        "CON",
        "con",
        "PRN",
        "AUX",
        "NUL",
        "COM1",
        "com9",
        "LPT1",
        "lpt9",
        "Proje:Test",
        "Proje*Test",
        "Proje?Test",
        "Proje<Test>",
        "Proje|Test",
        'Proje"Test',
    ],
)
def test_validate_project_name_invalid(name):
    ok, reason = validate_project_name(name)
    assert ok is False
    assert isinstance(reason, str) and len(reason) > 0


@pytest.mark.parametrize(
    "raw_id,expected",
    [
        ("default_gemini", "default_gemini"),
        ("openai-gpt4", "openai-gpt4"),
        ("../evil/id", "evil_id"),
        ("a/b\\c", "a_b_c"),
        ("CON", "ep_CON"),
        ("nul", "ep_nul"),
        ("...", "endpoint"),
        ("   my endpoint!@#  ", "my_endpoint"),
        ("x" * 80, "x" * 64),
    ],
)
def test_slugify_endpoint_id(raw_id, expected):
    assert slugify_endpoint_id(raw_id) == expected


def test_project_manager_create_project_rejects_invalid_name(tmp_path):
    pm = ProjectManager(str(tmp_path))
    ok, msg = pm.create_project("../bad_name", "https://example.com")
    assert ok is False
    assert msg

    ok_valid, _ = pm.create_project("Geçerli_Proje_1", "https://example.com")
    assert ok_valid is True
