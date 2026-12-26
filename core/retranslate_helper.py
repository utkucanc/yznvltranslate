"""
core/retranslate_helper.py — Tekrar çeviri hazırlığı ve sağlayıcı doğrulama yardımcıları.
PySide6'dan bağımsızdır.
"""

from __future__ import annotations

import configparser
import os

from core.path_resolver import get_subfolder_path
from core.secret_store import resolve_project_api_key


def prepare_retranslation(project_path: str) -> tuple[str, str, str, str | None]:
    """
    Projenin config.ini dosyasından tekrar çeviri için gerekli bilgileri okur.

    Returns:
        (provider_kind, startpromt, api_key, endpoint_id)
    """
    config_dir = get_subfolder_path(project_path, "config")
    config_path = os.path.join(config_dir, "config.ini")
    config = configparser.ConfigParser()
    if os.path.exists(config_path):
        with open(config_path, "r", encoding="utf-8") as f:
            config.read_file(f)

    provider_kind = (config.get("API", "translation_provider", fallback="llm") or "llm").strip().lower()
    startpromt = config.get("Startpromt", "startpromt", fallback="")
    raw_ep = config.get("MCP", "endpoint_id", fallback=None)
    endpoint_id = raw_ep.strip() if raw_ep and raw_ep.strip() else None
    api_key = resolve_project_api_key(config, os.path.basename(project_path), provider=provider_kind) or ""
    return provider_kind, startpromt, api_key, endpoint_id


def check_retranslation_ready(
    provider_kind: str,
    api_key: str,
    endpoint_id: str | None,
) -> tuple[bool, str | None]:
    """
    Tekrar çevirinin başlayıp başlayamayacağını normal çeviriyle aynı kapıyla kontrol eder.

    Returns:
        (ok, reason)
        reason: None | "unsupported_provider" | "missing_credentials"
    """
    kind = (provider_kind or "llm").strip().lower()
    if kind != "llm":
        return False, "unsupported_provider"
    if not (api_key or "").strip() and not (endpoint_id or "").strip():
        return False, "missing_credentials"
    return True, None
