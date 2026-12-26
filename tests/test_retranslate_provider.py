"""
tests/test_retranslate_provider.py — Tekrar Çevir sağlayıcı seçimi,
create_provider_from_config(strict=...) ve prepare_retranslation testleri.
PySide6 gerektirmez; geçici dizinler kullanır.
"""

import configparser
import json
import logging

import pytest

from core import llm_provider
from core.retranslate_helper import check_retranslation_ready, prepare_retranslation


def _write_project_config(tmp_path, api_section=None, mcp_section=None, startpromt="Translate:"):
    cfg_dir = tmp_path / "config"
    cfg_dir.mkdir(parents=True, exist_ok=True)
    cfg = configparser.ConfigParser()
    if api_section:
        cfg["API"] = api_section
    if mcp_section:
        cfg["MCP"] = mcp_section
    cfg["Startpromt"] = {"startpromt": startpromt}
    with open(cfg_dir / "config.ini", "w", encoding="utf-8") as f:
        cfg.write(f)


def _setup_fake_endpoints(monkeypatch, tmp_path, endpoints, active_id=None, keys_by_id=None):
    ep_file = tmp_path / "MCP_Endpoints.json"
    ep_file.write_text(
        json.dumps({"active_endpoint_id": active_id or "", "endpoints": endpoints}),
        encoding="utf-8",
    )
    monkeypatch.setattr(llm_provider, "MCP_ENDPOINTS_FILE", str(ep_file))
    keys_map = keys_by_id or {}
    monkeypatch.setattr(llm_provider, "load_api_keys", lambda ep_id: list(keys_map.get(ep_id, [])))


def test_valid_project_mcp_endpoint_is_selected(monkeypatch, tmp_path, caplog):
    _setup_fake_endpoints(
        monkeypatch,
        tmp_path,
        endpoints=[
            {"id": "global_ep", "name": "Global", "type": "gemini", "model_id": "gemini-2.5-flash"},
            {"id": "custom_mcp", "name": "Custom", "type": "openai_compatible", "model_id": "gpt-4o", "base_url": "https://example.com/v1"},
        ],
        active_id="global_ep",
        keys_by_id={"custom_mcp": ["FAKE_MCP_KEY_XYZ"], "global_ep": ["FAKE_GLOBAL_KEY"]},
    )
    _write_project_config(tmp_path, api_section={"translation_provider": "llm"}, mcp_section={"endpoint_id": "custom_mcp"})

    with caplog.at_level(logging.INFO):
        provider = llm_provider.create_provider_from_config(str(tmp_path), strict=True)

    assert provider.ep_id == "custom_mcp"
    assert provider.ep_type == "openai_compatible"
    log_text = caplog.text
    assert "custom_mcp" in log_text
    assert "openai_compatible" in log_text
    assert "FAKE_MCP_KEY_XYZ" not in log_text


def test_missing_mcp_endpoint_strict_raises_without_fallback(monkeypatch, tmp_path):
    _setup_fake_endpoints(
        monkeypatch,
        tmp_path,
        endpoints=[
            {"id": "global_ep", "name": "Global", "type": "gemini", "model_id": "gemini-2.5-flash"},
        ],
        active_id="global_ep",
        keys_by_id={"global_ep": ["FAKE_GLOBAL_KEY"]},
    )
    _write_project_config(
        tmp_path,
        api_section={"translation_provider": "llm", "gemini_api_key": "FAKE_LEGACY_KEY"},
        mcp_section={"endpoint_id": "missing_ep"},
    )

    with pytest.raises(ValueError, match="missing_ep"):
        llm_provider.create_provider_from_config(str(tmp_path), fallback_api_key="FAKE_LEGACY_KEY", strict=True)


def test_missing_mcp_endpoint_non_strict_keeps_fallback_behavior(monkeypatch, tmp_path):
    _setup_fake_endpoints(
        monkeypatch,
        tmp_path,
        endpoints=[],
        active_id="",
        keys_by_id={},
    )
    _write_project_config(
        tmp_path,
        api_section={"translation_provider": "llm"},
        mcp_section={"endpoint_id": "missing_ep"},
    )

    provider = llm_provider.create_provider_from_config(str(tmp_path), fallback_api_key="FAKE_LEGACY_KEY", strict=False)
    assert provider.ep_id == "legacy_gemini"


def test_prepare_and_gate_mcp_only_and_missing_and_classic(tmp_path):
    # (d) Yalnızca MCP, Gemini anahtarı yok -> kapı geçilir
    p1 = tmp_path / "mcp_only"
    _write_project_config(p1, api_section={"translation_provider": "llm"}, mcp_section={"endpoint_id": "custom_mcp"})
    kind, prompt, key, ep_id = prepare_retranslation(str(p1))
    assert (kind, prompt, key, ep_id) == ("llm", "Translate:", "", "custom_mcp")
    assert check_retranslation_ready(kind, key, ep_id) == (True, None)

    # (e) Hiçbiri yok -> uyarı
    p2 = tmp_path / "empty_proj"
    _write_project_config(p2, api_section={"translation_provider": "llm"})
    kind2, _, key2, ep2 = prepare_retranslation(str(p2))
    assert check_retranslation_ready(kind2, key2, ep2) == (False, "missing_credentials")

    # (f) Klasik sağlayıcı -> açık uyarı
    p3 = tmp_path / "deepl_proj"
    _write_project_config(p3, api_section={"translation_provider": "deepl", "deepl_api": "FAKE_DEEPL"})
    kind3, _, key3, ep3 = prepare_retranslation(str(p3))
    assert kind3 == "deepl"
    assert check_retranslation_ready(kind3, key3, ep3) == (False, "unsupported_provider")
