"""
core/llm_errors.py — İstisna türüne dayalı LLM / çeviri hata sınıflandırması.

Metin içinde alt dize araması ('500' in msg gibi) yerine SDK istisna sınıfları ve
sayısal HTTP/API durum kodları üzerinden sınıflandırma yapar.
"""

from __future__ import annotations

from typing import Optional

ERROR_GECICI_LIMIT = "GEÇİCİ_LIMIT"
ERROR_GUNLUK_KOTA = "GÜNLÜK_KOTA"
ERROR_KIMLIK = "KIMLIK"
ERROR_SUNUCU = "SUNUCU"
ERROR_ZAMAN_ASIMI = "ZAMAN_AŞIMI"
ERROR_ICERIK_RED = "İÇERİK_RED"
ERROR_DIGER = "DİĞER"


class ContentBlockedError(Exception):
    """Sağlayıcı güvenlik/içerik filtresi nedeniyle yanıtı engellediğinde fırlatılır."""


class DailyQuotaError(RuntimeError):
    """Günlük/aylık kota tükendiğinde (ör. DeepL 456, OpenAI insufficient_quota) fırlatılır."""


class LLMEmptyResponseError(Exception):
    """LLM sağlayıcısı boş veya geçersiz yanıt döndürdüğünde fırlatılır."""


def _is_daily_quota_details(exc: Exception) -> bool:
    """Yapısal hata alanlarından günlük/faturalama kotası olup olmadığını kontrol eder."""
    code_attr = getattr(exc, "code", None)
    if isinstance(code_attr, str) and code_attr.lower() in (
        "insufficient_quota",
        "billing_hard_limit_reached",
        "quota_exceeded",
    ):
        return True

    details = getattr(exc, "details", None) or getattr(exc, "body", None)
    if isinstance(details, dict):
        err_obj = details.get("error", details) if isinstance(details.get("error", details), dict) else details
        err_code = str(err_obj.get("code", "") or "").lower()
        err_type = str(err_obj.get("type", "") or "").lower()
        err_msg = str(err_obj.get("message", "") or "").lower()
        if err_code in ("insufficient_quota", "billing_hard_limit_reached"):
            return True
        if err_type == "insufficient_quota":
            return True
        if any(tok in err_msg for tok in ("perday", "per_day", "daily", "insufficient_quota", "exceeded your current quota")):
            return True

    return False


def _get_status_code(exc: Exception) -> Optional[int]:
    """SDK istisnalarından sayısal HTTP/API durum kodunu çıkarır."""
    for attr in ("status_code", "code"):
        val = getattr(exc, attr, None)
        if isinstance(val, int):
            return val
    resp = getattr(exc, "response", None)
    if resp is not None:
        sc = getattr(resp, "status_code", None)
        if isinstance(sc, int):
            return sc
    return None


def extract_retry_after(exc: Exception, max_wait: float = 60.0) -> Optional[float]:
    """İstisna veya HTTP yanıt başlıklarından Retry-After süresini (saniye) okur."""
    direct = getattr(exc, "retry_after", None)
    if isinstance(direct, (int, float)) and direct > 0:
        return min(float(direct), max_wait)

    resp = getattr(exc, "response", None)
    headers = getattr(resp, "headers", None) if resp is not None else None
    if headers:
        raw = headers.get("Retry-After") or headers.get("retry-after")
        if raw is not None:
            try:
                val = float(str(raw).strip())
                if val > 0:
                    return min(val, max_wait)
            except ValueError:
                pass
    return None


def classify_llm_error(exc: Exception) -> str:
    """
    Verilen istisnayı 7 standart sınıftan birine ayırır:
    GEÇİCİ_LIMIT, GÜNLÜK_KOTA, KIMLIK, SUNUCU, ZAMAN_AŞIMI, İÇERİK_RED, DİĞER.
    """
    if isinstance(exc, ContentBlockedError):
        return ERROR_ICERIK_RED
    if isinstance(exc, DailyQuotaError):
        return ERROR_GUNLUK_KOTA
    if isinstance(exc, TimeoutError):
        return ERROR_ZAMAN_ASIMI

    # OpenAI SDK istisnaları (kuruluysa)
    try:
        import openai
        if isinstance(exc, openai.APITimeoutError):
            return ERROR_ZAMAN_ASIMI
        if isinstance(exc, (openai.AuthenticationError, openai.PermissionDeniedError)):
            return ERROR_KIMLIK
        if isinstance(exc, openai.RateLimitError):
            return ERROR_GUNLUK_KOTA if _is_daily_quota_details(exc) else ERROR_GECICI_LIMIT
        if isinstance(exc, openai.InternalServerError):
            return ERROR_SUNUCU
    except ImportError:
        pass

    # google-genai SDK istisnaları (kuruluysa)
    try:
        from google.genai import errors as genai_errors
        if isinstance(exc, genai_errors.ServerError):
            return ERROR_SUNUCU
        if isinstance(exc, genai_errors.APIError):
            code = getattr(exc, "code", None)
            if code == 429:
                return ERROR_GUNLUK_KOTA if _is_daily_quota_details(exc) else ERROR_GECICI_LIMIT
            if code in (401, 403):
                return ERROR_KIMLIK
            if isinstance(code, int) and 500 <= code < 600:
                return ERROR_SUNUCU
    except ImportError:
        pass

    # Genel HTTP durum kodu taşıyan istisnalar (ör. testlerdeki sahte SDK hataları)
    status_code = _get_status_code(exc)
    if status_code == 429:
        return ERROR_GUNLUK_KOTA if _is_daily_quota_details(exc) else ERROR_GECICI_LIMIT
    if status_code == 456:
        return ERROR_GUNLUK_KOTA
    if status_code in (401, 403):
        return ERROR_KIMLIK
    if status_code is not None and 500 <= status_code < 600:
        return ERROR_SUNUCU

    return ERROR_DIGER
