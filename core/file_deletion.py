"""
core/file_deletion.py — Qt'den bağımsız dosya silme planlama ve geri dönüşüm kutusu yardımcıları.
"""

from __future__ import annotations

import os
from collections.abc import Iterable

from core.localization import tr_log
from logger import app_logger

_INVALID_ORIG_NAMES = ("", "Orijinali Yok", "N/A")
_INVALID_TRANS_NAMES = ("", "Yok")


def is_merged_entry(entry: dict) -> bool:
    """Kaydın birleştirilmiş/tamamlanmış dosya olup olmadığını döndürür."""
    if not entry:
        return False
    if entry.get("translation_status") == "Birleştirildi":
        return True
    sort_key = str(entry.get("sort_key") or "")
    return sort_key.startswith("merged_")


def has_original_file(entry: dict) -> bool:
    """Kaydın geçerli bir orijinal dosya bilgisi içerip içermediğini döndürür."""
    if not entry or is_merged_entry(entry):
        return False
    orig_name = str(entry.get("original_file_name") or "").strip()
    orig_path = str(entry.get("original_file_path") or "").strip()
    return bool(orig_path and orig_name not in _INVALID_ORIG_NAMES)


def has_translated_file(entry: dict) -> bool:
    """Kaydın geçerli bir çevrilmiş/birleştirilmiş dosya bilgisi içerip içermediğini döndürür."""
    if not entry:
        return False
    trans_name = str(entry.get("translated_file_name") or "").strip()
    trans_path = str(entry.get("translated_file_path") or "").strip()
    return bool(trans_path and trans_name not in _INVALID_TRANS_NAMES)


def plan_deletion(entries: Iterable[dict], mode: str = "both") -> list[str]:
    """
    Verilen FileListManager/DB kayıtları ve silme moduna göre silinecek dosya
    yollarının tekrarsız listesini döndürür.

    Args:
        entries: FileListManager veya DatabaseManager kayıt sözlükleri.
        mode: 'original', 'translated', 'both' veya 'completed'.

    Returns:
        Silinecek dosya yolları listesi.
    """
    target_mode = (mode or "both").lower()
    planned: list[str] = []
    seen: set[str] = set()

    def _add(path: str):
        p = (path or "").strip()
        if p and p not in seen:
            seen.add(p)
            planned.append(p)

    for entry in entries or []:
        if not isinstance(entry, dict):
            continue
        merged = is_merged_entry(entry)
        has_orig = has_original_file(entry)
        has_trans = has_translated_file(entry)

        if target_mode == "completed" or (merged and target_mode in ("translated", "both", "completed")):
            if has_trans:
                _add(entry.get("translated_file_path", ""))
        elif target_mode == "original":
            if has_orig:
                _add(entry.get("original_file_path", ""))
        elif target_mode == "translated":
            if has_trans:
                _add(entry.get("translated_file_path", ""))
        else:  # both
            if has_orig:
                _add(entry.get("original_file_path", ""))
            if has_trans:
                _add(entry.get("translated_file_path", ""))

    return planned


def format_deletion_preview(paths: list[str], max_names: int = 5) -> tuple[int, str]:
    """Onay penceresi için dosya sayısı ve ilk birkaç dosya adını biçimlendirir."""
    count = len(paths)
    names = [os.path.basename(p) for p in paths[:max_names]]
    preview = "\n".join(f"• {n}" for n in names)
    if count > max_names:
        preview += f"\n• ... (+{count - max_names})"
    return count, preview


def move_to_trash(paths: list[str]) -> tuple[list[str], list[tuple[str, Exception]]]:
    """
    Verilen dosya veya klasör yollarını `send2trash` ile geri dönüşüm kutusuna gönderir.
    Var olmayan yollar atlanır.

    Returns:
        (trashed_paths, failed_items)
    """
    existing = [p for p in paths if p and os.path.exists(p)]
    trashed: list[str] = []
    failed: list[tuple[str, Exception]] = []

    try:
        from send2trash import send2trash
    except ImportError as exc:
        app_logger.warning(tr_log("core.file_deletion", 1, f"send2trash modülü bulunamadı: {exc}"))
        return [], [(p, exc) for p in existing]

    for path in existing:
        try:
            send2trash(path)
            trashed.append(path)
        except Exception as exc:
            app_logger.warning(tr_log("core.file_deletion", 2, f"Geri dönüşüm kutusuna gönderilemedi ({os.path.basename(path)}): {exc}"))
            failed.append((path, exc))

    return trashed, failed


def delete_project_safe(
    project_name: str,
    project_path: str,
    confirm_permanent=None,
    base_dir: str | None = None,
) -> tuple[bool, str, str]:
    """
    Proje klasörünü güvenli biçimde siler ve yalnızca klasör kaldırıldıktan
    SONRA projeye ait keyring kayıtlarını (`delete_project_secrets`) temizler.

    - Önce `move_to_trash([project_path])` denenir.
    - Çöpe gönderme başarısızsa yalnızca `confirm_permanent(project_name, project_path, exc)`
      True döndürürse `shutil.rmtree(project_path)` çağrılır.
    - Kullanıcı iptal ederse veya silme başarısız olursa keyring kayıtlarına dokunulmaz.

    Returns:
        (success, status, error_message)
        status: 'trashed' | 'permanent' | 'cancelled' | 'failed'
    """
    import shutil

    from core.secret_store import delete_project_secrets

    if not project_path or not os.path.exists(project_path):
        delete_project_secrets(project_name, base_dir=base_dir)
        return True, "trashed", ""

    trashed, failed = move_to_trash([project_path])
    if trashed and not failed:
        delete_project_secrets(project_name, base_dir=base_dir)
        return True, "trashed", ""

    exc = failed[0][1] if failed else RuntimeError("send2trash başarısız oldu")
    if confirm_permanent is None or not confirm_permanent(project_name, project_path, exc):
        return False, "cancelled", ""

    try:
        shutil.rmtree(project_path)
    except Exception as rm_exc:
        return False, "failed", str(rm_exc)

    delete_project_secrets(project_name, base_dir=base_dir)
    return True, "permanent", ""
