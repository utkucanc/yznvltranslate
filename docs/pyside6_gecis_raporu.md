# PyQt6 → PySide6 Geçiş Envanteri ve Uyumluluk Raporu

Bu rapor, proje kaynak kodunda **herhangi bir değişiklik yapılmadan önce** tüm `PyQt6` kullanımlarını sınıflandırmak, olası riskleri belirlemek ve `PySide6` ekosistem uyumluluğunu temiz bir harici sanal ortamda doğrulamak amacıyla hazırlanmıştır.

---

## 1. Genel Envanter Özeti

Depo genelinde (`__pycache__`, `.git`, `.pytest_cache` hariç) yapılan taramada **`PyQt6` geçen toplam 56 dosya** tespit edilmiştir:
- **Kod dosyaları (.py):** 51 dosya (49 kaynak + `setup.py` + `tests/test_retranslate_provider.py`)
- **Paketleme / Bağımlılık / Belge:** 5 dosya (`CeviriUygulamasi.spec`, `requirements.txt`, `README.md`, `README-EN.md`; ayrıca `main_window.spec` içinde `PyQt6` referansı yoktur)

### Sınıflandırma Ölçütleri
- **(a)** Yalnızca içe aktarma adı değişir (`PyQt6` → `PySide6`).
- **(b)** `pyqtSignal` → `Signal`, `pyqtSlot` → `Slot`, `pyqtProperty` → `Property` yeniden adlandırması gerekir.
- **(c)** `sip` kullanımı (`PyQt6.sip` → `shiboken6` veya kaldırılması). Yalnızca `setup.py` ve `CeviriUygulamasi.spec` içinde bulundu; çalışma zamanı `.py` dosyalarında `sip` kullanımı yoktur.
- **(d)** `exec_()` veya kaldırılmış API kullanımı. **0 dosyada** `exec_()` bulundu (tüm kod zaten `exec()` kullanmaktadır).
- **(e)** Elle incelenmesi gereken özel durumlar (`QMetaObject`, `QThread`, `QTimer.singleShot`, `matplotlib`, `qt-material` vb.). `QVariant`, `QSettings` ve `.sender()` kullanımı **0** olarak tespit edildi.

---

## 2. Temiz Sanal Ortamda Uyumluluk Doğrulaması

Proje klasörü dışındaki temiz sanal ortamda (`%TEMP%\pyside6_probe_venv`, **Python 3.15.2**) `pip install PySide6 qt-material matplotlib pytest` kurulumu yapılmış ve `QT_QPA_PLATFORM=offscreen` ile aşağıdaki kontroller çalıştırılmıştır:

| Kontrol | Kurulan Sürüm | Sonuç | Detay |
| --- | --- | --- | --- |
| **PySide6 kurulumu** | `PySide6 6.12.1` (`Qt 6.12.1`, `shiboken6 6.12.1`) | **Başarılı** | `cp310-abi3-win_amd64` tekerleği Python 3.15.2 üzerinde sorunsuz kuruldu. |
| **(a) `qt-material`** | `qt-material 2.17` | **Başarılı** | `apply_stylesheet(app, theme="dark_teal.xml")` çalıştı (`stylesheet_len=30728`). Not: `qt-material` çalışma zamanında `HOME/.qt_material` dizinine ikon yazar; yazılabilir `HOME`/`USERPROFILE` gerektirir. |
| **(b) `matplotlib` (`backend_qtagg`)** | `matplotlib 3.11.2` | **Başarılı** | `FigureCanvasQTAgg` otomatik olarak `PySide6` ile bağlandı ve `canvas.draw()` hatasız tamamlandı (`backend=matplotlib.backends.backend_qtagg`). |
| **(c) `main_window` içe aktarma (doğrudan)** | — | **Beklenen Hata** | `ModuleNotFoundError: No module named 'PyQt6'` — `main_window.py` henüz `PyQt6` içe aktardığı için PySide6-only ortamda doğrudan içe aktarılamaz. |
| **(c-ek) `main_window` içe aktarma (bellek içi takma ad ile)** | — | **Başarılı** | Geçici bellek içi `PyQt6 → PySide6` modül eşlemesiyle `QT_QPA_PLATFORM=offscreen` altında `main_window` ve tüm alt modülleri hatasız içe aktarıldı. `PySide6.QtCore.Q_ARG` mevcut (`True`). |

---

## 3. Sürüm ve `requirements.txt` Önerisi

