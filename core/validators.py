"""
core/validators.py — Proje adı doğrulama ve MCP endpoint kimliği temizleme yardımcıları.

Qt'den bağımsızdır. Mevcut projelerin açılmasını engellemez; yalnızca yeni proje
oluşturma ve MCP endpoint kimliği / dosya adı üretiminde kullanılır.
"""

from __future__ import annotations

import re

from core.localization import tr

MAX_PROJECT_NAME_LENGTH = 64
MAX_ENDPOINT_ID_LENGTH = 64

_WINDOWS_RESERVED_NAMES = frozenset(
    {"CON", "PRN", "AUX", "NUL"}
    | {f"COM{i}" for i in range(1, 10)}
    | {f"LPT{i}" for i in range(1, 10)}
)


def validate_project_name(name: str) -> tuple[bool, str]:
    """
    Yeni proje adını doğrular ve `(ok, neden)` döndürür.

    Kurallar:
      - Boş veya yalnızca boşluk olamaz.
      - En fazla 64 karakter olabilir.
      - Yol ayırıcıları (`/`, `\\`) ve `..` içeremez.
      - Sonda nokta (`.`) veya boşluk (` `) bulunamaz.
      - Windows ayrılmış adları (CON, PRN, AUX, NUL, COM1-9, LPT1-9) kullanılamaz.
      - Yalnızca yazdırılabilir Unicode harf, rakam, boşluk, `-` ve `_` içerebilir.
    """
    if not isinstance(name, str) or not name.strip():
        return False, tr("validators.empty_name", "Proje adı boş bırakılamaz.")

    if len(name) > MAX_PROJECT_NAME_LENGTH:
        return False, tr(
            "validators.too_long",
            "Proje adı en fazla {limit} karakter olabilir.",
        ).format(limit=MAX_PROJECT_NAME_LENGTH)

    if "/" in name or "\\" in name or ".." in name:
        return False, tr(
            "validators.path_traversal",
            "Proje adı yol ayırıcı (/, \\) veya '..' içeremez.",
        )

    if name.endswith(".") or name.endswith(" "):
        return False, tr(
            "validators.trailing_dot_space",
            "Proje adı nokta veya boşluk ile bitemez.",
        )

    base_upper = name.strip().split(".")[0].upper()
    if base_upper in _WINDOWS_RESERVED_NAMES:
        return False, tr(
            "validators.reserved_name",
            "'{name}' Windows tarafından ayrılmış bir sistem adıdır.",
        ).format(name=name.strip())

    for ch in name:
        if not (ch.isprintable() and (ch.isalpha() or ch.isdigit() or ch in (" ", "-", "_"))):
            return False, tr(
                "validators.invalid_chars",
                "Proje adı yalnızca harf, rakam, boşluk, '-' ve '_' içerebilir.",
            )

    return True, ""


def slugify_endpoint_id(endpoint_id: str) -> str:
    """
    MCP endpoint kimliğini güvenli bir dosya adı/slug biçimine dönüştürür.
    Geçerli `a-zA-Z0-9_-` karakterlerini korur, diğerlerini `_` yapar,
    yol geçişi ve Windows ayrılmış adlarını engeller.
    """
    if not isinstance(endpoint_id, str):
        return "endpoint"

    cleaned = endpoint_id.strip().replace("..", "_")
    cleaned = re.sub(r"[^0-9A-Za-z_-]+", "_", cleaned)
    cleaned = re.sub(r"_+", "_", cleaned).strip("_- ")

    if not cleaned:
        return "endpoint"

    if cleaned.upper() in _WINDOWS_RESERVED_NAMES:
        cleaned = f"ep_{cleaned}"

    return cleaned[:MAX_ENDPOINT_ID_LENGTH].rstrip("_- ") or "endpoint"
