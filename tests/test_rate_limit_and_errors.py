"""
tests/test_rate_limit_and_errors.py — Paylaşılan endpoint RateLimiter,
istisna tabanlı hata sınıflandırması (GEÇİCİ_LIMIT, GÜNLÜK_KOTA, ...),
geçici 429 bekleme/yeniden deneme, günlük kota duraklatma ve '5003' yanlış
pozitif kontrolü testleri.
"""

from types import SimpleNamespace
from unittest.mock import MagicMock

import google.genai.errors as genai_errors
import openai
import pytest

from core.llm_errors import (
    ContentBlockedError,
    DailyQuotaError,
    LLMEmptyResponseError,
    ERROR_DIGER,
    ERROR_GECICI_LIMIT,
    ERROR_GUNLUK_KOTA,
    ERROR_ICERIK_RED,
    ERROR_KIMLIK,
    ERROR_SUNUCU,
    ERROR_ZAMAN_ASIMI,
    classify_llm_error,
    extract_retry_after,
)
from core.llm_provider import LLMProvider, get_endpoint_limiter
from core.workers.translation_worker import TranslationWorker


def test_error_classifier_uses_exception_types_and_ignores_5003_substring():
    # "Bölüm 5003" içeren düz RuntimeError SUNUCU olmamalı!
    assert classify_llm_error(RuntimeError("Bölüm 5003 işlenemedi")) == ERROR_DIGER
    assert classify_llm_error(RuntimeError("429 sayısı metinde geçti")) == ERROR_DIGER

    # google-genai APIError sınıfları
    e_429_rpm = genai_errors.APIError(429, {"error": {"message": "Rate limit", "status": "RESOURCE_EXHAUSTED"}})
    assert classify_llm_error(e_429_rpm) == ERROR_GECICI_LIMIT

    e_429_daily = genai_errors.APIError(
        429, {"error": {"message": "GenerateRequestsPerDayPerProjectPerModel-FreeTier", "status": "RESOURCE_EXHAUSTED"}}
    )
    assert classify_llm_error(e_429_daily) == ERROR_GUNLUK_KOTA

    e_401 = genai_errors.APIError(401, {"error": {"message": "Invalid API key"}})
    assert classify_llm_error(e_401) == ERROR_KIMLIK

    e_503 = genai_errors.ServerError(503, {"error": {"message": "Service unavailable"}})
    assert classify_llm_error(e_503) == ERROR_SUNUCU

    # OpenAI sınıfları
    req = SimpleNamespace(url="https://api.openai.com/v1/chat/completions", method="POST", headers={})
    resp_429 = SimpleNamespace(status_code=429, headers={"Retry-After": "7"}, request=req, text="rate limit")
    oai_429 = openai.RateLimitError("Rate limit", response=resp_429, body={"error": {"code": "rate_limit_exceeded"}})
    assert classify_llm_error(oai_429) == ERROR_GECICI_LIMIT
    assert extract_retry_after(oai_429) == 7.0

    oai_daily = openai.RateLimitError(
        "Quota exceeded", response=resp_429, body={"error": {"code": "insufficient_quota"}}
    )
    assert classify_llm_error(oai_daily) == ERROR_GUNLUK_KOTA

    assert classify_llm_error(openai.APITimeoutError(request=req)) == ERROR_ZAMAN_ASIMI
    assert classify_llm_error(TimeoutError("timeout")) == ERROR_ZAMAN_ASIMI
    assert classify_llm_error(ContentBlockedError("SAFETY")) == ERROR_ICERIK_RED
    assert classify_llm_error(DailyQuotaError("DeepL 456")) == ERROR_GUNLUK_KOTA


def test_shared_rate_limiter_per_endpoint_and_acquire_called(monkeypatch):
    lim1 = get_endpoint_limiter("ep_shared_test", rpm=10)
    lim2 = get_endpoint_limiter("ep_shared_test", rpm=10)
    assert lim1 is lim2

    acquired = []
    monkeypatch.setattr(lim1, "acquire", lambda tokens, stop_check=None: acquired.append(tokens) or True)

    ep = {"id": "ep_shared_test", "name": "Test", "type": "gemini", "model_id": "gemini-2.5-flash", "rpm": 10}
    p1 = LLMProvider(endpoint=ep, api_key="K1")
    p2 = LLMProvider(endpoint=ep, api_key="K2")
    monkeypatch.setattr(p1, "_gemini_generate", lambda _p: "ok1")
    monkeypatch.setattr(p2, "_gemini_generate", lambda _p: "ok2")

    assert p1.generate("hi") == "ok1"
    assert p2.generate("hi") == "ok2"
    assert len(acquired) == 2