- **Kurulan ve doğrulanan sürüm:** `PySide6 6.12.1` (Qt `6.12.1`).
- **Python 3.13+ desteği:** `PySide6`, `cp310-abi3` (Stable ABI) tekerleği dağıttığı için Python 3.13 ve Python 3.15.2 dahil modern Python sürümlerini destekler. Resmi Python 3.13 desteği PySide6 `6.8.0` ve sonrasında olgunlaşmıştır.
- **`requirements.txt` önerisi:**
  ```text
  PySide6>=6.8.0
  ```
  *(Üst sınır konulmamalıdır; böylece Python 3.13+ ortamlarında güncel ABI3 uyumlu sürümler otomatik seçilebilir.)*

---

## 4. Dosya Bazlı Envanter Tablosu (56 Dosya)

| Dosya | PyQt6 Kullanım Sayısı | Sınıf | Risk | Not |
| --- | ---: | --- | --- | --- |
| `CeviriUygulamasi.spec` | 5 | a, c | Orta | Paketleme ve `sip` referansı |
| `README-EN.md` | 1 | a | Düşük | Belge / bağımlılık |
| `README.md` | 1 | a | Düşük | Belge / bağımlılık |
| `dialogs.py` | 3 | a, b, e | Orta | `QThread` (1); `Signal`/`Slot` (1) |
| `main_window.py` | 9 | a, e | Orta | `QTimer.singleShot` (1); `tr_log` (10) |
| `requirements.txt` | 1 | a | Düşük | Belge / bağımlılık |
| `setup.py` | 8 | a, c, e | Orta | Paketleme ve `sip` referansı; `qt_material` öncesi `import PyQt6` (satır 278) |
| `core/chapter_check_worker.py` | 1 | a, b | Düşük | `Signal`/`Slot` (4); `tr_log` (2) |
| `core/merge_controller.py` | 2 | a, e | Orta | `QThread` (2) |
| `core/process_controller.py` | 3 | a, e | Orta | `QThread` (6); `tr_log` (2) |
| `core/retranslate_helper.py` | 1 | a | Düşük | Yalnızca `PyQt6` import |
| `core/startup_worker.py` | 2 | a, b, e | Orta | `QThread` alt sınıfı; `from PyQt6 import QtWidgets` (satır 10); `Signal`/`Slot` (3); `tr_log` (7) |
| `core/token_controller.py` | 3 | a | Düşük | `tr_log` (5) |
| `core/translation_controller.py` | 2 | a, e | Orta | `QThread` (5); `QTimer.singleShot` (3); `tr_log` (4) |
| `core/ui_state_manager.py` | 1 | a | Düşük | Yalnızca `PyQt6` import |
| `core/workers/cleaning_worker.py` | 1 | a, b | Düşük | `Signal`/`Slot` (4); `tr_log` (15) |
| `core/workers/epub_worker.py` | 1 | a, b | Düşük | `Signal`/`Slot` (4); `tr_log` (3) |
| `core/workers/jsonoutput.py` | 1 | a, b, e | Orta | `QThread` alt sınıfı; `Signal`/`Slot` (5); `tr_log` (8) |
| `core/workers/local_token_count_worker.py` | 1 | a, b, e | Orta | `QThread` alt sınıfı; `Signal`/`Slot` (4); `tr_log` (5) |
| `core/workers/merging_worker.py` | 1 | a, b | Düşük | `Signal`/`Slot` (4) |
| `core/workers/ml_terminology_worker.py` | 1 | a, b, e | Orta | `QThread` alt sınıfı; `Signal`/`Slot` (4); `tr_log` (3) |
| `core/workers/prompt_generator.py` | 4 | a, b, e | Orta | `QThread` (2); `Signal`/`Slot` (4); `tr_log` (16) |
| `core/workers/split_worker.py` | 1 | a, b | Düşük | `Signal`/`Slot` (5) |
| `core/workers/token_count_worker.py` | 1 | a, b | Düşük | `Signal`/`Slot` (4); `tr_log` (11) |
| `core/workers/translation_error_check_worker.py` | 1 | a, b | Düşük | `Signal`/`Slot` (4); `tr_log` (3) |
| `core/workers/translation_worker.py` | 1 | a, b | Düşük | `Signal`/`Slot` (6); `tr_log` (89) |
| `tests/test_retranslate_provider.py` | 1 | a | Düşük | Yalnızca `PyQt6` import |
| `ui/api_key_editor_dialog.py` | 3 | a, b, e | Orta | `QThread` (1); `Signal`/`Slot` (1) |
| `ui/api_stats_dialog.py` | 2 | a, e | Orta | `matplotlib` `backend_qtagg` |
| `ui/app_settings_dialog.py` | 3 | a, b, e | Orta | `qt-material` `apply_stylesheet`; `Signal`/`Slot` (2); `tr_log` (21) |
| `ui/connection_bar_builder.py` | 3 | a | Düşük | `tr_log` (2) |
| `ui/dark_theme.py` | 2 | a | Düşük | Yalnızca `PyQt6` import |
| `ui/dashboard_page.py` | 8 | a, e | Yüksek | QMetaObject.invokeMethod + `__import__("PyQt6.QtCore")` (satır 521); `tr_log` (5) |
| `ui/file_preview_dialog.py` | 4 | a | Düşük | Yalnızca `PyQt6` import |
| `ui/file_table_interactions.py` | 3 | a | Düşük | Yalnızca `PyQt6` import |
| `ui/file_table_manager.py` | 3 | a | Düşük | `tr_log` (2) |
| `ui/free_translators_dialog.py` | 4 | a, b | Düşük | `Signal`/`Slot` (1) |
| `ui/gemini_version_dialog.py` | 3 | a, b, e | Orta | `QThread` (1); `Signal`/`Slot` (1) |
| `ui/mcp_server_dialog.py` | 4 | a, b, e | Orta | `QThread` (1); `Signal`/`Slot` (1); `tr_log` (3) |
| `ui/menu_bar_builder.py` | 2 | a | Düşük | Yalnızca `PyQt6` import |
| `ui/ml_terminology_range_dialog.py` | 4 | a | Düşük | Yalnızca `PyQt6` import |
| `ui/new_project_dialog.py` | 5 | a, b | Düşük | `Signal`/`Slot` (1); `tr_log` (2) |
| `ui/project_page.py` | 9 | a | Düşük | Yalnızca `PyQt6` import |
| `ui/project_settings_dialog.py` | 3 | a, b, e | Orta | `QThread` (1); `Signal`/`Slot` (1) |
| `ui/prompt_editor_dialog.py` | 3 | a, b, e | Orta | `QThread` (1); `Signal`/`Slot` (1) |
| `ui/right_panel_builder.py` | 3 | a | Düşük | Yalnızca `PyQt6` import |
| `ui/sidebar_builder.py` | 4 | a | Düşük | `tr_log` (4) |
| `ui/splash_screen.py` | 5 | a | Düşük | Yalnızca `PyQt6` import |
| `ui/stats_chart_widget.py` | 2 | a, e | Orta | `matplotlib` `backend_qtagg` |
| `ui/status_bar_manager.py` | 2 | a | Düşük | Yalnızca `PyQt6` import |
| `ui/terminology_dialog.py` | 6 | a, b, e | Orta | `QThread` (1); `Signal`/`Slot` (1) |
| `ui/terminology_page.py` | 2 | a, e | Orta | `QTimer.singleShot` (1) |
| `ui/text_editor_dialog.py` | 4 | a, b, e | Orta | `QThread` (3); `QTimer.singleShot` (1); `Signal`/`Slot` (3); `tr_log` (4) |
| `ui/text_editor_page.py` | 3 | a, b, e | Orta | `QThread` (3); `QTimer.singleShot` (2); `Signal`/`Slot` (1); `tr_log` (5) |
| `ui/theme_manager_dialog.py` | 4 | a, b | Düşük | `Signal`/`Slot` (3); `tr_log` (11) |
| `ui/toast_widget.py` | 2 | a | Düşük | Yalnızca `PyQt6` import |

