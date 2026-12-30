import logging

from core.workers.prompt_generator import (
    MAX_EXAMPLE_PROMPT_CHARS,
    ContextBuilder,
    contains_secret_like_string,
)


def test_get_saved_prompts_returns_project_own_prompts(tmp_path, monkeypatch):
    project_dir = tmp_path / "MyNovel"
    cfg_dir = project_dir / "config"
    cfg_dir.mkdir(parents=True)
    (cfg_dir / "MyNovel_Prompt_A.txt").write_text("MyNovel prompt content", encoding="utf-8")

    # Başka projeye ait dosyalar AppConfigs/Promts içinde olsa bile sızmamalı
    promts_dir = tmp_path / "Promts"
    promts_dir.mkdir()
    (promts_dir / "cultivation-online.txt").write_text("Other novel content", encoding="utf-8")
    (promts_dir / "OtherNovel_Prompt_A.txt").write_text("Other project prompt", encoding="utf-8")
    monkeypatch.setattr("core.app_paths.get_appconfigs_file", lambda *parts: str(promts_dir))

    builder = ContextBuilder(str(project_dir))
    result = builder.get_saved_prompts(str(project_dir))

    assert "MyNovel prompt content" in result
    assert "Other novel content" not in result
    assert "Other project prompt" not in result


def test_get_saved_prompts_empty_when_project_has_no_prompts_no_leak(tmp_path, monkeypatch):
    project_dir = tmp_path / "BrandNewNovel"
    (project_dir / "config").mkdir(parents=True)

    promts_dir = tmp_path / "Promts"
    promts_dir.mkdir()
    (promts_dir / "cultivation-online.txt").write_text("Cultivation leak", encoding="utf-8")
    (promts_dir / "warpgame.txt").write_text("Warpgame leak", encoding="utf-8")
    monkeypatch.setattr("core.app_paths.get_appconfigs_file", lambda *parts: str(promts_dir))

    builder = ContextBuilder(str(project_dir))
    result = builder.get_saved_prompts(str(project_dir))

    assert result == ""

    context, _ = builder.build_context()
    assert "Cultivation leak" not in context
    assert "Warpgame leak" not in context


def test_get_saved_prompts_truncates_long_example_and_logs(tmp_path, monkeypatch, caplog):
    project_dir = tmp_path / "LongNovel"
    cfg_dir = project_dir / "config"
    cfg_dir.mkdir(parents=True)
    long_text = "A" * (MAX_EXAMPLE_PROMPT_CHARS + 500)
    (cfg_dir / "LongNovel_Prompt_A.txt").write_text(long_text, encoding="utf-8")

    promts_dir = tmp_path / "Promts"
    promts_dir.mkdir()
    monkeypatch.setattr("core.app_paths.get_appconfigs_file", lambda *parts: str(promts_dir))

    builder = ContextBuilder(str(project_dir))
    with caplog.at_level(logging.INFO):
        result = builder.get_saved_prompts(str(project_dir))

    # Başlık + newline + MAX_EXAMPLE_PROMPT_CHARS karakter
    body = result.split("\n", 1)[1]
    assert len(body) == MAX_EXAMPLE_PROMPT_CHARS
    assert "kısaltıldı" in caplog.text


def test_get_saved_prompts_skips_secret_like_example_files(tmp_path, monkeypatch):
    project_dir = tmp_path / "SecretCheckNovel"
    (project_dir / "config").mkdir(parents=True)
    promts_dir = tmp_path / "Promts"
    promts_dir.mkdir()
    monkeypatch.setattr("core.app_paths.get_appconfigs_file", lambda *parts: str(promts_dir))

    secret_file = tmp_path / "bad_example.txt"
    fake_key = "AIza" + "FakeTestKey1234567890"
    secret_file.write_text(f"Prompt with key {fake_key}", encoding="utf-8")

    clean_file = tmp_path / "good_example.txt"
    clean_file.write_text("Clean example prompt", encoding="utf-8")

    assert contains_secret_like_string(f"key={fake_key}") is True
    assert contains_secret_like_string("Normal translation prompt") is False

    builder = ContextBuilder(str(project_dir))
    result = builder.get_saved_prompts(
        str(project_dir),
        example_files=[str(secret_file), str(clean_file)],
    )

    assert "Clean example prompt" in result
    assert fake_key not in result
    assert "bad_example.txt" in builder.last_skipped_secret_files
