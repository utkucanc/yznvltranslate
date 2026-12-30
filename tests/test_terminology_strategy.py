"""
tests/test_terminology_strategy.py — Birleştirilmiş terminoloji stratejisi (inject,
prompt_block, off) ve tüm yollarda (tek parça, paragraf, batch, klasik) gönderilen
prompt içeriği testleri.
"""

from unittest.mock import MagicMock

from core.workers.translation_worker import TranslationWorker
from terminology.terminology_manager import TerminologyManager


def _setup_project_with_terms(tmp_path):
    in_dir = tmp_path / "download"
    out_dir = tmp_path / "translate"
    cfg_dir = tmp_path / "config"
    in_dir.mkdir()
    out_dir.mkdir()
    cfg_dir.mkdir()

    mgr = TerminologyManager(str(tmp_path))
    mgr.terms = [
        {"source": "Fireball", "target": "AteşTopu", "ambiguous": False},
        {"source": "AmbiguousTerm", "target": "Belirsiz", "ambiguous": True},
    ]
    mgr._save()
    return in_dir, out_dir


def test_terminology_manager_apply_terminology_modes(tmp_path):
    _setup_project_with_terms(tmp_path)
    mgr = TerminologyManager(str(tmp_path))

    # inject
    text_inj, block_inj = mgr.apply_terminology("Cast Fireball and AmbiguousTerm.", mode="inject", source_lang="en")
    assert text_inj == "Cast AteşTopu and AmbiguousTerm."
    assert block_inj == ""

    # prompt_block (belirsiz terimler süzülmeli)
    text_pb, block_pb = mgr.apply_terminology("Cast Fireball and AmbiguousTerm.", mode="prompt_block", source_lang="en")
    assert text_pb == "Cast Fireball and AmbiguousTerm."
    assert "Fireball → AteşTopu" in block_pb
    assert "AmbiguousTerm" not in block_pb

    # off
    text_off, block_off = mgr.apply_terminology("Cast Fireball.", mode="off", source_lang="en")
    assert text_off == "Cast Fireball."
    assert block_off == ""


def test_single_file_and_paragraph_paths_respect_terminology_mode(monkeypatch, tmp_path):
    in_dir, out_dir = _setup_project_with_terms(tmp_path)
    (in_dir / "ch01.txt").write_text("Hero cast Fireball.", encoding="utf-8")

    # 1. inject (varsayılan)
    sent_inject = []
    w_inj = TranslationWorker(
        input_folder=str(in_dir),
        output_folder=str(out_dir),
        api_key="K",
        startpromt="Translate:",
        project_path=str(tmp_path),
        cache_enabled=False,
        terminology_enabled=True,
        terminology_mode="inject",
        auto_terminology_extraction=False,
    )
    fake_p = MagicMock()
    fake_p.ep_id = "ep"
    fake_p.generate.side_effect = lambda p, **_kw: sent_inject.append(p) or "Kahraman AteşTopu attı."
    w_inj.provider = fake_p
    w_inj._init_cache_and_terminology()
    assert w_inj.terminology_section == ""
    monkeypatch.setattr(w_inj, "is_translation_failed", lambda *_a, **_kw: False)

    w_inj._process_single_file(0, "ch01.txt", 1)
    assert len(sent_inject) == 1
    assert "[TERMİNOLOJİ KURALLARI" not in sent_inject[0]
    assert "AteşTopu" in sent_inject[0]

    # 2. prompt_block
    (out_dir / "translated_ch01.txt").unlink()
    sent_pb = []
    w_pb = TranslationWorker(
        input_folder=str(in_dir),
        output_folder=str(out_dir),
        api_key="K",
        startpromt="Translate:",
        project_path=str(tmp_path),
        cache_enabled=False,
        terminology_enabled=True,
        terminology_mode="prompt_block",
        auto_terminology_extraction=False,
    )
    fake_p2 = MagicMock()
    fake_p2.ep_id = "ep"
    fake_p2.generate.side_effect = lambda p, **_kw: sent_pb.append(p) or "Kahraman AteşTopu attı."
    w_pb.provider = fake_p2
    w_pb._init_cache_and_terminology()
    assert "Fireball → AteşTopu" in w_pb.terminology_section
    assert "AmbiguousTerm" not in w_pb.terminology_section
    monkeypatch.setattr(w_pb, "is_translation_failed", lambda *_a, **_kw: False)

    w_pb._process_single_file(0, "ch01.txt", 1)
    assert len(sent_pb) == 1
    assert "[TERMİNOLOJİ KURALLARI" in sent_pb[0]
    assert "Hero cast Fireball." in sent_pb[0]


