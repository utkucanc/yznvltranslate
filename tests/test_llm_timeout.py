"""
tests/test_llm_timeout.py — LLMProvider SDK timeout, TranslationWorker tek parça
zaman aşımı + retry sayısı ve durdurma süresi testleri.
"""

import configparser
import json
import sys
import threading
import time
import types
from unittest.mock import MagicMock

from core.llm_provider import (
    DEFAULT_REQUEST_TIMEOUT,
    LLMProvider,
    create_provider_from_config,
)
from core.workers.translation_worker import TranslationWorker


def test_sleeping_provider_triggers_timeout_retries_on_single_chunk_path(monkeypatch, tmp_path):
    in_dir = tmp_path / "download"
    out_dir = tmp_path / "translate"
    in_dir.mkdir()
    out_dir.mkdir()
    (in_dir / "ch01.txt").write_text("Hello world", encoding="utf-8")

    worker = TranslationWorker(
        input_folder=str(in_dir),
        output_folder=str(out_dir),
        api_key="TEST_KEY",
        startpromt="Translate:",
        max_retries=2,
        project_path=str(tmp_path),
        cache_enabled=False,
        terminology_enabled=False,
        api_timeout_seconds=1,
    )
    # Test için kısa thread timeout
    worker.API_CALL_TIMEOUT_SECONDS = 0.2

    call_count = 0

    def _slow_generate(_prompt):
        nonlocal call_count
        call_count += 1
        time.sleep(2.0)
        return "too late"

    fake_provider = MagicMock()
    fake_provider.ep_id = "default_gemini"
    fake_provider.generate.side_effect = _slow_generate
    worker.provider = fake_provider

    # Retry beklemesini hızlandır, ancak _call_api_with_timeout içindeki 0.5s adımı küçültmeden çalışsın diye
    # sadece retry backoff sleep(0.5) çağrıları hızlı dönsün
    real_sleep = time.sleep
    monkeypatch.setattr(time, "sleep", lambda s: real_sleep(0.05) if s >= 0.5 else real_sleep(s))

    worker._process_single_file(0, "ch01.txt", 1)

    assert call_count == 2, f"max_retries=2 için 2 deneme bekleniyordu, {call_count} oldu"
    assert not (out_dir / "translated_ch01.txt").exists()
    err_data = json.loads((out_dir / "translation_errors.json").read_text(encoding="utf-8"))
    assert "ch01.txt" in err_data


def test_stop_interrupts_sleeping_provider_quickly(tmp_path):
    in_dir = tmp_path / "download"
    out_dir = tmp_path / "translate"
    in_dir.mkdir()
    out_dir.mkdir()

    worker = TranslationWorker(
        input_folder=str(in_dir),
        output_folder=str(out_dir),
        api_key="TEST_KEY",
        startpromt="Translate:",
        max_retries=2,
        project_path=str(tmp_path),
        cache_enabled=False,
        terminology_enabled=False,
        api_timeout_seconds=60,
    )

    def _very_slow_generate(_prompt):
        time.sleep(5.0)
        return "never"

    fake_provider = MagicMock()
    fake_provider.generate.side_effect = _very_slow_generate
    worker.provider = fake_provider

    stopper = threading.Timer(0.1, worker.stop)
    stopper.start()
    t0 = time.monotonic()
    res = worker._call_api_with_timeout("prompt")
    elapsed = time.monotonic() - t0
    stopper.cancel()

    assert res is None
    assert elapsed < 1.5, f"Durdurma çok uzun sürdü: {elapsed:.2f}s"


def test_llm_provider_passes_sdk_timeouts(monkeypatch, tmp_path):
    # 1. Gemini HttpOptions(timeout=ms)
    captured_gemini = {}
    fake_genai = types.ModuleType("google.genai")
    fake_types = types.ModuleType("google.genai.types")

    class _FakeHttpOptions:
        def __init__(self, **kwargs):
            self.timeout = kwargs.get("timeout")

    class _FakeClient:
        def __init__(self, **kwargs):
            captured_gemini.update(kwargs)

    fake_types.HttpOptions = _FakeHttpOptions
    fake_genai.Client = _FakeClient
    fake_google = types.ModuleType("google")
    fake_google.genai = fake_genai

    monkeypatch.setitem(sys.modules, "google", fake_google)
    monkeypatch.setitem(sys.modules, "google.genai", fake_genai)
    monkeypatch.setitem(sys.modules, "google.genai.types", fake_types)

    ep_gem = {"id": "g1", "name": "G", "type": "gemini", "model_id": "gemini-2.5-flash"}
    p_gem = LLMProvider(endpoint=ep_gem, api_key="KEY1", timeout=45)
    p_gem._ensure_gemini()
    assert captured_gemini["http_options"].timeout == 45000

    # 2. OpenAI timeout=float(seconds)
    captured_openai = {}
    fake_openai = types.ModuleType("openai")

    class _FakeOpenAI:
        def __init__(self, **kwargs):
            captured_openai.update(kwargs)

    fake_openai.OpenAI = _FakeOpenAI
    monkeypatch.setitem(sys.modules, "openai", fake_openai)

    ep_oai = {"id": "o1", "name": "O", "type": "openai_compatible", "model_id": "gpt-4o", "base_url": "https://api.example.com/v1"}
    p_oai = LLMProvider(endpoint=ep_oai, api_key="KEY2", timeout=90)
    p_oai._ensure_openai()
    assert captured_openai["timeout"] == 90.0

    # 3. create_provider_from_config reads api_timeout_seconds from config.ini (default 120)
    cfg_dir = tmp_path / "config"
    cfg_dir.mkdir()
    cfg = configparser.ConfigParser()
    cfg["API"] = {"gemini_api_key": "LEGACY_KEY", "api_timeout_seconds": "75"}
    with open(cfg_dir / "config.ini", "w", encoding="utf-8") as f:
        cfg.write(f)

    p_cfg = create_provider_from_config(str(tmp_path))
    assert p_cfg.timeout_seconds == 75.0
    assert DEFAULT_REQUEST_TIMEOUT == 120
