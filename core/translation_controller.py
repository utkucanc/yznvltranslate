"""
TranslationController — Çeviri işlemi iş mantığı kontrolcüsü.

Sorumluluklar:
  - Çeviri thread/worker oluşturma ve yaşam döngüsü yönetimi
  - Duraklatma / devam etme / durdurma mantığı
  - Çeviri bittiğinde shutdown kontrolü
"""
import configparser
import os

from PySide6.QtCore import QObject, Qt, QThread, QTimer
from PySide6.QtWidgets import QMessageBox

from core.localization import tr, tr_log
from core.path_resolver import get_project_dir, get_subfolder_path
from core.workers.translation_worker import TranslationWorker
from logger import app_logger


class TranslationController(QObject):
    """Çeviri işlemlerini yönetir."""

    def __init__(self, main_window):
        super().__init__()
        self.win = main_window
        self.thread = None
        self.worker = None
        self._has_error = False
        self._stopping = False
        self._pending_action = None
        self._stop_timeout_ms = 10000
        self._thread_done_connected = False
        self._stop_timer = QTimer()
        self._stop_timer.setSingleShot(True)
        self._stop_timer.timeout.connect(self._on_stop_timeout)
        self._refresh_timer = QTimer()
        self._refresh_timer.setSingleShot(True)
        self._refresh_timer.timeout.connect(self.win.update_file_list_from_selection)

    def _is_thread_alive(self):
        """QThread hâlâ geçerli ve çalışıyor mu? C++ deletion güvenli."""
        if self.thread is None:
            return False
        try:
            return self.thread.isRunning()
        except RuntimeError:
            self.thread = None
            self.worker = None
            return False

    def _cleanup(self):
        """Thread ve Worker referanslarını güvenle serbest bırakır."""
        self.thread = None
        self.worker = None
        self._has_error = False
        self._thread_done_connected = False

    def _start_stop_timer(self, timeout_ms: int):
        """Durdurma zaman aşımı sayacını başlatır."""
        self._stop_timer.start(timeout_ms)

    def _cancel_stop_timer(self):
        """Aktif durdurma zaman aşımı sayacını durdurur."""
        if self._stop_timer.isActive():
            self._stop_timer.stop()

    def _set_stopping_ui(self):
        """Düğmeleri ve durum etiketini 'Durduruluyor…' durumuna geçirir."""
        if hasattr(self.win, 'statusLabel'):
            self.win.statusLabel.setText(tr('translation_ctrl.status_stopping', 'Durum: Önceki çeviri durduruluyor...'))
        if hasattr(self.win, 'stopTranslationButton'):
            self.win.stopTranslationButton.setEnabled(False)
            self.win.stopTranslationButton.setText(tr('translation_ctrl.btn_stopping', 'Durduruluyor…'))
        if hasattr(self.win, 'translateButton'):
            self.win.translateButton.setEnabled(False)

    def _restore_stopping_ui(self):
        """Zaman aşımı sonrasında düğmeleri tekrar kullanılabilir duruma getirir."""
        if hasattr(self.win, 'stopTranslationButton'):
            self.win.stopTranslationButton.setText(tr('right_panel.btn_stop', '■  Çeviriyi Durdur'))
            self.win.stopTranslationButton.setEnabled(True)
        if hasattr(self.win, 'translateButton'):
            self.win.translateButton.setEnabled(True)

    def start(self):
        """Çeviri işlemini başlatır veya duraklatma/devam işlemini yönetir."""
        if self._stopping:
            return
        if self._is_thread_alive():
            self._toggle_pause()
            return
        if self.thread is not None:
            self._cleanup()
        current_item = self.win.project_list.currentItem()
        if not current_item:
            QMessageBox.warning(self.win, 'Proje Seçilmedi', 'Lütfen sol listeden bir proje seçin.')
            return
        from core.app_paths import get_data_root
        project_name = current_item.text()
        project_path = get_project_dir(get_data_root(), project_name)
        config_dir = get_subfolder_path(project_path, 'config')
        config_path = os.path.join(config_dir, 'config.ini')
        if not os.path.exists(config_path):
            QMessageBox.critical(self.win, 'Hata', f"'{project_name}' projesi için config.ini bulunamadı. API anahtarı okunamıyor.")
            return
        try:
            with open(config_path, 'r', encoding='utf-8') as f:
                self.win.config.read_file(f)
            from core.secret_store import missing_secret_reason, resolve_project_api_key
            translation_provider = self.win.config.get('API', 'translation_provider', fallback='llm')
            api_key = resolve_project_api_key(self.win.config, project_name, provider=translation_provider) or None
            api_key_name = self.win.config.get('API', 'api_key_name', fallback='Varsayılan')
            startpromt = self.win.config.get('Startpromt', 'startpromt', fallback=None)
            mcp_endpoint_id = self.win.config.get('MCP', 'endpoint_id', fallback=None)
            secret_reason = missing_secret_reason(self.win.config, project_name, provider=translation_provider)
            if secret_reason == 'placeholder_without_secret':
                QMessageBox.warning(
                    self.win,
                    tr('translation_ctrl.missing_keyring_title', 'API Anahtarı Bulunamadı'),
                    tr(
                        'translation_ctrl.missing_keyring_body',
                        "Bu projenin API anahtarı bu bilgisayarın kimlik bilgisi deposunda bulunamadı. Proje başka bir bilgisayardan taşınmış olabilir. Proje Ayarları'ndan anahtarı yeniden girin.",
                    ),
                )
                return
            if translation_provider == 'llm' and (not api_key) and (not mcp_endpoint_id):
                QMessageBox.critical(self.win, 'Yapılandırma Eksik', 'Seçili proje için API anahtarı veya MCP bağlantısı bulunamadı. Lütfen proje ayarlarından yapılandırın.')
                return
        except configparser.Error as e:
            QMessageBox.critical(self.win, 'Config Hatası', f'Config dosyası okunurken hata oluştu:\n{e}')
            return
        except Exception as e:
            QMessageBox.critical(self.win, 'Genel Hata', f'API anahtarı okunurken beklenmeyen bir hata oluştu:\n{e}')
            return
        input_folder = get_subfolder_path(project_path, 'download')
        output_folder = get_subfolder_path(project_path, 'translate', create=True)
        os.makedirs(output_folder, exist_ok=True)
        files_to_translate = [f for f in os.listdir(input_folder) if f.endswith('.txt')]
        if not files_to_translate:
            QMessageBox.information(self.win, 'Dosya Yok', 'İndirilenler klasöründe çevrilecek dosya bulunamadı.')
            return
        model_version = self.win.get_gemini_model_version()
        self._stop_existing(
            on_stopped=lambda: self._launch_translation(
                input_folder,
                output_folder,
                api_key,
                api_key_name,
                startpromt,
                model_version,
                project_path,
                mcp_endpoint_id,
                translation_provider,
                files_to_translate,
            )
        )

    def _launch_translation(
        self,
        input_folder,
        output_folder,
        api_key,
        api_key_name,
        startpromt,
        model_version,
        project_path,
        mcp_endpoint_id,
        translation_provider,
        files_to_translate,
    ):
        """Yeni çeviri işçisini oluşturur ve başlatır."""
        file_limit = None
        if self.win.limit_checkbox.isChecked():
            file_limit = self.win.limit_spinbox.value()
        max_retries = self.win.config.getint('ProjectInfo', 'max_retries', fallback=3)
        cache_enabled = self.win.config.getboolean('Features', 'cache_enabled', fallback=True)
        terminology_enabled = self.win.config.getboolean('Features', 'terminology_enabled', fallback=True)
        terminology_mode = self.win.config.get('Features', 'terminology_mode', fallback=None)
        auto_terminology_extraction = self.win.config.getboolean('Features', 'auto_terminology_extraction', fallback=True)
        async_enabled = self.win.config.getboolean('Features', 'async_enabled', fallback=False)
        async_threads = self.win.config.getint('Features', 'async_threads', fallback=3)
        batch_enabled = self.win.config.getboolean('Batch', 'batch_enabled', fallback=False)
        max_batch_chars = self.win.config.getint('Batch', 'max_batch_chars', fallback=33000)
        max_chapters_per_batch = self.win.config.getint('Batch', 'max_chapters_per_batch', fallback=5)
        source_lang = self.win.config.get('ProjectInfo', 'source_lang', fallback=None)
        if not source_lang:
            try:
                from ui.app_settings_dialog import load_app_settings
                source_lang = load_app_settings().get('langdetect_source_lang', 'en')
            except Exception:
                source_lang = 'en'
        api_timeout_seconds = self.win.config.getint('API', 'api_timeout_seconds', fallback=120)
        self.thread = QThread()
        self.worker = TranslationWorker(input_folder, output_folder, api_key, startpromt, model_version, file_limit=file_limit, max_retries=max_retries, project_path=project_path, cache_enabled=cache_enabled, terminology_enabled=terminology_enabled, endpoint_id=mcp_endpoint_id, async_enabled=async_enabled, async_threads=async_threads, batch_enabled=batch_enabled, max_batch_chars=max_batch_chars, max_chapters_per_batch=max_chapters_per_batch, source_lang=source_lang, translation_provider=translation_provider, api_timeout_seconds=api_timeout_seconds, terminology_mode=terminology_mode, auto_terminology_extraction=auto_terminology_extraction)
        self.worker.shutdown_on_finish = self.win.shutdown_checkbox.isChecked()
        self._has_error = False
        self.worker.moveToThread(self.thread)
        self.thread.started.connect(self.worker.run)
        self.worker.finished.connect(self.thread.quit)
        self.worker.finished.connect(self._on_finished, Qt.ConnectionType.QueuedConnection)
        self.worker.error.connect(self._on_error, Qt.ConnectionType.QueuedConnection)
        self.worker.quota_paused.connect(self._on_quota_paused, Qt.ConnectionType.QueuedConnection)
        self.worker.progress.connect(self._on_progress, Qt.ConnectionType.QueuedConnection)
        self.worker.request_made.connect(self._on_request_made, Qt.ConnectionType.QueuedConnection)
        self.thread.finished.connect(self._on_thread_done)
        self._thread_done_connected = True
        self.thread.start()
        self.win.mergeButton.setEnabled(False)
        self.win.errorCheckButton.setEnabled(False)
        self.win.projectSettingsButton.setEnabled(False)
        self.win.token_count_button.setEnabled(False)
        self.win.stopTranslationButton.setVisible(True)
        self.win.translateButton.setEnabled(True)
        self.win.translateButton.setText('Duraklat')
        self.win.translateButton.setStyleSheet('background-color: #FFC107; color: black; border-radius: 5px; padding: 10px;')
        self.win.progressBar.setValue(0)
        self.win.progressBar.setMaximum(len(files_to_translate))
        self.win.progressBar.setVisible(True)
        display_model = model_version
        if mcp_endpoint_id:
            try:
                from core.llm_provider import load_endpoints
                eps = load_endpoints().get('endpoints', [])
                for ep in eps:
                    if ep['id'] == mcp_endpoint_id:
                        display_model = f"{ep['name']} ({ep['model_id']})"
                        api_key_name = ep['type']
                        break
            except Exception as e:
                from logger import app_logger
                app_logger.debug(f'Endpoint model adı okunamadı: {type(e).__name__}')
        if translation_provider != 'llm' and self.worker.terminology_mode == 'off':
            self.win.statusLabel.setText(f'Durum: Çeviri başlatıldı... ({display_model} — klasik yolda terminoloji kapalı)')
        else:
            self.win.statusLabel.setText(f'Durum: Çeviri başlatıldı... (Model: {display_model})')
        self.win._current_model = display_model
        self.win._current_api_name = api_key_name
        self.win._current_status = 'Çeviri yapılıyor'
        self.win.update_status_bar()

    def _toggle_pause(self):
        if self.worker.is_paused:
            self.worker.resume()
            self.win.translateButton.setText('Duraklat')
            self.win.translateButton.setStyleSheet('background-color: #FFC107; color: black; border-radius: 5px; padding: 10px;')
            self.win.statusLabel.setText('Durum: Çeviriye devam ediliyor...')
        else:
            self.worker.pause()
            self.win.translateButton.setText('Devam Et')
            self.win.translateButton.setStyleSheet('background-color: #4CAF50; color: white; border-radius: 5px; padding: 10px;')
            self.win.statusLabel.setText('Durum: Çeviri duraklatıldı.')

    def _on_progress(self, current, total):
        self.win.progressBar.setValue(current)
        self.win.progressBar.setMaximum(total)
        self.win.statusLabel.setText(f'Durum: Çevriliyor... Dosya {current}/{total}')
        if not self._refresh_timer.isActive():
            self._refresh_timer.start(1000)

    def _on_request_made(self):
        self.win.request_counter_manager.increment(self.win._current_model, self.win._current_api_name)
        self.win.update_status_bar()

    def _restore_ui(self):
        """Çeviri bittikten sonra UI butonlarını sıfırlar."""
        self.win.translateButton.setEnabled(True)
        self.win.mergeButton.setEnabled(True)
        self.win.epubButton.setEnabled(True)
        self.win.projectSettingsButton.setEnabled(True)
        self.win.token_count_button.setEnabled(True)
        self.win.errorCheckButton.setEnabled(True)
        self.win.translateButton.setText('Seçilenleri Çevir')
        self.win.translateButton.setStyleSheet('background-color: #2196F3; color: white; border-radius: 5px; padding: 10px;')
        self.win.progressBar.setVisible(False)
        self.win.stopTranslationButton.setVisible(False)
        self.win.stopTranslationButton.setEnabled(True)
        self.win.stopTranslationButton.setText(tr('right_panel.btn_stop', '■  Çeviriyi Durdur'))

    def _on_thread_done(self):
        """QThread kapandığında (finished sinyali) referansları temizler ve bekleyen eylemi çalıştırır."""
        app_logger.info(tr_log('core.translation_controller', 231, 'TranslationController: QThread kapandı, referanslar temizleniyor.'))
        self._cancel_stop_timer()
        was_stopping = self._stopping
        self._stopping = False
        pending = self._pending_action
        self._pending_action = None
        self._cleanup()
        if was_stopping and pending is not None:
            pending()

    def _on_finished(self, shutdown_requested):
        if self._has_error:
            try:
                self.win.sync_database_if_exists()
                self.win.update_file_list_from_selection()
            except Exception as e:
                from logger import app_logger
                app_logger.debug(f'Hata sonrası arayüz senkronizasyonu başarısız: {type(e).__name__}')
            return
        translated_count = self.win.progressBar.value()
        self._restore_ui()
        self.win.statusLabel.setText('Durum: Hazır')
        self.win.sync_database_if_exists()
        self.win.update_file_list_from_selection()
        self.win._current_status = 'Hazır'
        self.win.update_status_bar()
        self.win._notify_translation_complete(translated_count)
        QTimer.singleShot(50, lambda : QMessageBox.information(self.win, 'Tamamlandı', 'Çeviri işlemi bitti.'))
        if shutdown_requested:

            def handle_shutdown():
                reply = QMessageBox.question(self.win, 'Bilgisayar Kapatılıyor', 'Çeviri tamamlandı. Bilgisayar 60 saniye içinde kapatılacak.\nİptal etmek istiyor musunuz?', QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No)
                if reply == QMessageBox.StandardButton.Yes:
                    self._cancel_shutdown()
                else:
                    self._shutdown_computer()
            QTimer.singleShot(100, handle_shutdown)

    def _on_quota_paused(self, message: str):
        self.win.translateButton.setText(tr('translation_ctrl.btn_resume', 'Devam Et'))
        self.win.translateButton.setStyleSheet('background-color: #2196F3; color: white; border-radius: 5px; padding: 10px;')
        self.win.statusLabel.setText(tr('translation_ctrl.status_quota_paused', 'Durum: Kota nedeniyle duraklatıldı'))
        QMessageBox.warning(
            self.win,
            tr('translation_ctrl.quota_paused_title', 'Kota Nedeniyle Duraklatıldı'),
            message,
        )

    def _on_error(self, message):
        self._has_error = True
        app_logger.error(tr_log('core.translation_controller', 275, f'TranslationController: Çeviri hatası sinyali alındı — {message}'))
        self._restore_ui()
        self.win.statusLabel.setText(f'Durum: Hata — {message[:80]}')
        self.win.sync_database_if_exists()
        self.win.update_file_list_from_selection()
        QTimer.singleShot(50, lambda : QMessageBox.critical(self.win, 'Çeviri Hatası', f'Bir hata oluştu:\n{message}'))

    def stop_translation(self):
        """Çeviriyi tamamen durdurur (UI onaylı)."""
        if self._stopping or not self._is_thread_alive():
            return
        reply = QMessageBox.question(
            self.win,
            tr('translation_ctrl.stop_dialog_title', 'Çeviriyi Durdur'),
            tr(
                'translation_ctrl.stop_dialog_body',
                'Çeviri işlemini durdurmak istediğinize emin misiniz?\nTüm çevrilen dosyalar korunacaktır.',
            ),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            def _after_stop():
                if hasattr(self.win, 'statusLabel'):
                    self.win.statusLabel.setText(tr('translation_ctrl.status_stopped', 'Durum: Çeviri durduruldu.'))
                self._restore_ui()

            self._stop_existing(on_stopped=_after_stop)

    def _shutdown_computer(self):
        from core.system_actions import schedule_shutdown
        ok, msg = schedule_shutdown(60)
        if not ok:
            QMessageBox.warning(self.win, tr('main_window.msg_structure_error_title', 'Hata'), msg)

    def _cancel_shutdown(self):
        from core.system_actions import cancel_shutdown
        ok, msg = cancel_shutdown()
        if not ok:
            QMessageBox.information(self.win, tr('system_actions.cancel_info_title', 'Kapatma İptali'), msg)

    def _stop_existing(self, on_stopped=None, timeout_ms: int = 10000) -> bool:
        """
        Çalışan bir çeviri varsa bloklamadan durdurma isteği gönderir ve
        thread'in finished sinyalinde `on_stopped` geri çağrısını çalıştırır.
        """
        if self._is_thread_alive():
            if self._stopping:
                return False
            self._stopping = True
            self._pending_action = on_stopped
            self._stop_timeout_ms = timeout_ms
            self._set_stopping_ui()
            if not self._thread_done_connected and hasattr(self.thread, 'finished'):
                self.thread.finished.connect(self._on_thread_done)
                self._thread_done_connected = True
            if self.worker:
                self.worker.stop()
            self.thread.quit()
            self._start_stop_timer(timeout_ms)
            return False
        self._cleanup()
        if on_stopped is not None:
            on_stopped()
        return True

    def _on_stop_timeout(self):
        """Durdurma zaman aşımı dolduğunda thread'i sonlandırmadan kullanıcıyı bilgilendirir."""
        if not self._stopping:
            return
        self._stopping = False
        self._pending_action = None
        if not self._is_thread_alive():
            self._cleanup()
            self._restore_ui()
            return
        self._restore_stopping_ui()
        app_logger.warning(tr_log('core.translation_controller', 260, f'Önceki çeviri thread\'i {self._stop_timeout_ms}ms içinde durdurulamadı.'))
        QMessageBox.warning(
            self.win,
            tr('translation_ctrl.stop_timeout_title', 'Durdurma Zaman Aşımı'),
            tr(
                'translation_ctrl.stop_timeout_body',
                'Önceki çeviri işlemi zamanında durdurulamadı. Lütfen birkaç saniye bekleyip tekrar deneyin.',
            ),
        )

    def is_running(self):
        return self._is_thread_alive()

    def stop(self):
        """Çeviriyi durdurur (closeEvent için)."""
        if self.worker:
            try:
                self.worker.stop()
            except RuntimeError:
                pass