---

## 5. Açık Riskler Listesi

1. **`ui/dashboard_page.py:521` — Dinamik `__import__` ve `QMetaObject.invokeMethod`:**
   `__import__('PyQt6.QtCore', fromlist=['Q_ARG']).Q_ARG(str, html_line)` ifadesi metin tabanlı import içerdiği için basit `from PyQt6` aramalarında gözden kaçabilir. `PySide6 6.12.1` içinde `Q_ARG` mevcuttur; ancak doğrudan `from PySide6.QtCore import Q_ARG` biçimine çevrilmelidir.
2. **`tr_log` Satır Numarası Bağımlılığı:**
   `PyQt6` kullanan pek çok dosyada `tr_log('...', <satır_no>, ...)` çağrısı bulunmaktadır (ör. `translation_worker.py` içinde 89 kez). Geçiş sırasında dosya başına satır sayısı değişirse (yeni import satırı ekleme/silme) yerelleştirme anahtarları kayabilir; geçiş **satır sayısını koruyarak** yapılmalıdır.
3. **`core/startup_worker.py:10` — Farklı Import Biçimi:**
   `from PyQt6 import QtWidgets` biçimi kullanılıyor; toplu dönüştürmede `from PySide6 import QtWidgets` olarak ele alınmalıdır.