def test_transient_429_waits_and_retries_with_same_key(monkeypatch, tmp_path):
    in_dir = tmp_path / "download"
    out_dir = tmp_path / "translate"
    in_dir.mkdir()
    out_dir.mkdir()

    worker = TranslationWorker(
        input_folder=str(in_dir),
        output_folder=str(out_dir),
        api_key="SINGLE_KEY",
        startpromt="Translate:",
        max_retries=3,
        project_path=str(tmp_path),
        cache_enabled=False,
        terminology_enabled=False,
    )

    req = SimpleNamespace(url="https://api.example.com", method="POST", headers={})
    resp = SimpleNamespace(status_code=429, headers={"Retry-After": "3"}, request=req, text="rate limit")
    transient_err = openai.RateLimitError("RPM limit", response=resp, body={})

    calls = {"n": 0}

    def _gen(_prompt):
        calls["n"] += 1
        if calls["n"] < 2:
            raise transient_err
        return "Başarılı çeviri"

    fake_provider = MagicMock()
    fake_provider.ep_id = "single_ep"
    fake_provider.rotate_key.return_value = False
    fake_provider.generate.side_effect = _gen
    worker.provider = fake_provider

    slept = []
    monkeypatch.setattr(worker, "_sleep_interruptible", lambda sec: slept.append(sec) or True)

    res = worker._call_api_with_retry("prompt")
    assert res == "Başarılı çeviri"
    assert calls["n"] == 2
    assert slept == [3.0]
    assert worker.is_running is True


def test_daily_quota_pauses_instead_of_terminating(monkeypatch, tmp_path):
    in_dir = tmp_path / "download"
    out_dir = tmp_path / "translate"
    in_dir.mkdir()
    out_dir.mkdir()

    worker = TranslationWorker(
        input_folder=str(in_dir),
        output_folder=str(out_dir),
        api_key="SINGLE_KEY",
        startpromt="Translate:",
        max_retries=3,
        project_path=str(tmp_path),
        cache_enabled=False,
        terminology_enabled=False,
    )

    daily_err = genai_errors.APIError(
        429, {"error": {"message": "GenerateRequestsPerDayPerProjectPerModel-FreeTier", "status": "RESOURCE_EXHAUSTED"}}
    )
    fake_provider = MagicMock()
    fake_provider.ep_id = "single_ep"
    fake_provider.rotate_key.return_value = False
    fake_provider.generate.side_effect = daily_err
    worker.provider = fake_provider

    paused_events = []
    worker.quota_paused.connect(lambda msg: (paused_events.append(msg), setattr(worker, "is_paused", False), worker.stop()))

    res = worker._call_api_with_retry("prompt")
    assert res is None
    assert len(paused_events) == 1
    assert "kota" in paused_events[0].lower()


def test_empty_response_error_classification_and_raise(monkeypatch):
    assert classify_llm_error(LLMEmptyResponseError("empty")) == ERROR_DIGER

    ep_gem = {"id": "ep_gem", "name": "Gem", "type": "gemini", "model_id": "gemini-2.5-flash"}
    p_gem = LLMProvider(endpoint=ep_gem, api_key="K")
    fake_gem_client = MagicMock()
    fake_gem_client.models.generate_content.return_value = SimpleNamespace(prompt_feedback=None, text="")
    monkeypatch.setattr(p_gem, "_ensure_gemini", lambda: fake_gem_client)
    with pytest.raises(LLMEmptyResponseError):
        p_gem._gemini_generate("hi")

    ep_oai = {"id": "ep_oai", "name": "Oai", "type": "openai_compatible", "model_id": "gpt-4o"}
    p_oai = LLMProvider(endpoint=ep_oai, api_key="K")
    fake_oai_client = MagicMock()
    fake_oai_client.chat.completions.create.return_value = SimpleNamespace(choices=[])
    monkeypatch.setattr(p_oai, "_ensure_openai", lambda: fake_oai_client)
    with pytest.raises(LLMEmptyResponseError):
        p_oai._openai_generate("hi")
