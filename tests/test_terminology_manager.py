import os
import pytest
from terminology.terminology_manager import TerminologyManager

@pytest.mark.unit
def test_terminology_crud(sample_project_dir):
    tm = TerminologyManager(sample_project_dir)
    assert len(tm.get_all_terms()) == 0

    # Terim Ekleme
    tm.add_term("Golden Core", "Altın Öz", note="Cultivation stage", ambiguous=False)
    assert len(tm.get_all_terms()) == 1
    assert tm.get_all_terms()[0]["target"] == "Altın Öz"

    # Terim Güncelleme
    tm.add_term("golden core", "Altın Çekirdek", note="Guncellendi", ambiguous=False)
    assert len(tm.get_all_terms()) == 1
    assert tm.get_all_terms()[0]["target"] == "Altın Çekirdek"

    # Terim Silme
    tm.remove_term("Golden Core")
    assert len(tm.get_all_terms()) == 0

@pytest.mark.unit
def test_build_injected_source(sample_project_dir):
    tm = TerminologyManager(sample_project_dir)
    tm.add_term("Nascent Soul", "Ruh Embriyosu")
    tm.add_term("Qi", "Qi")

    text = "The cultivator achieved Nascent Soul stage and gathered Qi."
    injected = tm.build_injected_source(text, source_lang="en")

    assert "Ruh Embriyosu" in injected
    assert "Nascent Soul" not in injected

@pytest.mark.unit
def test_build_prompt_section(sample_project_dir):
    tm = TerminologyManager(sample_project_dir)
    tm.add_term("Heavenly Tribulation", "Göksel Bela", note="Önemli")

    prompt_section = tm.build_prompt_section()
    assert "[TERMİNOLOJİ KURALLARI" in prompt_section
    assert "Heavenly Tribulation → Göksel Bela (Önemli)" in prompt_section

@pytest.mark.unit
def test_auto_extract_terms(sample_project_dir, mock_llm_provider):
    tm = TerminologyManager(sample_project_dir)
    sample_text = "Elder Lin and Brother reached the Nascent Soul realm."

    added_count = tm.auto_extract_terms(sample_text, mock_llm_provider)
    assert added_count == 4
    terms = tm.get_all_terms()
    assert any(t["source"] == "Nascent Soul" for t in terms)
    assert any(t["source"] == "Brother" and t["ambiguous"] is True for t in terms)

@pytest.mark.unit
def test_import_export_text(sample_project_dir):
    tm = TerminologyManager(sample_project_dir)
    tm.add_term("Sword", "Kılıç")
    tm.add_term("Shield", "Kalkan")

    exported = tm.export_to_text(delimiter="=")
    assert "Sword=Kılıç" in exported
    assert "Shield=Kalkan" in exported

    tm2 = TerminologyManager(sample_project_dir)
    tm2.clear()
    assert len(tm2.get_all_terms()) == 0

    tm2.import_from_text(exported, delimiter="=")
    assert len(tm2.get_all_terms()) == 2