4. **`QThread` Alt Sınıfları (4 dosya) ve `moveToThread` Yaşam Süresi:**
   `StartupWorker`, `JsonOutputWorker`, `LocalTokenCountWorker`, `MLTerminologyWorker` doğrudan `QThread` alt sınıfıdır. Ayrıca `process_controller.py`, `merge_controller.py`, `translation_controller.py`, `prompt_generator.py`, `text_editor_dialog.py`, `text_editor_page.py` içinde `QThread()` + `moveToThread` ve `QTimer.singleShot` lambda kapanışları (closure) kullanılmaktadır. `PySide6` altında Python nesne çöp toplama (GC) zamanlaması `PyQt6`dan farklı davranabildiğinden, thread bitiminde `deleteLater` ve referans temizliği çalışma zamanında test edilmelidir.
5. **32-bit `int` Sinyal Taşma Riski:**
   11 worker dosyasında `pyqtSignal(int, int)` (`progress`) veya `pyqtSignal(int)` imzası vardır. Qt C++ `int` türü 32-bit işaretlidir (`2,147,483,647` sınırı). Bölüm sayısı / ilerleme sayacı için güvenli olsa da, büyük token/bayt sayıları ileride sinyal ile taşınırsa `object` veya `int64` kullanılmalıdır.
6. **Paketleme (`setup.py` ve `CeviriUygulamasi.spec`):**
   - `setup.py:278` `qt_material`'den önce `import PyQt6` yapıyor (`import PySide6` yapılmalı; `PyQt6.sip` yerine `shiboken6` eklenmeli).
   - `CeviriUygulamasi.spec` içinde `PyQt6` ve `PyQt6.sip` `hiddenimports` listesinde yer alıyor.

---

## 6. Önerilen Geçiş Sırası ve Test Planı

### Önerilen Geçiş Sırası
1. **Bağımlılık ve Paketleme Hazırlığı:** `requirements.txt` (`PySide6>=6.8.0`), `setup.py` (`PySide6`, `shiboken6`), `CeviriUygulamasi.spec` güncellemesi.
2. **Çekirdek Worker ve Kontrolcüler (`core/`):** Önce `Signal`/`Slot` dönüşümleri (`core/workers/*`, `core/chapter_check_worker.py`, `core/startup_worker.py`), ardından kontrolcüler (`process_controller.py`, `translation_controller.py`, `merge_controller.py`, `token_controller.py`, `retranslate_helper.py`, `ui_state_manager.py`).
3. **Özel Riskli UI Dosyaları:** `ui/dashboard_page.py` (`Q_ARG`), `ui/app_settings_dialog.py` (`qt-material`), `ui/api_stats_dialog.py` ve `ui/stats_chart_widget.py` (`matplotlib`).
4. **Kalan UI Diyalog ve Sayfaları (`ui/*`, `dialogs.py`, `main_window.py`) + Testler (`tests/test_retranslate_provider.py`).**
5. **Belgeler (`README.md`, `README-EN.md`).**

### Test Planı
1. **Statik Tarama:** Geçiş sonrası `grep -rn "PyQt6"` çıktısının **0** olduğunu doğrulama.
2. **Birim Testleri:** Temiz `PySide6` sanal ortamında `pytest -q` çalıştırarak tüm mevcut testlerin (özellikle `test_retranslate_provider.py` ve worker testlerinin) geçtiğini doğrulama.
3. **Headless Başlatma (`QT_QPA_PLATFORM=offscreen`):** `MainWindow` örneklemesi, `qt-material` tema uygulaması ve `StatsChartWidget` / `ApiStatsDialog` çizim testi.
4. **Manuel Masaüstü Smoke Testi (Windows):** Uygulamayı açma, tema değiştirme, grafik penceresini açma, bir çeviri/EPUB/bölüm kontrol işçisini başlatıp durdurma ve `QThread` kapanışında çökme olmadığını doğrulama.
