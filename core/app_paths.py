"""
core/app_paths.py — Uygulama veri ve kaynak yollarını çözen merkezi modül.

ÖNEMLİ: Bu modül yalnızca Python standart kütüphanesini kullanır ve
hiçbir `core/` veya `ui/` modülünü içe aktarmaz (logger.py'den önce
güvenle yüklenebilmesi için).
"""

from datetime import datetime, timezone
import os
import shutil
import sys

APP_FOLDER_NAME = "NovelCeviriAraci"
PORTABLE_FLAG_NAME = "portable.flag"
MIGRATION_MARKER_NAME = "migrated_from.txt"


def is_frozen() -> bool:
    """Uygulamanın cx_Freeze vb. ile dondurulmuş (exe) modda çalışıp çalışmadığını döndürür."""
    return bool(getattr(sys, "frozen", False))


def get_exe_dir() -> str:
    """Dondurulmuş modda çalıştırılabilir dosya klasörünü, kaynak modda çalışma dizinini döndürür."""
    if is_frozen():
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.getcwd()


def get_data_root() -> str:
    """
    Yazılabilir uygulama veri kök klasörünü döndürür.

    Öncelik sırası:
      1. `NCA_DATA_DIR` ortam değişkeni
      2. Exe/proje kökü yanında `portable.flag` dosyası varsa o klasör
      3. Dondurulmuş mod (sys.frozen) ve Windows ise `%LOCALAPPDATA%\\NovelCeviriAraci`
      4. Kaynak koddan çalışma: `os.getcwd()`
    """
    env_dir = os.environ.get("NCA_DATA_DIR", "").strip()
    if env_dir:
        return os.path.abspath(env_dir)

    app_dir = get_exe_dir()
    if os.path.exists(os.path.join(app_dir, PORTABLE_FLAG_NAME)):
        return app_dir

    if is_frozen() and sys.platform == "win32":
        local_app_data = os.environ.get("LOCALAPPDATA", "").strip()
        if not local_app_data:
            local_app_data = os.path.join(os.path.expanduser("~"), "AppData", "Local")
        return os.path.join(local_app_data, APP_FOLDER_NAME)

    return os.getcwd()


def get_appconfigs_dir() -> str:
    """Yazılabilir `AppConfigs` klasörünün yolunu döndürür."""
    return os.path.join(get_data_root(), "AppConfigs")


def get_appconfigs_file(*parts: str) -> str:
    """`AppConfigs` altındaki bir dosya veya alt klasörün yolunu döndürür."""
    return os.path.join(get_appconfigs_dir(), *parts)


def get_projects_root() -> str:
    """Yeni yapıdaki `Project` klasörünün yolunu döndürür."""
    return os.path.join(get_data_root(), "Project")


def get_log_path() -> str:
    """Merkezi `app.log` dosyasının tam yolunu döndürür."""
    return os.path.join(get_appconfigs_dir(), "app.log")


def get_resource_path(*parts: str) -> str:
    """
    Salt-okunur veya özelleştirilebilir kaynakların yolunu çözer.

    Önce yazılabilir veri klasörüne (`get_data_root()`) bakar; orada yoksa
    exe/kaynak klasörüne (`get_exe_dir()`) düşer.
    """
    data_candidate = os.path.join(get_data_root(), *parts)
    if os.path.exists(data_candidate):
        return data_candidate

    exe_candidate = os.path.join(get_exe_dir(), *parts)
    if os.path.exists(exe_candidate):
        return exe_candidate

    return data_candidate


def _target_has_existing_user_data(target_dir: str) -> bool:
    """Hedef veri klasöründe (yalnızca app.log dışında) kullanıcı verisi olup olmadığını kontrol eder."""
    project_dir = os.path.join(target_dir, "Project")
    if os.path.isdir(project_dir):
        try:
            if os.listdir(project_dir):
                return True
        except OSError:
            return True

    appconfigs_dir = os.path.join(target_dir, "AppConfigs")
    if os.path.isdir(appconfigs_dir):
        user_markers = ("app_settings.json", "MCP_Endpoints.json", "APIKeys", "GVersion.ini")
        for marker in user_markers:
            if os.path.exists(os.path.join(appconfigs_dir, marker)):
                return True
    return False


def needs_frozen_data_migration() -> tuple[bool, str, str]:
    """
    Dondurulmuş sürümde eski (exe yanı) veri klasöründen yeni veri klasörüne
    tek seferlik kopyalama gerekip gerekmediğini döndürür: `(gerekli_mi, kaynak, hedef)`.
    """
    source_dir = get_exe_dir()
    target_dir = get_data_root()

    if not is_frozen():
        return False, source_dir, target_dir

    if os.path.normcase(os.path.abspath(source_dir)) == os.path.normcase(os.path.abspath(target_dir)):
        return False, source_dir, target_dir

    if os.path.exists(os.path.join(target_dir, MIGRATION_MARKER_NAME)):
        return False, source_dir, target_dir

    has_legacy_source = (
        os.path.isdir(os.path.join(source_dir, "AppConfigs"))
        or os.path.isdir(os.path.join(source_dir, "Project"))
    )
    if not has_legacy_source:
        return False, source_dir, target_dir

    if _target_has_existing_user_data(target_dir):
        return False, source_dir, target_dir

    return True, source_dir, target_dir


def copy_legacy_data_to_data_root(source_dir: str, target_dir: str) -> dict:
    """
    Eski konumdaki `AppConfigs` ve `Project` klasörlerini silmeden/taşımadan
    yeni veri klasörüne kopyalar ve `migrated_from.txt` işaretçisini yazar.
    """
    os.makedirs(target_dir, exist_ok=True)
    copied = []

    def _ignore_logs(_dir: str, names: list[str]) -> list[str]:
        return [n for n in names if n == "app.log" or n.startswith("app.log.")]

    for folder_name in ("AppConfigs", "Project"):
        src_folder = os.path.join(source_dir, folder_name)
        if os.path.isdir(src_folder):
            dst_folder = os.path.join(target_dir, folder_name)
            ignore_fn = _ignore_logs if folder_name == "AppConfigs" else None
            shutil.copytree(src_folder, dst_folder, dirs_exist_ok=True, ignore=ignore_fn)
            copied.append(folder_name)

    marker_path = os.path.join(target_dir, MIGRATION_MARKER_NAME)
    timestamp = datetime.now(timezone.utc).isoformat()
    with open(marker_path, "w", encoding="utf-8") as f:
        f.write(f"source={source_dir}\ntimestamp={timestamp}\ncopied={','.join(copied)}\n")

    return {"copied": copied, "marker_path": marker_path}
