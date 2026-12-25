"""
tests/test_auto_terminology_extraction.py — Otomatik terim çıkarmanın proje başına
tek seferlik olması, [TerminologyOp] bayrağı, kapalı ayar ve yeniden deneme testleri.
"""

import configparser
import logging
from unittest.mock import MagicMock

from core.workers.translation_worker import TranslationWorker
from terminology.terminology_manager import TerminologyManager


def _setup_project(tmp_path, terms=None, extra_section=None):
    in_dir = tmp_path / "download"
    out_dir = tmp_path / "translate"
    cfg_dir = tmp_path / "config"
    in_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)
    cfg_dir.mkdir(parents=True, exist_ok=True)
    (in_dir / "ch01.txt").write_text("Hero entered the sect.", encoding="utf-8")

    cfg = configparser.ConfigParser()
    cfg["ProjectInfo"] = {"link": "https://example.com"}
    if extra_section:
        cfg[extra_section[0]] = extra_section[1]
    with open(cfg_dir / "config.ini", "w", encoding="utf-8") as f:
        cfg.write(f)

    if terms:
        tm = TerminologyManager(str(tmp_path))
        tm.terms = list(terms)
        tm._save()

    return in_dir, out_dir, cfg_dir / "config.ini"


def test_zero_terms_extracts_once_and_skips_on_second_run(tmp_path, caplog):
    in_dir, out_dir, cfg_path = _setup_project(tmp_path, terms=None)

    fake_provider = MagicMock()
    fake_provider.ep_id = "ep"
    fake_provider.generate.return_value = "Sect → Tarikat"

    # 1. çalıştırma: 0 terim, bayrak yok -> 1 istek atılır ve bayrak yazılır
    w1 = TranslationWorker(
        input_folder=str(in_dir),
        output_folder=str(out_dir),
        api_key="K",
        startpromt="T:",
        project_path=str(tmp_path),
        cache_enabled=False,
        terminology_enabled=True,
        auto_terminology_extraction=True,
    )
    w1.provider = fake_provider
    w1._init_cache_and_terminology()

    assert fake_provider.generate.call_count == 1
    tm = TerminologyManager(str(tmp_path))
    assert len(tm.terms) == 1
    assert tm.auto_extract_attempted() is True

    cfg = configparser.ConfigParser()
    cfg.read(cfg_path, encoding="utf-8")
    assert cfg.get("ProjectInfo", "link") == "https://example.com"  # mevcut bölüm korunmalı
    assert cfg.getboolean("TerminologyOp", "auto_extract_attempted") is True
    assert cfg.get("TerminologyOp", "auto_extract_result_count") == "1"
    assert cfg.get("TerminologyOp", "auto_extract_attempted_at")

    # Aynı proje üzerinde 2. çalıştırma (terimler elle temizlense bile bayrak varsa atlanmalı)
    tm.clear()
    w2 = TranslationWorker(
        input_folder=str(in_dir),
        output_folder=str(out_dir),
        api_key="K",
        startpromt="T:",
        project_path=str(tmp_path),
        cache_enabled=False,
        terminology_enabled=True,
        auto_terminology_extraction=True,
    )
    w2.provider = fake_provider
    with caplog.at_level(logging.INFO):
        w2._init_cache_and_terminology()

    # Toplam çıkarma isteği hala 1 olmalı
    assert fake_provider.generate.call_count == 1
    assert any("daha önce denendi" in r.getMessage() for r in caplog.records)

    # Bayrak sıfırlanırsa tekrar denenir
    tm.reset_auto_extract_attempted()
    assert tm.auto_extract_attempted() is False
    w3 = TranslationWorker(
        input_folder=str(in_dir),
        output_folder=str(out_dir),
        api_key="K",
        startpromt="T:",
        project_path=str(tmp_path),
        cache_enabled=False,
        terminology_enabled=True,
        auto_terminology_extraction=True,
    )
    w3.provider = fake_provider
    w3._init_cache_and_terminology()
    assert fake_provider.generate.call_count == 2


def test_two_terms_project_does_not_trigger_extraction(tmp_path):
    in_dir, out_dir, _ = _setup_project(
        tmp_path,
        terms=[
            {"source": "A", "target": "B", "ambiguous": False},
            {"source": "C", "target": "D", "ambiguous": False},
        ],
    )
    fake_provider = MagicMock()
    fake_provider.ep_id = "ep"

    w = TranslationWorker(
        input_folder=str(in_dir),
        output_folder=str(out_dir),
        api_key="K",
        startpromt="T:",
        project_path=str(tmp_path),
        cache_enabled=False,
        terminology_enabled=True,
        auto_terminology_extraction=True,
    )
    w.provider = fake_provider
    w._init_cache_and_terminology()

    assert fake_provider.generate.call_count == 0


def test_disabled_setting_does_not_trigger_extraction(tmp_path):
    in_dir, out_dir, _ = _setup_project(tmp_path, terms=None)
    fake_provider = MagicMock()
    fake_provider.ep_id = "ep"

    w = TranslationWorker(
        input_folder=str(in_dir),
        output_folder=str(out_dir),
        api_key="K",
        startpromt="T:",
        project_path=str(tmp_path),
        cache_enabled=False,
        terminology_enabled=True,
        auto_terminology_extraction=False,
    )
    w.provider = fake_provider
    w._init_cache_and_terminology()

    assert fake_provider.generate.call_count == 0
    assert TerminologyManager(str(tmp_path)).auto_extract_attempted() is False


def test_unparseable_response_still_marks_attempted(tmp_path):
    in_dir, out_dir, cfg_path = _setup_project(tmp_path, terms=None)
    fake_provider = MagicMock()
    fake_provider.ep_id = "ep"
    fake_provider.generate.return_value = "Ayrıştırılamayan düz metin yanıtı"

    w1 = TranslationWorker(
        input_folder=str(in_dir),
        output_folder=str(out_dir),
        api_key="K",
        startpromt="T:",
        project_path=str(tmp_path),
        cache_enabled=False,
        terminology_enabled=True,
        auto_terminology_extraction=True,
    )
    w1.provider = fake_provider
    w1._init_cache_and_terminology()

    assert fake_provider.generate.call_count == 1
    assert TerminologyManager(str(tmp_path)).auto_extract_attempted() is True

    cfg = configparser.ConfigParser()
    cfg.read(cfg_path, encoding="utf-8")
    assert cfg.get("TerminologyOp", "auto_extract_result_count") == "0"

    # İkinci çalıştırmada tekrar denenmemeli
    w2 = TranslationWorker(
        input_folder=str(in_dir),
        output_folder=str(out_dir),
        api_key="K",
        startpromt="T:",
        project_path=str(tmp_path),
        cache_enabled=False,
        terminology_enabled=True,
        auto_terminology_extraction=True,
    )
    w2.provider = fake_provider
    w2._init_cache_and_terminology()
    assert fake_provider.generate.call_count == 1
