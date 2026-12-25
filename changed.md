# Novel Çeviri Aracı — Sürüm Notları (v3.2.0)

Bu sürüm; **API anahtarı güvenliği**, **çeviri kararlılığı**, **hata/kota yönetimi**, **atomik dosya yazımı** ve **terminoloji sistemi** alanlarında kapsamlı iyileştirmeler içerir.

---

## 🔐 Güvenlik ve Gizlilik

- **İşletim Sistemi Kimlik Bilgisi Deposu (`keyring`) Desteği (`core/secret_store.py`)**
  - API anahtarları (`AppConfigs/APIKeys/*.txt`, `AppConfigs/APIKeys/MCP/*.txt`, `AppConfigs/app_settings.json` ve proje `config.ini` dosyaları) artık düz metin yerine Windows Credential Manager (`keyring`) üzerinde saklanır.
  - **İlk Açılışta Otomatik Göç:** Mevcut düz metin anahtarlar açılışta tek seferlik olarak `keyring`'e kopyalanır, doğrulanır ve dosyalardaki değerler `__KEYRING__` yer tutucusuyla değiştirilir (doğrulama başarısız olursa dosyaya dokunulmaz). `keyring` kullanılamazsa açık bir uyarıyla eski dosya yöntemine geri dönülür.
  - **Taşınan Projeler İçin Açık Uyarı:** Başka bir bilgisayardan taşınan projede `__KEYRING__` yer tutucusu bulunup yerel kimlik deposunda anahtar yoksa, çeviri başlamadan önce kullanıcıya açık bir uyarı gösterilir ve Proje Ayarları'nda ipucu sunulur (`README.md` / `README-EN.md` güncellendi).
- **Log Maskeleme ve Varsayılan `INFO` Seviyesi (`logger.py`, `core/free_translators.py`)**
  - `RedactingFilter` hem dosya (`RotatingFileHandler`) hem konsol handler'ına eklendi; `AIza...`, `sk-...`, `Bearer ...`, DeepL `:fx` anahtarları ve URL içindeki `user:pass@` kimlik bilgileri mesaj ve `exc_info` çıktılarında `***` ile maskelenir.
  - Klasik çeviri servislerindeki anahtar öneki ve proxy URL logları temizlendi; varsayılan log seviyesi `INFO` yapıldı.
- **Girdi Doğrulama ve Güvenli Kapatma (`core/validators.py`, `core/system_actions.py`)**
  - Yeni proje adları (uzunluk ≤ 64, yol ayırıcıları/`..`, Windows ayrılmış adları, sonda nokta/boşluk, Unicode harf/rakam/`-`/`_`) ve MCP endpoint kimlikleri (`slugify_endpoint_id`) doğrulama ve temizleme katmanına geçirildi.
  - `os.system('shutdown ...')` çağrıları `subprocess.run(..., shell=False)` kullanan platforma uygun `schedule_shutdown` / `cancel_shutdown` yardımcılarına taşındı; başarısızlık durumları kullanıcıya bildirilir.

---

## ⚙️ Çeviri Güvenilirliği, Zaman Aşımı ve Kota Yönetimi

- **Başarısız Çevirilerin "Çevrilmiş" Sayılmaması (`core/workers/translation_worker.py`, `core/translation_error_utils.py`)**
  - LLM yolunda hata durumunda artık `"Çeviri hatası ..."` içerikli sahte `translated_*.txt` dosyaları oluşturulmaz; hatalar anında `translation_errors.json` dosyasına kaydedilir.
  - Klasik servis yolunda (Google / DeepL / Yandex) başarısız olan parçalar için orijinal metin çıktıya eklenmez; parça başarısızsa tüm dosya başarısız sayılır ve sonuçlar `TranslationQualityChecker` kalite kontrolünden geçirilir.
  - **Birleştirme ve EPUB Güvenliği:** `MergingWorker` ve `EpubWorker`, işaretçili veya `translation_errors.json` içinde yer alan dosyaları atlayıp kaç dosya atlandığını raporlar; `translation_errors.json` bozuk/okunamazsa kullanıcıdan açık onay istenir. Eski projelerdeki işaretçili dosyalar açılışta tespit edilip isteğe bağlı olarak yeniden çeviri kuyruğuna alınabilir.
- **SDK Düzeyinde Zaman Aşımı ve Güvenli Durdurma (`core/llm_provider.py`, `core/translation_controller.py`)**
  - Tüm LLM çağrı yolları (tek parça yedek yolu dahil) `_call_api_with_retry` + `_call_api_with_timeout` korumasından geçirildi.
  - `google-genai` (`HttpOptions(timeout=ms)`) ve `openai` (`timeout=sn`) istemcilerine SDK düzeyinde zaman aşımı eklendi (varsayılan `120 sn`, `[API] api_timeout_seconds` ile yapılandırılabilir; thread sarmalayıcısı ikinci güvenlik katmanı olarak `SDK + 15 sn` tutulur).
  - `_stop_existing` çalışan iş parçacığını açıkça bekler, süre dolarsa çalışan referansı bırakmaz ve kullanıcıya bildirir.
