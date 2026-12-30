import pytest

from core.localization import LocalizationManager, LogLocalizationManager, tr, tr_log


@pytest.mark.unit
def test_localization_manager_singleton():
    loc1 = LocalizationManager()
    loc2 = LocalizationManager()
    assert loc1 is loc2

@pytest.mark.unit
def test_log_localization_manager_singleton():
    log_loc1 = LogLocalizationManager()
    log_loc2 = LogLocalizationManager()
    assert log_loc1 is log_loc2

@pytest.mark.unit
def test_tr_fallback():
    # Olmayan anahtar için varsayılan değeri veya anahtarın kendisini döndürmeli
    res = tr("non_existent_key_xyz", default_val="Varsayılan Metin")
    assert res == "Varsayılan Metin"

    res_no_default = tr("non_existent_key_xyz")
    assert res_no_default == "non_existent_key_xyz"

@pytest.mark.unit
def test_tr_log_tr_language():
    # Türkçe dilinde varsayılan mesaj doğrudan dönmeli
    default_msg = "Test mesajı {name}"
    res = tr_log("core.test", 10, default_msg, name="Ahmet")
    assert res == "Test mesajı Ahmet"

@pytest.mark.unit
def test_tr_log_none_default():
    res = tr_log("core.test", 10, None)
    assert res == "[core.test:10]"
