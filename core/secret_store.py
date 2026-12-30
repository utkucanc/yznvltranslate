"""
core/secret_store.py — Güvenli API anahtarı saklama ve tek seferlik göç katmanı.

API anahtarlarını öncelikle `keyring` (Windows Credential Manager) üzerinden saklar.
`keyring` paketi veya uygun bir arka uç (backend) mevcut değilse açık bir uyarı
loglayarak eski dosya tabanlı yönteme (geriye dönük uyum) düşer.

Hiçbir fonksiyon veya log mesajı gerçek anahtar değerini loglamaz.
"""

from __future__ import annotations

import configparser
import json
import os
import sys

from core.localization import tr_log
from logger import app_logger

SERVICE_NAME = "NovelCeviriAraci"
KEYRING_PLACEHOLDER = "__KEYRING__"

_fallback_warned = False


def is_placeholder(value: str | None) -> bool:
    """Verilen değerin keyring yer tutucusu olup olmadığını döndürür."""
    return bool(value and value.strip() == KEYRING_PLACEHOLDER)


def _get_base_dir(base_dir: str | None = None) -> str:
    if base_dir:
        return base_dir
    from core.app_paths import get_data_root
    return get_data_root()


def _try_init_keyring():
    """
    `keyring` modülünü ve kullanılabilir bir arka ucu döndürür.
    cx_Freeze ile paketlenmiş Windows uygulamalarında entry-point keşfi
    çalışmazsa Windows.WinVaultKeyring() açıkça atanır.
    Kullanılabilir arka uç yoksa None döndürür.
    """
    try:
        import keyring
        from keyring.errors import KeyringError, NoKeyringError
    except ImportError:
        return None

    try:
        kr = keyring.get_keyring()
        kr_module = type(kr).__module__
        if "fail" in kr_module or "null" in kr_module:
            if sys.platform == "win32":
                try:
                    from keyring.backends import Windows
                    win_kr = Windows.WinVaultKeyring()
                    keyring.set_keyring(win_kr)
                    kr = win_kr
                except Exception:
                    return None
            else:
                return None

        # Arka ucun gerçekten çalıştığını doğrula (ör. FailKeyring priority=0 olabilir)
        kr_module = type(kr).__module__
        if "fail" in kr_module or "null" in kr_module:
            return None

        return keyring
    except (NoKeyringError, KeyringError, Exception):
        return None


def is_keyring_available() -> bool:
    """Kullanılabilir bir keyring arka ucu olup olmadığını döndürür."""
    global _fallback_warned
    kr = _try_init_keyring()
    if kr is not None:
        return True

    if not _fallback_warned:
        _fallback_warned = True
        app_logger.warning(
            tr_log(
                "core.secret_store",
                1,
                "keyring arka ucu kullanılamıyor; API anahtarları için eski dosya tabanlı yönteme düşülüyor.",
            )
        )
    return False


def _reset_warning_state_for_tests():
    """Testlerde uyarı durumunu sıfırlamak için yardımcı."""
    global _fallback_warned
    _fallback_warned = False


def _legacy_file_path(name: str, base_dir: str | None = None) -> str | None:
    """
    Bilinen secret adlarını eski düz metin dosya yollarına eşler.
    `apikey:<ad>` -> AppConfigs/APIKeys/<ad>.txt
    `mcp:<id>`    -> AppConfigs/APIKeys/MCP/<id>.txt
    Diğer adlar   -> AppConfigs/APIKeys/_fallback/<safe_name>.txt
    """
    root = _get_base_dir(base_dir)
    if name.startswith("apikey:"):
        key_name = name[len("apikey:"):].strip()
        if not key_name:
            return None
        return os.path.join(root, "AppConfigs", "APIKeys", f"{key_name}.txt")
    if name.startswith("mcp:"):
        ep_id = name[len("mcp:"):].strip()
        if not ep_id:
            return None
        from core.validators import slugify_endpoint_id
        return os.path.join(root, "AppConfigs", "APIKeys", "MCP", f"{slugify_endpoint_id(ep_id)}.txt")

    safe = "".join(c if (c.isalnum() or c in ("-", "_", ".")) else "_" for c in name).strip("_")
    if not safe:
        safe = "secret"
    return os.path.join(root, "AppConfigs", "APIKeys", "_fallback", f"{safe}.txt")