def test_paragraph_path_inject_vs_prompt_block(monkeypatch, tmp_path):
    in_dir, out_dir = _setup_project_with_terms(tmp_path)
    monkeypatch.setattr(
        "core.workers.translation_worker.TextUtils.split_into_paragraphs",
        lambda _c: ["First Fireball.", "Second Fireball."],
    )

    for mode, expect_block, expect_injected in (
        ("inject", False, True),
        ("prompt_block", True, False),
    ):
        sent = []
        w = TranslationWorker(
            input_folder=str(in_dir),
            output_folder=str(out_dir),
            api_key="K",
            startpromt="Translate:",
            project_path=str(tmp_path),
            cache_enabled=False,
            terminology_enabled=True,
            terminology_mode=mode,
            auto_terminology_extraction=False,
        )
        fake_p = MagicMock()
        fake_p.ep_id = "ep"
        fake_p.generate.side_effect = lambda p, sent=sent, **_kw: sent.append(p) or "Birinci.\n\n===PARAGRAPH_BREAK===\n\nİkinci."
        w.provider = fake_p
        w._init_cache_and_terminology()

        status, _ = w._translate_paragraphs("First Fireball.\n\nSecond Fireball.")
        assert status == "OK"
        assert ("[TERMİNOLOJİ KURALLARI" in sent[0]) is expect_block
        if expect_injected:
            assert "First AteşTopu." in sent[0]
        else:
            assert "First Fireball." in sent[0]


def test_batch_path_inject_vs_prompt_block(tmp_path):
    in_dir, out_dir = _setup_project_with_terms(tmp_path)
    (in_dir / "ch01.txt").write_text("First Fireball.", encoding="utf-8")
    (in_dir / "ch02.txt").write_text("Second Fireball.", encoding="utf-8")

    for mode, expect_block, expect_injected in (
        ("inject", False, True),
        ("prompt_block", True, False),
    ):
        sent = []
        w = TranslationWorker(
            input_folder=str(in_dir),
            output_folder=str(out_dir),
            api_key="K",
            startpromt="Translate:",
            project_path=str(tmp_path),
            cache_enabled=False,
            terminology_enabled=True,
            terminology_mode=mode,
            batch_enabled=True,
            auto_terminology_extraction=False,
        )
        fake_p = MagicMock()
        fake_p.ep_id = "ep"
        fake_p.generate.side_effect = lambda p, sent=sent, **_kw: sent.append(p) or (
            "===CHAPTER_START===\nBirinci.\n===CHAPTER_END===\n"
            "===CHAPTER_START===\nİkinci.\n===CHAPTER_END==="
        )
        w.provider = fake_p
        w._init_cache_and_terminology()

        failed = w._process_batch(["ch01.txt", "ch02.txt"], 0, 1)
        assert failed == []
        assert len(sent) == 1
        assert ("[TERMİNOLOJİ KURALLARI" in sent[0]) is expect_block
        if expect_injected:
            assert "First AteşTopu." in sent[0]
            assert "Second AteşTopu." in sent[0]
        else:
            assert "First Fireball." in sent[0]
            assert "Second Fireball." in sent[0]


def test_classic_provider_defaults_terminology_mode_to_off(tmp_path):
    in_dir, out_dir = _setup_project_with_terms(tmp_path)
    w = TranslationWorker(
        input_folder=str(in_dir),
        output_folder=str(out_dir),
        api_key="",
        startpromt="",
        project_path=str(tmp_path),
        terminology_enabled=True,
        translation_provider="google",
    )
    assert w.terminology_mode == "off"
