"""
tests/test_rotate_key_concurrency.py — Çok iş parçacıklı generate + rotate_key
yarış durumu ve use_key_rotation=False davranış testleri.
"""

import concurrent.futures
import threading
import time
from types import SimpleNamespace

from core import llm_provider
from core.llm_provider import LLMProvider


def test_rotate_key_disabled_does_not_rotate_or_advance_index(monkeypatch):
    monkeypatch.setattr(llm_provider, "load_api_keys", lambda _ep: ["K1", "K2", "K3"])

    ep = {
        "id": "ep_no_rot",
        "name": "NoRot",
        "type": "gemini",
        "model_id": "gemini-2.5-flash",
        "use_key_rotation": False,
    }
    provider = LLMProvider(endpoint=ep)
    assert provider._gemini_client is None
    assert provider._gemini_initialized is False

    assert provider._get_api_key() == "K1"
    assert provider._key_pool._index == 0

    assert provider.rotate_key() is False
    assert provider._tried_key_count == 1
    assert provider._key_pool._index == 0
    assert provider._get_api_key() == "K1"


def test_concurrent_generate_and_rotate_key_no_attribute_error(monkeypatch):
    monkeypatch.setattr(llm_provider, "load_api_keys", lambda _ep: [f"K{i}" for i in range(1, 21)])

    ep = {
        "id": "ep_conc",
        "name": "Concurrent",
        "type": "gemini",
        "model_id": "gemini-2.5-flash",
        "use_key_rotation": True,
    }
    provider = LLMProvider(endpoint=ep)

    def _fake_client_factory():
        key = provider._get_api_key()

        class _Models:
            def generate_content(self, model, contents):
                time.sleep(0.005)
                return SimpleNamespace(text=f"ok:{key}", prompt_feedback=None)

        return SimpleNamespace(models=_Models())

    monkeypatch.setattr(provider, "_create_gemini_client", _fake_client_factory)

    errors = []
    lock = threading.Lock()

    def _run_generate():
        try:
            for _ in range(15):
                out = provider.generate("hello")
                assert out.startswith("ok:K")
        except Exception as exc:
            with lock:
                errors.append(exc)

    def _run_rotate():
        try:
            for _ in range(15):
                provider.rotate_key()
                time.sleep(0.002)
        except Exception as exc:
            with lock:
                errors.append(exc)

    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        futs = [pool.submit(_run_generate) for _ in range(4)] + [pool.submit(_run_rotate) for _ in range(2)]
        for f in futs:
            f.result()

    assert errors == [], f"Eşzamanlı hatalar oluştu: {errors}"
    assert provider._gemini_initialized is True
    assert provider._gemini_client is not None
