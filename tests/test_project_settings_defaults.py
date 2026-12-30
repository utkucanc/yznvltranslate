import configparser

from core.lang_utils import DEFAULT_SOURCE_LANG
from main_window import _load_project_settings_for_dialog


def test_load_project_settings_missing_config_file(tmp_path):
    cfg = configparser.ConfigParser()
    missing_path = str(tmp_path / "nonexistent" / "config.ini")

    result = _load_project_settings_for_dialog(cfg, missing_path, "TestProj")

    assert result["source_lang"] == DEFAULT_SOURCE_LANG
    assert result["translation_provider"] == "llm"
    assert result["max_retries"] == 3


def test_load_project_settings_missing_section_or_empty_source_lang(tmp_path):
    cfg_path = tmp_path / "config.ini"
    cfg_path.write_text("[API]\ntranslation_provider = deepl\n", encoding="utf-8")

    cfg = configparser.ConfigParser()
    result = _load_project_settings_for_dialog(cfg, str(cfg_path), "TestProj")
    assert result["source_lang"] == DEFAULT_SOURCE_LANG
    assert result["translation_provider"] == "deepl"

    cfg_path.write_text("[ProjectInfo]\nsource_lang = \n", encoding="utf-8")
    cfg2 = configparser.ConfigParser()
    result2 = _load_project_settings_for_dialog(cfg2, str(cfg_path), "TestProj")
    assert result2["source_lang"] == DEFAULT_SOURCE_LANG


def test_load_project_settings_preserves_explicit_source_lang(tmp_path):
    cfg_path = tmp_path / "config.ini"
    cfg_path.write_text("[ProjectInfo]\nsource_lang = zh-cn\n", encoding="utf-8")

    cfg = configparser.ConfigParser()
    result = _load_project_settings_for_dialog(cfg, str(cfg_path), "TestProj")
    assert result["source_lang"] == "zh-cn"