- **Oran Sınırlayıcı, Hata Sınıflandırması ve Thread-Safe Rotasyon (`core/llm_errors.py`, `core/llm_provider.py`)**
  - Endpoint başına paylaşılan (`async_threads` arasında ortak) `RateLimiter` eklendi (`rpm`, `0` = sınırsız).
  - Alt dize araması yerine SDK istisna sınıflarına dayalı sınıflandırma (`GEÇİCİ_LIMIT`, `GÜNLÜK_KOTA`, `KIMLIK`, `SUNUCU`, `ZAMAN_AŞIMI`, `İÇERİK_RED`, `DİĞER`) getirildi.
  - Geçici 429 hatalarında `Retry-After` veya üstel geri çekilme ile yeniden deneme yapılır; günlük kota (`GÜNLÜK_KOTA` / DeepL `456`) dolduğunda işlem sonlandırılmak yerine **duraklatılır**.
  - `LLMProvider.rotate_key()` `use_key_rotation` ayarını dikkate alır ve istemci değişimini kilit altında atomik olarak yaparak çok iş parçacıklı `AttributeError` yarış durumunu giderir.
- **Paragraf Yolu ve Tekrar Çevir Düzeltmeleri (`core/retranslate_helper.py`, `ui/text_editor_dialog.py`, `ui/text_editor_page.py`)**
  - `_translate_paragraphs` `(durum, metin)` (`OK`, `NOT_APPLICABLE`, `MISMATCH`, `FAILED`) döndürür; `FAILED` durumunda tam-dosya yedek yoluna gereksiz ikinci istek atılmaz, paragraf sayısı uyuşmazlığı reddedilip yedek yola geçirilir ve `api_request_count` yalnızca gerçek API isteklerinde artırılır.
  - "Tekrar Çevir" akışı proje özel `[MCP] endpoint_id` ayarını `strict=True` ile kullanır; seçili endpoint `MCP_Endpoints.json`'da bulunamazsa sessizce standart Gemini'ye düşmez, açık hata verir.

---

## 📚 Terminoloji ve Yol Çözümleme İyileştirmeleri

- **Tek Terminoloji Giriş Noktası (`apply_terminology`) ve Modlar:** `inject | prompt_block | off` modları birleştirildi; `prompt_block` modunda da belirsiz (`ambiguous`) terimler süzülür, klasik servis yolunda varsayılan `off` olarak ayarlanır.
- **CJK Dil Kodu Normalleştirme (`core/lang_utils.py`):** `normalize_lang` ve `is_cjk` ile `zh-cn`, `zh-tw`, `zh_TW`, `kr`, `ko-KR`, `jp`, `ja-JP` kodları doğru tanınarak cümle içi CJK terim enjeksiyonu düzeltildi.
- **Tek Seferlik ve Kapatılabilir Otomatik Terim Çıkarma:** Otomatik çıkarma yalnızca terim sayısı `0` olduğunda, daha önce denenmemişse (`[TerminologyOp] auto_extract_attempted`) ve Proje Ayarları'ndaki **"Otomatik terim çıkarma"** seçeneği açıksa çalışır. Terminoloji sayfasına **"Otomatik çıkarmayı yeniden dene"** düğmesi eklendi.
- **Eski `dwnld` Yollarının Temizlenmesi:** `terminology_manager.py`, `prompt_generator.py`, `translation_error_check_worker.py` ve `text_editor_dialog.py` sabit `'dwnld'` yerine `get_subfolder_path(..., 'download')` kullanacak şekilde güncellendi.

---

## 💾 Atomik Dosya Yazımı ve Geri Alınabilir Silme

- **Atomik Dosya Yazma (`core/utils.py`):** `atomic_open`, `atomic_write_text` ve `atomic_write_json` (geçici `.atomic.tmp` dosya → `flush` + `os.fsync` → Windows `PermissionError` için 3 denemeli `os.replace`) eklendi. Çevrilmiş bölüm dosyaları, `translation_errors.json`, `terminology.json`, birleştirilmiş çıktılar, `config.ini`, `app_settings.json` ve `request_stats.json` / `request_count.json` yazmaları atomik hale getirildi. Çeviri başlangıcında 1 günden eski `*.atomic.tmp` artıkları temizlenir.
- **Geri Dönüşüm Kutusu ile Silme (`core/file_deletion.py`, `ui/file_table_interactions.py`, `main_window.py`):**
  - Dosya ve proje silme işlemleri `send2trash` ile geri dönüşüm kutusuna taşır; çöpe taşıma başarısız olursa kalıcı silme için ayrı onay ister.
  - Proje silindiğinde (ve aynı adla yeni proje açılmadan önce) projeye ait `project:<ad>:*` `keyring` kayıtları temizlenir.

---

## 📦 Bağımlılıklar ve Paketleme (`requirements.txt`, `setup.py`)

- **Yeni Bağımlılıklar:** `requirements.txt` içine `keyring>=25.0.0` ve `send2trash>=1.8.3` eklendi.
- **`cx_Freeze` (`setup.py`):** Yeni `core` modülleri ve kuruluysa `keyring`, `keyring.backends`, `keyring.backends.Windows`, `win32ctypes`, `send2trash` derleme yapılandırmasına dahil edildi.

> **Yükseltme Notu:** Kaynak koddan çalıştırıyorsanız `pip install -r requirements.txt` komutunu çalıştırın. Bir projeyi başka bir bilgisayara taşıdığınızda, kimlik bilgileri bilgisayara özel olduğu için API anahtarlarını **Proje Ayarları**'ndan yeniden girmeniz gerekir.
