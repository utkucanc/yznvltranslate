"""
core/translation_error_utils.py — Hatalı çeviri işaretçisi tespiti, filtreleme ve
eski projeler için yeniden çeviri kuyruğuna alma yardımcıları. Qt'den bağımsızdır.
"""

from __future__ import annotations

import json
import os

from core.localization import tr_log
from core.path_resolver import get_subfolder_path
from logger import app_logger

ERROR_MARKER_PREFIX = "Çeviri hatası"


def is_error_marker_file(file_path: str) -> bool:
    """Dosyanın 'Çeviri hatası' işaretçisiyle başlayıp başlamadığını döndürür."""
    if not file_path or not os.path.isfile(file_path):
        return False
    try:
        with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
            head = f.read(128).lstrip()
        return head.startswith(ERROR_MARKER_PREFIX)
    except Exception:
        return False


def load_translation_errors_checked(folder: str) -> tuple[dict, bool]:
    """
    Belirtilen klasördeki `translation_errors.json` dosyasını okur.
    Döndürür: `(errors_dict, ok)`
      - Dosya yoksa: `({}, True)`
      - Dosya var ve geçerli JSON dict ise: `(data, True)`
      - Dosya var ama bozuk/okunamıyorsa: `({}, False)` ve uyarı loglanır.
    """
    if not folder:
        return {}, True
    err_path = os.path.join(folder, "translation_errors.json")
    if not os.path.isfile(err_path):
        return {}, True
    try:
        with open(err_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            app_logger.warning(tr_log("core.translation_error_utils", 3, "translation_errors.json geçerli bir sözlük değil."))
            return {}, False
        return data, True
    except Exception as exc:
        app_logger.warning(tr_log("core.translation_error_utils", 4, f"translation_errors.json okunamadı ({type(exc).__name__}): {exc}"))
        return {}, False


def load_translation_errors(folder: str) -> dict:
    """Belirtilen klasördeki `translation_errors.json` dosyasını güvenli biçimde okur."""
    data, _ = load_translation_errors_checked(folder)
    return data


def should_proceed_with_errors_file(translate_dir: str, confirm_cb=None) -> bool:
    """
    Birleştirme/EPUB öncesinde `translation_errors.json` okunabilirliğini kontrol eder.
    Dosya yoksa veya geçerliyse True; bozuk/okunamazsa `confirm_cb()` sonucunu döndürür.
    """
    _, ok = load_translation_errors_checked(translate_dir)
    if ok:
        return True
    if confirm_cb is None:
        return False
    return bool(confirm_cb())


def filter_valid_translated_files(file_paths: list[str]) -> tuple[list[str], int]:
    """
    İşaretçi içerikli veya `translation_errors.json` içinde yer alan dosyaları
    atlar; `(gecerli_yollar, atlanan_sayisi)` döndürür.
    """
    valid: list[str] = []
    skipped = 0
    errors_cache: dict[str, dict] = {}

    for path in file_paths or []:
        folder = os.path.dirname(path)
        if folder not in errors_cache:
            errors_cache[folder] = load_translation_errors(folder)
        errors_map = errors_cache[folder]

        base = os.path.basename(path)
        orig_name = base[len("translated_"):] if base.startswith("translated_") else base

        if orig_name in errors_map or base in errors_map or is_error_marker_file(path):
            skipped += 1
            continue
        valid.append(path)

    return valid, skipped


def find_legacy_error_marker_files(project_path: str) -> list[str]:
    """Projenin translate klasöründeki 'Çeviri hatası' işaretçili translated_* dosyalarını bulur."""
    translate_dir = get_subfolder_path(project_path, "translate")
    if not os.path.isdir(translate_dir):
        return []

    found: list[str] = []
    for fname in sorted(os.listdir(translate_dir)):
        if fname.startswith("translated_") and fname.endswith(".txt"):
            fpath = os.path.join(translate_dir, fname)
            if is_error_marker_file(fpath):
                found.append(fpath)
    return found


def requeue_error_marker_files(project_path: str, marker_paths: list[str]) -> int:
    """
    Kullanıcı onayından sonra işaretçili dosyaları geri dönüşüm kutusuna/diskten
    kaldırıp DB durumunu 'Çevrilmedi' yaparak yeniden çeviri kuyruğuna alır.
    """
    if not marker_paths:
        return 0

    from core.database_manager import DatabaseManager
    from core.file_deletion import move_to_trash

    translate_dir = get_subfolder_path(project_path, "translate")
    errors_path = os.path.join(translate_dir, "translation_errors.json")

    trashed, failed = move_to_trash(marker_paths)
    for failed_path, _ in failed:
        try:
            if os.path.exists(failed_path):
                os.remove(failed_path)
                trashed.append(failed_path)
        except Exception as exc:
            app_logger.warning(tr_log("core.translation_error_utils", 1, f"İşaretçi dosya kaldırılamadı ({failed_path}): {exc}"))

    db_mgr = DatabaseManager(project_path)
    db_entries = {e.get("translated_file_name"): e for e in (db_mgr.get_all_files() if db_mgr.db_exists() else [])}

    new_error_entries: dict[str, str] = {}
    requeued = 0
    for path in trashed:
        base = os.path.basename(path)
        orig_name = base[len("translated_"):] if base.startswith("translated_") else base
        new_error_entries[orig_name] = "Eski hata işaretçisi temizlendi; yeniden çevrilecek."

        entry = db_entries.get(base)
        if entry:
            updated = dict(entry)
            updated["translated_file_name"] = ""
            updated["translated_file_path"] = ""
            updated["translation_status"] = "Çevrilmedi"
            updated["is_translated"] = False
            updated["display_status"] = "İndirildi"
            db_mgr.upsert_single_file(updated)
        requeued += 1

    # Yazmadan hemen önce dosyayı yeniden oku (çalışan worker ile yarış riskini azaltmak için)
    try:
        latest_errors = load_translation_errors(translate_dir)
        for orig_name, reason in new_error_entries.items():
            if orig_name not in latest_errors:
                latest_errors[orig_name] = reason
        os.makedirs(translate_dir, exist_ok=True)
        from core.utils import atomic_write_json
        atomic_write_json(errors_path, latest_errors, indent=4, ensure_ascii=False)
    except Exception as exc:
        app_logger.warning(tr_log("core.translation_error_utils", 2, f"translation_errors.json güncellenemedi: {exc}"))

    return requeued
