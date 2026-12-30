import importlib.util
import json
import logging
import os
import re
import sys
import traceback
from logging.handlers import RotatingFileHandler


def _load_app_paths():
    mod = sys.modules.get("core.app_paths")
    if mod is not None:
        return mod
    app_paths_file = os.path.join(os.path.dirname(os.path.abspath(__file__)), "core", "app_paths.py")
    spec = importlib.util.spec_from_file_location("_bootstrap_app_paths", app_paths_file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


_app_paths = _load_app_paths()
get_appconfigs_dir = _app_paths.get_appconfigs_dir
get_log_path = _app_paths.get_log_path


_REDACT_PATTERNS = [
    # Google / Gemini API anahtarları (AIza...)
    (re.compile(r"AIza[0-9A-Za-z_-]{8,}"), "***"),
    # OpenAI / OpenRouter / Anthropic vb. anahtarlar (sk-...)
    (re.compile(r"\bsk-(?:proj-|ant-|or-v1-)?[0-9A-Za-z_-]{8,}"), "***"),
    # Bearer token başlıkları
    (re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]+"), "Bearer ***"),
    # DeepL Free API anahtarları (...:fx)
    (re.compile(r"\b[A-Za-z0-9-]{8,}:fx\b"), "***"),
    # URL içindeki user:pass@ kimlik bilgileri
    (re.compile(r"://([^:/@\s]+):([^@\s]+)@"), "://***:***@"),
]


def redact_secrets(text: str) -> str:
    """Metin içindeki API anahtarı, Bearer token ve URL kimlik bilgilerini maskeler."""
    if not isinstance(text, str) or not text:
        return text
    result = text
    for pattern, replacement in _REDACT_PATTERNS:
        result = pattern.sub(replacement, result)
    return result


class RedactingFilter(logging.Filter):
    """Log mesajları ve exc_info metinlerindeki hassas bilgileri '***' ile maskeler."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            msg = record.getMessage()
            redacted = redact_secrets(msg)
            if redacted != msg or record.args:
                record.msg = redacted
                record.args = None
        except Exception:  # noqa: S110  # log_katmani
            pass

        if record.exc_info and not record.exc_text:
            try:
                formatted = "".join(traceback.format_exception(*record.exc_info)).rstrip("\n")
                record.exc_text = redact_secrets(formatted)
            except Exception:  # noqa: S110  # log_katmani
                pass
        elif record.exc_text:
            record.exc_text = redact_secrets(record.exc_text)

        return True


def set_app_log_level(level_input):
    """
    Uygulamanın log seviyesini dinamik olarak ayarlar.
    Hiyerarşi: DEBUG (10) < INFO (20) < WARNING (30) < ERROR (40)
    Seçilen seviyenin altındaki log mesajları süzülür (gösterilmez).
    """
    if isinstance(level_input, str):
        level = getattr(logging, str(level_input).upper(), logging.INFO)
    else:
        level = level_input

    logger = logging.getLogger("AppLogger")
    logger.setLevel(level)
    for h in logger.handlers:
        h.setLevel(level)


def _load_initial_log_level(log_folder=None):
    target_folder = log_folder if log_folder is not None else get_appconfigs_dir()
    settings_file = os.path.join(target_folder, "app_settings.json")
    if os.path.exists(settings_file):
        try:
            with open(settings_file, "r", encoding="utf-8") as f:
                data = json.load(f)
                level = data.get("log_level", "INFO")
                return level if isinstance(level, str) and level.strip() else "INFO"
        except Exception:  # noqa: S110  # log_katmani
            pass
    return "INFO"


def setup_logger(log_folder=None, log_file="app.log"):
    """
    Uygulama genelinde kullanılacak merkezi log yapılandırmasını kurar.
    Logs klasörü yoksa oluşturur. Dosyaya (RotatingFileHandler) ve konsola çıktı verir.
    Log dosyası max 5MB, en fazla 3 yedek tutar.
    """
    if log_folder is None:
        target_folder = get_appconfigs_dir()
        log_path = get_log_path()
    else:
        target_folder = log_folder
        log_path = os.path.join(log_folder, log_file)

    # Klasör yoksa oluştur
    if not os.path.exists(target_folder):
        try:
            os.makedirs(target_folder)
        except Exception as e:
            print(f"Log klasörü oluşturulamadı: {e}")
            return logging.getLogger("AppFallbackLogger")

    # Logger kök (root) örneğini al
    logger = logging.getLogger("AppLogger")
    
    # Hali hazırda handler varsa tekrar ekleme (çoklanmayı önlemek için)
    if not logger.handlers:
        initial_log_level_str = _load_initial_log_level(target_folder)
        initial_level = getattr(logging, initial_log_level_str.upper(), logging.INFO)

        logger.setLevel(initial_level)

        # Dosyaya yazılacak format (detaylı)
        file_formatter = logging.Formatter('%(asctime)s - %(levelname)s - [%(filename)s:%(lineno)d] - %(message)s')
        
        # Konsola yazdırılacak format (daha sade)
        console_formatter = logging.Formatter('%(levelname)s: %(message)s')

        redacting_filter = RedactingFilter()

        # Rotating Dosya Handler: max 5MB, 3 yedek (app.log, app.log.1, app.log.2, app.log.3)
        file_handler = RotatingFileHandler(
            log_path,
            mode='a',
            encoding='utf-8',
            maxBytes=5 * 1024 * 1024,  # 5 MB
            backupCount=3
        )
        file_handler.setLevel(initial_level)
        file_handler.setFormatter(file_formatter)
        file_handler.addFilter(redacting_filter)

        # Konsol Handler (Cmd/Terminal ekranına yazar)
        console_handler = logging.StreamHandler()
        console_handler.setLevel(initial_level)
        console_handler.setFormatter(console_formatter)
        console_handler.addFilter(redacting_filter)

        logger.addHandler(file_handler)
        logger.addHandler(console_handler)

    return logger

# Global bir logger objesi oluşturuyoruz ki diğer dosyalardan kolayca erişilsin
app_logger = setup_logger()

# Yakalanmayan (Unhandled) hataların programa sessizce çökertmesi yerine loga yazılmasını sağlar
def global_exception_handler(exc_type, exc_value, exc_traceback):
    if issubclass(exc_type, KeyboardInterrupt):
        sys.__excepthook__(exc_type, exc_value, exc_traceback)
        return
    app_logger.critical("Yakalanmayan İstisna (Crash):", exc_info=(exc_type, exc_value, exc_traceback))

sys.excepthook = global_exception_handler