def _read_legacy_secret(name: str, base_dir: str | None = None) -> str | None:
    root = _get_base_dir(base_dir)
    if name in ("free:deepl_keys", "free:yandex_keys"):
        settings_path = os.path.join(root, "AppConfigs", "app_settings.json")
        if os.path.exists(settings_path):
            try:
                with open(settings_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                field = "deepl_keys" if name == "free:deepl_keys" else "yandex_keys"
                legacy_field = "deepl_api_key" if name == "free:deepl_keys" else "yandex_api_key"
                vals = data.get(field) or []
                if isinstance(vals, list):
                    cleaned = [v.strip() for v in vals if isinstance(v, str) and v.strip() and not is_placeholder(v)]
                    if cleaned:
                        return json.dumps(cleaned, ensure_ascii=False)
                single = data.get(legacy_field, "")
                if isinstance(single, str) and single.strip() and not is_placeholder(single):
                    return json.dumps([single.strip()], ensure_ascii=False)
            except Exception as e:
                app_logger.warning(tr_log("core.secret_store", 2, f"Eski ayar dosyası okunamadı ({name}): {e}"))
        return None

    path = _legacy_file_path(name, base_dir=root)
    if not path or not os.path.exists(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as f:
            content = f.read().strip()
        if not content or is_placeholder(content):
            return None
        return content
    except Exception as e:
        app_logger.warning(tr_log("core.secret_store", 3, f"Eski anahtar dosyası okunamadı ({name}): {e}"))
        return None


def _write_legacy_secret(name: str, value: str, base_dir: str | None = None) -> bool:
    root = _get_base_dir(base_dir)
    if name in ("free:deepl_keys", "free:yandex_keys"):
        settings_path = os.path.join(root, "AppConfigs", "app_settings.json")
        try:
            data = {}
            if os.path.exists(settings_path):
                with open(settings_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
            keys = json.loads(value) if value else []
            field = "deepl_keys" if name == "free:deepl_keys" else "yandex_keys"
            legacy_field = "deepl_api_key" if name == "free:deepl_keys" else "yandex_api_key"
            data[field] = keys
            data[legacy_field] = keys[0] if keys else ""
            os.makedirs(os.path.dirname(settings_path), exist_ok=True)
            with open(settings_path, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            return True
        except Exception as e:
            app_logger.error(tr_log("core.secret_store", 4, f"Eski ayar dosyasına yazılamadı ({name}): {e}"))
            return False

    path = _legacy_file_path(name, base_dir=root)
    if not path:
        return False
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(value)
        return True
    except Exception as e:
        app_logger.error(tr_log("core.secret_store", 5, f"Eski anahtar dosyasına yazılamadı ({name}): {e}"))
        return False


def _delete_legacy_secret(name: str, base_dir: str | None = None) -> bool:
    root = _get_base_dir(base_dir)
    if name in ("free:deepl_keys", "free:yandex_keys"):
        return _write_legacy_secret(name, "[]", base_dir=root)

    path = _legacy_file_path(name, base_dir=root)
    if path and os.path.exists(path):
        try:
            os.remove(path)
            return True
        except Exception as e:
            app_logger.warning(tr_log("core.secret_store", 6, f"Eski anahtar dosyası silinemedi ({name}): {e}"))
            return False
    return True


def get_secret(name: str, base_dir: str | None = None) -> str | None:
    """
    Verilen `name` anahtarı için gizli değeri döndürür.
    Önce keyring'e bakar; keyring yoksa eski dosya yöntemine düşer.
    Bulunamazsa None döndürür.
    """
    if not name:
        return None

    if is_keyring_available():
        kr = _try_init_keyring()
        try:
            val = kr.get_password(SERVICE_NAME, name)
            if val is not None and not is_placeholder(val):
                return val
            return None
        except Exception as e:
            app_logger.warning(tr_log("core.secret_store", 7, f"keyring okuma hatası ({name}): {e}"))
            return _read_legacy_secret(name, base_dir=base_dir)

    return _read_legacy_secret(name, base_dir=base_dir)


def set_secret(name: str, value: str, base_dir: str | None = None) -> bool:
    """
    Verilen `name` için gizli değeri saklar.
    Değer boşsa mevcut kaydı siler.
    """
    if not name:
        return False

    cleaned = value.strip() if isinstance(value, str) else ""
    if not cleaned or is_placeholder(cleaned):
        return delete_secret(name, base_dir=base_dir)

    if is_keyring_available():
        kr = _try_init_keyring()
        try:
            kr.set_password(SERVICE_NAME, name, cleaned)
            return True
        except Exception as e:
            app_logger.error(tr_log("core.secret_store", 8, f"keyring yazma hatası ({name}): {e}"))
            return False

    return _write_legacy_secret(name, cleaned, base_dir=base_dir)


def delete_secret(name: str, base_dir: str | None = None) -> bool:
    """Verilen `name` için saklanan gizli değeri siler."""
    if not name:
        return False

    if is_keyring_available():
        kr = _try_init_keyring()
        try:
            kr.delete_password(SERVICE_NAME, name)
        except Exception as e:
            # Kayıt zaten yoksa hata sayma
            if "PasswordDeleteError" not in type(e).__name__ and "not found" not in str(e).lower():
                app_logger.warning(tr_log("core.secret_store", 9, f"keyring silme uyarısı ({name}): {e}"))
        return True

    return _delete_legacy_secret(name, base_dir=base_dir)


def delete_project_secrets(project_name: str, base_dir: str | None = None) -> list[str]:
    """
    Verilen proje adına tam eşleşen keyring/yedek kayıtlarını siler:
      - project:<ad>:gemini
      - project:<ad>:deepl
      - project:<ad>:yandex

    Olmayan kayıtlar hata sayılmaz. Silinen kayıt adlarının listesini döndürür.
    """
    if not project_name or not str(project_name).strip():
        return []

    secret_names = [
        f"project:{project_name}:gemini",
        f"project:{project_name}:deepl",
        f"project:{project_name}:yandex",
    ]
    deleted: list[str] = []
    for name in secret_names:
        existed = get_secret(name, base_dir=base_dir) is not None
        delete_secret(name, base_dir=base_dir)
        if existed:
            deleted.append(name)

    if deleted:
        app_logger.info(
            tr_log(
                "core.secret_store",
                16,
                f"Proje anahtar kayıtları temizlendi ({project_name}): {len(deleted)} kayıt silindi.",
            )
        )
    return deleted


def resolve_project_api_key(
    config: configparser.ConfigParser,
    project_name: str,
    provider: str = "llm",
    base_dir: str | None = None,
) -> str:
    """
    Bir proje için aktif sağlayıcıya göre API anahtarını çözer.
    Öncelik sırası:
      1. Proje özel keyring kaydı (`project:<ad>:<sağlayıcı>`)
      2. LLM için `api_key_name` -> `apikey:<api_key_name>`
      3. Eski config.ini alanı (yer tutucu değilse)
    """
    prov = (provider or "llm").lower()
    if prov == "deepl":
        secret = get_secret(f"project:{project_name}:deepl", base_dir=base_dir)
        if secret:
            return secret
        raw = config.get("API", "deepl_api", fallback="") or config.get("DEEPL", "deepl_api", fallback="")
        return "" if is_placeholder(raw) else raw.strip()

    if prov == "yandex":
        secret = get_secret(f"project:{project_name}:yandex", base_dir=base_dir)
        if secret:
            return secret
        raw = config.get("API", "yandex_api", fallback="") or config.get("YANDEX", "yandex_api", fallback="")
        return "" if is_placeholder(raw) else raw.strip()

    # LLM / Gemini
    secret = get_secret(f"project:{project_name}:gemini", base_dir=base_dir)
    if secret:
        return secret

    key_name = config.get("API", "api_key_name", fallback="").strip()
    if key_name and key_name != "Varsayılan":
        named_secret = get_secret(f"apikey:{key_name}", base_dir=base_dir)
        if named_secret:
            return named_secret

    raw = config.get("API", "gemini_api_key", fallback="")
    return "" if is_placeholder(raw) else raw.strip()


def missing_secret_reason(
    config: configparser.ConfigParser,
    project_name: str,
    provider: str = "llm",
    base_dir: str | None = None,
) -> str | None:
    """
    Proje için API anahtarının neden bulunamadığını belirler:
      - "placeholder_without_secret": `__KEYRING__` yer tutucusu var ancak bu bilgisayarın
        kimlik bilgisi deposunda (keyring) gerçek anahtar bulunamadı.
      - "not_configured": Anahtar hiç tanımlanmamış.
      - None: Anahtar mevcut veya sağlayıcı anahtar gerektirmiyor (ör. google / yerel MCP).
    """
    prov = (provider or "llm").lower()
    if prov == "google":
        return None

    if prov == "deepl":
        if resolve_project_api_key(config, project_name, provider="deepl", base_dir=base_dir):
            return None
        raw = config.get("API", "deepl_api", fallback="") or config.get("DEEPL", "deepl_api", fallback="")
        return "placeholder_without_secret" if is_placeholder(raw) else "not_configured"

    if prov == "yandex":
        if resolve_project_api_key(config, project_name, provider="yandex", base_dir=base_dir):
            return None
        raw = config.get("API", "yandex_api", fallback="") or config.get("YANDEX", "yandex_api", fallback="")
        return "placeholder_without_secret" if is_placeholder(raw) else "not_configured"

    # LLM / Gemini
    if resolve_project_api_key(config, project_name, provider="llm", base_dir=base_dir):
        return None

    root = _get_base_dir(base_dir)
    mcp_endpoint_id = config.get("MCP", "endpoint_id", fallback="").strip()
    if mcp_endpoint_id:
        from core.validators import slugify_endpoint_id
        safe_ep = slugify_endpoint_id(mcp_endpoint_id)
        if get_secret(f"mcp:{safe_ep}", base_dir=base_dir) or get_secret(f"mcp:{mcp_endpoint_id}", base_dir=base_dir):
            return None
        mcp_file = os.path.join(root, "AppConfigs", "APIKeys", "MCP", f"{safe_ep}.txt")
        if os.path.isfile(mcp_file):
            try:
                with open(mcp_file, "r", encoding="utf-8") as f:
                    if is_placeholder(f.read()):
                        return "placeholder_without_secret"
            except Exception as e:
                from logger import app_logger
                app_logger.debug(f'MCP anahtar dosyası okunamadı: {type(e).__name__}')
        # Yerel/anahtarsız endpoint kontrolü (ör. Ollama / LM Studio)
        try:
            from core.llm_provider import get_endpoint_by_id
            ep = get_endpoint_by_id(mcp_endpoint_id)
            if ep:
                base_url = (ep.get("base_url") or "").lower()
                if "localhost" in base_url or "127.0.0.1" in base_url:
                    return None
        except Exception as e:
            from logger import app_logger
            app_logger.debug(f'MCP localhost kontrolü yapılamadı: {type(e).__name__}')

    raw_gemini = config.get("API", "gemini_api_key", fallback="")
    if is_placeholder(raw_gemini):
        return "placeholder_without_secret"

    key_name = config.get("API", "api_key_name", fallback="").strip()
    if key_name and key_name != "Varsayılan":
        key_file = os.path.join(root, "AppConfigs", "APIKeys", f"{key_name}.txt")
        if os.path.isfile(key_file):
            try:
                with open(key_file, "r", encoding="utf-8") as f:
                    if is_placeholder(f.read()):
                        return "placeholder_without_secret"
            except Exception as e:
                from logger import app_logger
                app_logger.debug(f'API anahtar dosyası okunamadı: {type(e).__name__}')

    return "not_configured"


def store_project_api_keys(
    project_name: str,
    api_key: str = "",
    api_key_name: str = "",
    deepl_api: str = "",
    yandex_api: str = "",
    base_dir: str | None = None,
) -> dict[str, str]:
    """
    Proje API anahtarlarını secret_store'a kaydeder ve config.ini'ye yazılacak
    güvenli değerleri (anahtar yerine yer tutucu veya boş string) döndürür.
    """
    kr_active = is_keyring_available()

    def _handle_key(secret_name: str, raw_val: str) -> str:
        val = (raw_val or "").strip()
        if not val:
            delete_secret(secret_name, base_dir=base_dir)
            return ""
        if is_placeholder(val):
            return KEYRING_PLACEHOLDER if kr_active else ""
        if kr_active:
            if set_secret(secret_name, val, base_dir=base_dir):
                return KEYRING_PLACEHOLDER
        return val

    # Eğer api_key_name seçilmiş ve api_key o kayıtlı anahtarla aynıysa, ayrıca project:<ad>:gemini yazmaya gerek yok
    cleaned_key = (api_key or "").strip()
    cleaned_name = (api_key_name or "").strip()
    if cleaned_name and cleaned_key:
        named_val = get_secret(f"apikey:{cleaned_name}", base_dir=base_dir)
        if named_val and named_val == cleaned_key:
            delete_secret(f"project:{project_name}:gemini", base_dir=base_dir)
            gemini_cfg_val = KEYRING_PLACEHOLDER if kr_active else cleaned_key
        else:
            gemini_cfg_val = _handle_key(f"project:{project_name}:gemini", cleaned_key)
    else:
        gemini_cfg_val = _handle_key(f"project:{project_name}:gemini", cleaned_key)

    deepl_cfg_val = _handle_key(f"project:{project_name}:deepl", deepl_api)
    yandex_cfg_val = _handle_key(f"project:{project_name}:yandex", yandex_api)

    return {
        "gemini_api_key": gemini_cfg_val,
        "deepl_api": deepl_cfg_val,
        "yandex_api": yandex_cfg_val,
    }


def _verify_secret(name: str, expected: str) -> bool:
    """Yazılan değerin keyring'den birebir okunduğunu doğrular."""
    kr = _try_init_keyring()
    if kr is None:
        return False
    try:
        actual = kr.get_password(SERVICE_NAME, name)
        return actual == expected
    except Exception:
        return False


def migrate_plaintext_secrets(base_dir: str | None = None) -> dict:
    """
    İlk açılışta tek seferlik göç:
    Mevcut düz metin anahtarları (AppConfigs/APIKeys, AppConfigs/APIKeys/MCP,
    AppConfigs/app_settings.json, Project/*/config/config.ini) keyring'e kopyalar,
    doğruladıktan sonra dosyadaki değeri `KEYRING_PLACEHOLDER` ile değiştirir.
    Başarısız olursa dosyaya dokunmaz.
    Göç sonucunu (anahtar değerleri olmadan) loglar ve özet dict döndürür.
    """
    summary = {"migrated": 0, "skipped": 0, "failed": 0, "keyring_available": False}
    if not is_keyring_available():
        app_logger.info(tr_log("core.secret_store", 10, "Anahtar göçü atlandı: keyring arka ucu kullanılamıyor."))
        return summary

    summary["keyring_available"] = True
    root = _get_base_dir(base_dir)

    # 1. AppConfigs/APIKeys/*.txt
    apikeys_dir = os.path.join(root, "AppConfigs", "APIKeys")
    if os.path.isdir(apikeys_dir):
        for fname in sorted(os.listdir(apikeys_dir)):
            if not fname.endswith(".txt"):
                continue
            fpath = os.path.join(apikeys_dir, fname)
            if not os.path.isfile(fpath):
                continue
            key_name = fname[:-4]
            secret_name = f"apikey:{key_name}"
            try:
                with open(fpath, "r", encoding="utf-8") as f:
                    raw = f.read().strip()
                if not raw or is_placeholder(raw):
                    summary["skipped"] += 1
                    continue
                if set_secret(secret_name, raw, base_dir=root) and _verify_secret(secret_name, raw):
                    with open(fpath, "w", encoding="utf-8") as f:
                        f.write(KEYRING_PLACEHOLDER)
                    summary["migrated"] += 1
                else:
                    summary["failed"] += 1
            except Exception as e:
                summary["failed"] += 1
                app_logger.warning(tr_log("core.secret_store", 11, f"APIKey göçü başarısız ({key_name}): {e}"))

    # 2. AppConfigs/APIKeys/MCP/*.txt
    mcp_dir = os.path.join(apikeys_dir, "MCP")
    if os.path.isdir(mcp_dir):
        for fname in sorted(os.listdir(mcp_dir)):
            if not fname.endswith(".txt"):
                continue
            fpath = os.path.join(mcp_dir, fname)
            if not os.path.isfile(fpath):
                continue
            ep_id = fname[:-4]
            secret_name = f"mcp:{ep_id}"
            try:
                with open(fpath, "r", encoding="utf-8") as f:
                    lines = [line.strip() for line in f if line.strip() and not is_placeholder(line)]
                if not lines:
                    summary["skipped"] += 1
                    continue
                joined = "\n".join(lines)
                if set_secret(secret_name, joined, base_dir=root) and _verify_secret(secret_name, joined):
                    with open(fpath, "w", encoding="utf-8") as f:
                        f.write(KEYRING_PLACEHOLDER)
                    summary["migrated"] += 1
                else:
                    summary["failed"] += 1
            except Exception as e:
                summary["failed"] += 1
                app_logger.warning(tr_log("core.secret_store", 12, f"MCP anahtar göçü başarısız ({ep_id}): {e}"))

    # 3. AppConfigs/app_settings.json (deepl_keys / yandex_keys / deepl_api_key / yandex_api_key)
    settings_path = os.path.join(root, "AppConfigs", "app_settings.json")
    if os.path.isfile(settings_path):
        try:
            with open(settings_path, "r", encoding="utf-8") as f:
                settings = json.load(f)
            changed = False
            for list_field, single_field, secret_name in (
                ("deepl_keys", "deepl_api_key", "free:deepl_keys"),
                ("yandex_keys", "yandex_api_key", "free:yandex_keys"),
            ):
                raw_list = settings.get(list_field, [])
                keys = [
                    k.strip()
                    for k in (raw_list if isinstance(raw_list, list) else [])
                    if isinstance(k, str) and k.strip() and not is_placeholder(k)
                ]
                single_val = settings.get(single_field, "")
                if not keys and isinstance(single_val, str) and single_val.strip() and not is_placeholder(single_val):
                    keys = [single_val.strip()]

                if not keys:
                    continue

                payload = json.dumps(keys, ensure_ascii=False)
                if set_secret(secret_name, payload, base_dir=root) and _verify_secret(secret_name, payload):
                    settings[list_field] = [KEYRING_PLACEHOLDER]
                    if settings.get(single_field):
                        settings[single_field] = KEYRING_PLACEHOLDER
                    changed = True
                    summary["migrated"] += 1
                else:
                    summary["failed"] += 1

            if changed:
                with open(settings_path, "w", encoding="utf-8") as f:
                    json.dump(settings, f, ensure_ascii=False, indent=2)
        except Exception as e:
            summary["failed"] += 1
            app_logger.warning(tr_log("core.secret_store", 13, f"app_settings.json göçü başarısız: {e}"))

    # 4. Project/*/config/config.ini
    from core.path_resolver import get_config_path
    projects_root = os.path.join(root, "Project")
    if os.path.isdir(projects_root):
        for proj_name in sorted(os.listdir(projects_root)):
            cfg_path = get_config_path(os.path.join(projects_root, proj_name))
            if not os.path.isfile(cfg_path):
                continue
            try:
                cfg = configparser.ConfigParser()
                with open(cfg_path, "r", encoding="utf-8") as f:
                    cfg.read_file(f)

                proj_changed = False
                field_map = [
                    ("API", "gemini_api_key", f"project:{proj_name}:gemini"),
                    ("API", "deepl_api", f"project:{proj_name}:deepl"),
                    ("API", "yandex_api", f"project:{proj_name}:yandex"),
                    ("DEEPL", "deepl_api", f"project:{proj_name}:deepl"),
                    ("YANDEX", "yandex_api", f"project:{proj_name}:yandex"),
                ]
                for section, option, secret_name in field_map:
                    if not cfg.has_option(section, option):
                        continue
                    val = cfg.get(section, option, fallback="").strip()
                    if not val or is_placeholder(val):
                        continue
                    if set_secret(secret_name, val, base_dir=root) and _verify_secret(secret_name, val):
                        cfg.set(section, option, KEYRING_PLACEHOLDER)
                        proj_changed = True
                        summary["migrated"] += 1
                    else:
                        summary["failed"] += 1

                if proj_changed:
                    with open(cfg_path, "w", encoding="utf-8") as f:
                        cfg.write(f)
            except Exception as e:
                summary["failed"] += 1
                app_logger.warning(tr_log("core.secret_store", 14, f"Proje config göçü başarısız ({proj_name}): {e}"))

    app_logger.info(
        tr_log(
            "core.secret_store",
            15,
            f"Anahtar göçü tamamlandı: taşınan={summary['migrated']}, atlanan={summary['skipped']}, başarısız={summary['failed']}",
        )
    )
    return summary
