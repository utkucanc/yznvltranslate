import datetime
import json
import os

from PySide6.QtCore import QObject, Signal

from logger import app_logger


def _get_export_separator() -> str:
    """app_settings.json'dan export_separator ayarını okur."""
    try:
        from core.app_paths import get_appconfigs_file
        settings_path = get_appconfigs_file("app_settings.json")
        if os.path.exists(settings_path):
            with open(settings_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            sep = data.get("export_separator", "")
            if sep:
                return sep
    except Exception as e:
        from logger import app_logger
        app_logger.debug(f'Birleştirme ayırıcı ayarı okunamadı: {type(e).__name__}')
    return "\n\n---BÖLÜM BAŞLANGICI---\n\n"


class MergingWorker(QObject):
    finished = Signal()
    error = Signal(str)
    progress = Signal(int, int)

    def __init__(self, files_to_merge, output_folder):
        super().__init__()
        self.files_to_merge = files_to_merge
        self.output_folder = output_folder
        self.is_running = True
        self.skipped_count = 0

    def run(self):
        if not self.files_to_merge:
            self.error.emit("Birleştirilecek dosya seçilmedi.")
            self.finished.emit()
            return

        from core.translation_error_utils import filter_valid_translated_files
        valid_files, self.skipped_count = filter_valid_translated_files(self.files_to_merge)
        if self.skipped_count > 0:
            app_logger.warning(f"Birleştirme: {self.skipped_count} hatalı/işaretçili dosya atlandı.")
        if not valid_files:
            self.error.emit(f"Birleştirilecek geçerli dosya bulunamadı ({self.skipped_count} hatalı dosya atlandı).")
            self.finished.emit()
            return

        separator = _get_export_separator()

        # Çıktı dosya adı: mevcut tarih ve saat
        timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        output_filename = f"merged_translation_{timestamp}.txt"
        output_filepath = os.path.join(self.output_folder, output_filename)

        try:
            from core.utils import atomic_open
            with atomic_open(output_filepath, 'w', encoding='utf-8') as outfile:
                for i, file_path in enumerate(valid_files):
                    if not self.is_running:
                        self.error.emit("Birleştirme işlemi kullanıcı tarafından durduruldu.")
                        break

                    try:
                        with open(file_path, 'r', encoding='utf-8') as infile:
                            content = infile.read()
                            outfile.write(separator)  # Bölümler arasına ayırıcı ekle
                            outfile.write(content)
                            
                    except Exception as e:
                        self.error.emit(f"'{os.path.basename(file_path)}' okunurken hata oluştu: {str(e)}")
                        # Hata olsa bile diğer dosyalara devam edilebilir
                    
                    self.progress.emit(i + 1, len(valid_files))
            
            if self.is_running:
                pass

        except Exception as e:
            self.error.emit(f"Birleştirme işlemi sırasında genel hata oluştu: {str(e)}")
        finally:
            self.finished.emit()

    def stop(self):
        self.is_running = False
