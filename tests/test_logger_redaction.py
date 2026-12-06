"""
tests/test_logger_redaction.py — Log maskeleme (RedactingFilter), varsayılan INFO seviyesi
ve free_translators log temizliği testleri. Qt gerektirmez.
"""

import io
import logging
import sys
from unittest.mock import MagicMock

import pytest

import logger as app_logger_mod
from core import free_translators
from core.localization import tr_log


def _make_isolated_logger(tmp_path):
    """AppLogger'ı geçici dosya ve bellek içi konsol akışıyla test eder."""
    test_logger = logging.getLogger("AppLoggerTestIsolated")
    test_logger.handlers.clear()
    test_logger.setLevel(logging.DEBUG)
    test_logger.propagate = False

    log_file = tmp_path / "test_app.log"
    stream = io.StringIO()

    flt = app_logger_mod.RedactingFilter()

    fh = logging.FileHandler(log_file, encoding="utf-8")
    fh.setLevel(logging.DEBUG)
    fh.setFormatter(logging.Formatter("%(levelname)s - %(message)s"))
    fh.addFilter(flt)

    ch = logging.StreamHandler(stream)
    ch.setLevel(logging.DEBUG)
    ch.setFormatter(logging.Formatter("%(levelname)s: %(message)s"))
    ch.addFilter(flt)

    test_logger.addHandler(fh)
    test_logger.addHandler(ch)
    return test_logger, log_file, stream


@pytest.mark.parametrize(
    "raw_secret,expected_marker",
    [
        ("AIzaSyFakeTestKey1234567890", "***"),
        ("sk-proj-FakeOpenAIKey987654321", "***"),
        ("sk-FakeOpenAIKey12345678", "***"),
        ("Bearer eyJhbGciOiJIUzI1NiJ9.fake.sig", "Bearer ***"),
        ("12345678-abcd-ef01-2345-6789abcdef01:fx", "***"),
        ("socks5://myuser:s3cr3tPass@31.207.45.69:1080", "://***:***@31.207.45.69:1080"),
        ("https://proxyuser:proxypass@proxy.example.com:8080", "https://***:***@proxy.example.com:8080"),
    ],
)
def test_redacting_filter_masks_all_patterns_in_file_and_console(tmp_path, raw_secret, expected_marker):
    lg, log_file, stream = _make_isolated_logger(tmp_path)

    lg.info("İstek gönderildi: %s", raw_secret)
    for h in lg.handlers:
        h.flush()

    file_out = log_file.read_text(encoding="utf-8")
    console_out = stream.getvalue()

    for output in (file_out, console_out):
        assert expected_marker in output
        assert raw_secret not in output


def test_redacting_filter_no_false_positives_on_normal_messages(tmp_path):
    lg, log_file, stream = _make_isolated_logger(tmp_path)
    normal_messages = [
        "Bölüm 12 çevrildi (disk-1, task-2, model: gemini-2.5-flash).",
        "İletişim: user@example.com saat 22:05 itibarıyla hazır.",
        "Toplam 1500 token sayıldı; oran: 98.5%.",
    ]
    for msg in normal_messages:
        lg.info(msg)
    for h in lg.handlers:
        h.flush()

    file_out = log_file.read_text(encoding="utf-8")
    console_out = stream.getvalue()
    for msg in normal_messages:
        assert msg in file_out
        assert msg in console_out
    assert "***" not in file_out
    assert "***" not in console_out


def test_global_exception_handler_and_tr_log_redaction(monkeypatch, tmp_path):
    lg, log_file, stream = _make_isolated_logger(tmp_path)
    monkeypatch.setattr(app_logger_mod, "app_logger", lg)

    # 1. tr_log yolu
    lg.warning(tr_log("core.test", 1, "Hata oluştu: AIzaSyLeakInTrLog123456"))

    # 2. global_exception_handler (exc_info yolu)
    try:
        raise RuntimeError("Bağlantı hatası https://u1:p1secret@proxy.local:8888 ve sk-LeakExcInfo123456")
    except RuntimeError:
        exc_type, exc_val, exc_tb = sys.exc_info()
        app_logger_mod.global_exception_handler(exc_type, exc_val, exc_tb)

    for h in lg.handlers:
        h.flush()

    file_out = log_file.read_text(encoding="utf-8")
    console_out = stream.getvalue()

    for output in (file_out, console_out):
        assert "AIzaSyLeakInTrLog123456" not in output
        assert "p1secret" not in output
        assert "sk-LeakExcInfo123456" not in output
        assert "***" in output


def test_default_log_level_is_info_without_settings(tmp_path):
    missing_dir = tmp_path / "nonexistent_configs"
    assert app_logger_mod._load_initial_log_level(str(missing_dir)) == "INFO"

    lg = logging.getLogger("AppLogger")
    # İlk kurulumda app_settings yoksa INFO olmalı
    assert lg.handlers, "AppLogger handler'ları kurulmuş olmalı"
    for h in lg.handlers:
        assert any(isinstance(f, app_logger_mod.RedactingFilter) for f in h.filters)


def test_free_translators_does_not_log_key_prefix_or_proxy_credentials(monkeypatch, caplog):
    # DeepL hata logunda anahtar öneki olmamalı
    pool = free_translators.FreeKeyPool("deepl", ["DEEPLSECRETKEY123456:fx"], use_rotation=False)
    translator = free_translators.DeepLTranslator(key_pool=pool)
    monkeypatch.setattr(translator, "_call_deepl", MagicMock(side_effect=RuntimeError("mock fail")))

    with caplog.at_level(logging.DEBUG, logger="core.free_translators"):
        with pytest.raises(RuntimeError):
            translator.translate("hello")

    assert "DEEPLSEC" not in caplog.text
    assert "DEEPLSECRETKEY123456:fx" not in caplog.text

    # Google proxy başlatma logunda proxy URL / parola olmamalı
    caplog.clear()
    fake_dt = MagicMock()
    monkeypatch.setitem(sys.modules, "deep_translator", fake_dt)
    monkeypatch.setattr(
        free_translators,
        "load_free_translators_config",
        lambda: {
            "deepl_keys": [],
            "deepl_use_rotation": True,
            "yandex_keys": [],
            "yandex_use_rotation": True,
            "proxies": [],
            "google_proxy": {"http": "socks5://u:secretpw@1.2.3.4:1080", "https": "socks5://u:secretpw@1.2.3.4:1080"},
        },
    )
    with caplog.at_level(logging.DEBUG, logger="core.free_translators"):
        free_translators.FreeTranslationEngine(provider_name="google")

    assert "secretpw" not in caplog.text
    assert "1.2.3.4" not in caplog.text
