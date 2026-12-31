import configparser
import os
import sys
import time

from ui.update_check_alert import UpdateCheckWorker
from version import __version__ as APP_VERSION
from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QFont, QIcon
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QSpinBox,
    QStackedWidget,
    QTableWidget,
    QVBoxLayout,
    QWidget,
    QDialog,
)

from core.app_paths import (
    copy_legacy_data_to_data_root,
    get_data_root,
    needs_frozen_data_migration,
)
from core.localization import tr, tr_log
from core.merge_controller import MergeController
from core.path_resolver import get_project_dir, get_subfolder_path
from core.process_controller import (
    ChapterCheckController,
    CleaningController,
    EpubController,
    ErrorCheckController,
    MLTerminologyController,
    SplitController,
)
from core.token_controller import TokenController
from core.translation_controller import TranslationController

# Kendi oluşturduğumuz modülleri içe aktarıyoruz
from dialogs import (
    ApiKeyEditorDialog,
    GeminiVersionDialog,
    MCPServerDialog,
    NewProjectDialog,
    ProjectSettingsDialog,
    PromptEditorDialog,
)
from logger import app_logger
from ui.api_stats_dialog import show_api_stats_dialog
from ui.app_settings_dialog import AppSettingsDialog, apply_theme, load_app_settings
from ui.connection_bar_builder import build_connection_bar
from ui.dashboard_page import (
    build_dashboard_page,
    update_dashboard_stats,
    update_project_files_footer,
)
from ui.file_table_interactions import FileTableInteractions
from ui.menu_bar_builder import build_menu_bar
from ui.project_page import build_project_page, refresh_project_details
from ui.request_counter_manager import RequestCounterManager
from ui.sidebar_builder import build_sidebar, update_sidebar_project_label
from ui.status_bar_manager import StatusBarManager
from ui.terminology_page import build_terminology_page, refresh_terminology_page
from ui.text_editor_page import build_text_editor_page, refresh_text_editor_page
from ui.toast_widget import _ToastWidget
from ui.archive_page import ArchivePage

def _load_project_settings_for_dialog(
    config: configparser.ConfigParser,
    config_path: str,
    project_name: str,
    gemini_version: str = "gemini-2.5-flash",
) -> dict:
    """Proje ayarları diyaloğu için config.ini'yi güvenli varsayılanlarla okur."""
    from core.lang_utils import DEFAULT_SOURCE_LANG

    data = {
        "project_link": "",
        "max_pages": None,
        "max_retries": 3,
        "api_key": "",
        "deepl_api": "",
        "yandex_api": "",
        "startpromt": "",
        "gemini_version": gemini_version,
        "mcp_endpoint_id": None,
        "cache_enabled": False,
        "terminology_enabled": True,
        "auto_terminology_extraction": True,
        "async_enabled": False,
        "async_threads": 3,
        "batch_enabled": False,
        "max_batch_chars": 33000,
        "max_chapters_per_batch": 3,
        "translation_provider": "llm",
        "source_lang": DEFAULT_SOURCE_LANG,
    }
    if os.path.exists(config_path):
        try:
            with open(config_path, "r", encoding="utf-8") as f:
                config.read_file(f)
            data["project_link"] = config.get("ProjectInfo", "link", fallback="")
            data["max_pages"] = config.getint("ProjectInfo", "max_pages", fallback=None)
            data["max_retries"] = config.getint("ProjectInfo", "max_retries", fallback=3)
            from core.secret_store import resolve_project_api_key
            data["api_key"] = resolve_project_api_key(config, project_name, provider="llm")
            data["deepl_api"] = resolve_project_api_key(config, project_name, provider="deepl")
            data["yandex_api"] = resolve_project_api_key(config, project_name, provider="yandex")
            data["startpromt"] = config.get("Startpromt", "startpromt", fallback="")
            data["mcp_endpoint_id"] = config.get("MCP", "endpoint_id", fallback=None)
            data["cache_enabled"] = config.getboolean("Features", "cache_enabled", fallback=False)
            data["terminology_enabled"] = config.getboolean("Features", "terminology_enabled", fallback=True)
            data["auto_terminology_extraction"] = config.getboolean("Features", "auto_terminology_extraction", fallback=True)
            data["async_enabled"] = config.getboolean("Features", "async_enabled", fallback=False)
            data["async_threads"] = config.getint("Features", "async_threads", fallback=3)
            data["batch_enabled"] = config.getboolean("Batch", "batch_enabled", fallback=False)
            data["max_batch_chars"] = config.getint("Batch", "max_batch_chars", fallback=33000)
            data["max_chapters_per_batch"] = config.getint("Batch", "max_chapters_per_batch", fallback=3)
            data["translation_provider"] = config.get("API", "translation_provider", fallback="llm")
            raw_source_lang = config.get("ProjectInfo", "source_lang", fallback="")
            data["source_lang"] = (raw_source_lang or "").strip() or DEFAULT_SOURCE_LANG
        except Exception:
            data["source_lang"] = DEFAULT_SOURCE_LANG
    return data


class MainWindow(QMainWindow):
    def __init__(self, startup_data: dict | None = None):
        t0 = time.perf_counter()
        super().__init__()
        self.startup_data = startup_data or {}
        self.setWindowTitle(tr("main_window.title", "Novel Çeviri Aracı V3.3.0"))
        self.setWindowIcon(QIcon("logo256.ico"))
        self.setGeometry(100, 100, 1440, 860)
        self.showMaximized()
        print(f"[MainWindow Init]: {time.perf_counter()-t0:.2f}s")
        # İstatistikler (status bar için)
        self.request_counter_manager = self.startup_data.get("request_counter_mgr") or RequestCounterManager()
        self._api_token_count = 0
        self._translation_speed = 0.0
        self._current_model = self.get_gemini_model_version()
        self._current_api_name = ""
        self._current_status = tr("right_panel.status_ready", "Hazır")
        self._ensure_app_structure()
        self.current_project_path = None
        self.config = configparser.ConfigParser()
        self.project_token_cache = {}
        print(f"[status bar]: {time.perf_counter()-t0:.2f}s")
        # Controller'ları oluştur
        self.translation_ctrl = TranslationController(self)
        self.merge_ctrl = MergeController(self)
        self.token_ctrl = TokenController(self)
        self.cleaning_ctrl = CleaningController(self)
        self.split_ctrl = SplitController(self)
        self.epub_ctrl = EpubController(self)
        self.error_check_ctrl = ErrorCheckController(self)
        self.chapter_check_ctrl = ChapterCheckController(self)
        self.ml_terminology_ctrl = MLTerminologyController(self)
        print(f"[controllers]: {time.perf_counter()-t0:.2f}s")
        # Kayıtlı temayı uygula
        app_settings = self.startup_data.get("app_settings") or load_app_settings()
        apply_theme(QApplication.instance(), app_settings.get("theme", "dark"))
        print(f"[theme]: {time.perf_counter()-t0:.2f}s")
        # -- UI oluştur ----------------------------------------------
        self.central_widget = QWidget()
        self.setCentralWidget(self.central_widget)
        self.outer_layout = QVBoxLayout(self.central_widget)
        self.outer_layout.setContentsMargins(0, 0, 0, 0)
        self.outer_layout.setSpacing(0)
        print(f"[UI Skeleton]: {time.perf_counter()-t0:.2f}s")
        # FileTableInteractions erken oluşturulmalı
        self.file_table_interactions = FileTableInteractions(self)
        print(f"[FileTableInteractions]: {time.perf_counter()-t0:.2f}s")
        # 1. Menü çubuğu
        build_menu_bar(self)
        print(f"[Menu Bar]: {time.perf_counter()-t0:.2f}s")
        # 2. Bağlantı çubuğu
        conn_bar = build_connection_bar(self)
        self.outer_layout.addWidget(conn_bar)
        print(f"[Connection Bar]: {time.perf_counter()-t0:.2f}s")
        # 3. Gövde: sidebar + stack
        body_layout = QHBoxLayout()
        body_layout.setContentsMargins(0, 0, 0, 0)
        body_layout.setSpacing(0)
        print(f"[Sidebar+stack Layout]: {time.perf_counter()-t0:.2f}s")
        # --- Mevcut widget'ları ÖNCE oluştur, sonra sayfalara göm ---
        self._init_shared_widgets()
        print(f"[Shared Widgets]: {time.perf_counter()-t0:.2f}s")

        # Sidebar
        sidebar = build_sidebar(self)
        body_layout.addWidget(sidebar)
        print(f"[Sidebar]: {time.perf_counter()-t0:.2f}s")
        # Stack
        self.main_stack = QStackedWidget()
        self.dashboard_page = build_dashboard_page(self)
        self.project_page = build_project_page(self)
        self.terminology_page = build_terminology_page(self)
        self.text_editor_page = build_text_editor_page(self)
        self.main_stack.addWidget(self.dashboard_page)     # index 0
        self.main_stack.addWidget(self.project_page)       # index 1
        self.main_stack.addWidget(self.terminology_page)   # index 2
        self.main_stack.addWidget(self.text_editor_page)   # index 3
        body_layout.addWidget(self.main_stack, 1)

        body_widget = QWidget()
        body_widget.setLayout(body_layout)
        self.outer_layout.addWidget(body_widget, 1)
        print(f"[Stack]: {time.perf_counter()-t0:.2f}s")
        # Tablo etkileşimlerini bağla
        self.file_table_interactions.setup()
        print(f"[File Table Interactions]: {time.perf_counter()-t0:.2f}s")
        # 4. Status bar
        self.status_bar_mgr = StatusBarManager(self)
        self.status_bar_mgr.create()
        print(f"[Status Bar]: {time.perf_counter()-t0:.2f}s")
        # Projeleri yükle
        self.load_existing_projects()
        print(f"[Load Projects]: {time.perf_counter()-t0:.2f}s")
        # Başlangıç durumları
        self.total_tokens_label.setVisible(False)
        self.total_original_tokens_label.setVisible(False)
        self.total_translated_tokens_label.setVisible(False)
        self.token_progress_bar.setVisible(False)
        self.token_count_button.setEnabled(False)
        print(f"[Initial States]: {time.perf_counter()-t0:.2f}s")
        # İlk aktif nav - açılışta Project sayfasını göster
        self.main_stack.setCurrentIndex(1)
        self.set_active_nav("Project")

        print(f"[Set Active Nav]: {time.perf_counter()-t0:.2f}s")
        # Sistem tray
        self._tray_icon = None
        self._setup_tray_icon()
        print(f"[Tray Icon]: {time.perf_counter()-t0:.2f}s")
        #Update Kontrol
        QTimer.singleShot(1500, self.start_update_check)
    # ------------------------------------------------------------------
    # Paylaşılan widget'lar - dashboard/project sayfaları bunları gömer
    # ------------------------------------------------------------------
    def start_update_check(self):
        self._update_worker = UpdateCheckWorker(APP_VERSION, self)
        self._update_worker.update_found.connect(self._on_update_found)
        self._update_worker.start()

    def _on_update_found(self, info: dict):
        msg = QMessageBox(self)
        msg.setIcon(QMessageBox.Icon.Information)
        msg.setWindowTitle("Yeni Sürüm Mevcut")
        msg.setText(
            f"Yeni bir sürüm yayınlandı: <b>{info['latest_version']}</b><br>"
            f"Mevcut sürümünüz: {info['current_version']}"
        )
        msg.setInformativeText("Sürüm sayfasını tarayıcıda açmak ister misiniz?")

        open_btn = msg.addButton("Sayfayı Aç", QMessageBox.ButtonRole.AcceptRole)
        msg.addButton("Daha Sonra", QMessageBox.ButtonRole.RejectRole)
        msg.exec()

        if msg.clickedButton() == open_btn:
            QDesktopServices.openUrl(QUrl(info["url"]))

    def _init_shared_widgets(self):
        """
        Tüm controller'ların `win.xxx` ile eriştiği widget'ları oluşturur.
        Bu widget'lar daha sonra dashboard/project sayfalarına yerleştirilir.
        Layout'a henüz eklenmez.
        """
        # -- Proje listesi --
        self.project_list = QListWidget()
        self.project_list.setFont(QFont("Segoe UI", 9))
        self.project_list.currentItemChanged.connect(self.update_file_list_from_selection)
        self.project_list.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

        # -- Proje arama --
        self.project_search_input = QLineEdit()
        self.project_search_input.setPlaceholderText(tr("main_window.search_project_placeholder", "🔍 Proje ara..."))
        self.project_search_input.textChanged.connect(self.file_table_interactions.filter_project_list)
        self.project_search_clear_btn = QPushButton("✕")
        self.project_search_clear_btn.setProperty("class", "btn-clear")
        self.project_search_clear_btn.setFixedSize(22, 22)
        self.project_search_clear_btn.setToolTip(tr("main_window.tooltip_clear_search", "Aramayı temizle"))
        self.project_search_clear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.project_search_clear_btn.clicked.connect(lambda: self.project_search_input.clear())

        # -- Dosya tablosu --
        self.file_search_input = QLineEdit()
        self.file_search_input.setPlaceholderText(tr("main_window.search_file_placeholder", "🔍 Dosya ara..."))
        self.file_search_input.textChanged.connect(self.file_table_interactions.filter_file_table)
        self.file_search_clear_btn = QPushButton("✕")
        self.file_search_clear_btn.setProperty("class", "btn-clear")
        self.file_search_clear_btn.setFixedSize(22, 22)
        self.file_search_clear_btn.setToolTip(tr("main_window.tooltip_clear_file_search", "Dosya aramasını temizle"))
        self.file_search_clear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.file_search_clear_btn.clicked.connect(lambda: self.file_search_input.clear())

        self.file_table = QTableWidget()
        self.file_table.setColumnCount(8)
        headers = [
            tr("main_window.table_header_check", "☑"),
            tr("main_window.table_header_original", "Orijinal"),
            tr("main_window.table_header_translated", "Çevrilen"),
            tr("main_window.table_header_date", "Tarih"),
            tr("main_window.table_header_size", "Boyut"),
            tr("main_window.table_header_status", "Durum"),
            tr("main_window.table_header_orig_token", "Orig.Token"),
            tr("main_window.table_header_trsl_token", "Trsl.Token"),
        ]
        self.file_table.setHorizontalHeaderLabels(headers)
        self.file_table.horizontalHeader().setFont(QFont("Segoe UI", 8))
        self.file_table.horizontalHeader().setDefaultSectionSize(80)
        for i, mode in enumerate([
            QHeaderView.ResizeMode.ResizeToContents,
            QHeaderView.ResizeMode.Stretch,
            QHeaderView.ResizeMode.Stretch,
            QHeaderView.ResizeMode.ResizeToContents,
            QHeaderView.ResizeMode.ResizeToContents,
            QHeaderView.ResizeMode.ResizeToContents,
            QHeaderView.ResizeMode.ResizeToContents,
            QHeaderView.ResizeMode.ResizeToContents,
        ]):
            self.file_table.horizontalHeader().setSectionResizeMode(i, mode)
        self.file_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.file_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.file_table.setAlternatingRowColors(True)
        self.file_table.verticalHeader().setDefaultSectionSize(26)
        self.file_table.verticalHeader().setVisible(True)



        # -- Butonlar --
        from PySide6.QtWidgets import QGraphicsDropShadowEffect

        def _glow(color, blur=18, oy=3):
            s = QGraphicsDropShadowEffect()
            s.setBlurRadius(blur)
            s.setOffset(0, oy)
            from PySide6.QtGui import QColor
            s.setColor(QColor(color))
            return s



        self.splitButton = QPushButton(tr("right_panel.btn_split", "✂  Toplu Bölüm Ekle"))
        self.splitButton.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold))
        self.splitButton.setObjectName("smallBtn")
        self.splitButton.setCursor(Qt.CursorShape.PointingHandCursor)
        self.splitButton.clicked.connect(self.start_split_process)

        self.translateButton = QPushButton(tr("right_panel.btn_translate", "🌐  Seçilenleri Çevir"))
        self.translateButton.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold))
        self.translateButton.setObjectName("primaryBtn")
        self.translateButton.setCursor(Qt.CursorShape.PointingHandCursor)
        self.translateButton.clicked.connect(self.start_translation_process)
        self.translateButton.setEnabled(False)

        self.limit_checkbox = QCheckBox(tr("right_panel.limit_translate", "Sayılı çevir"))
        self.limit_checkbox.setFont(QFont("Segoe UI", 8))
        self.limit_checkbox.setToolTip(tr("right_panel.limit_translate_tooltip", "İşaretlenirse sadece yandaki sayı kadar dosya çevrilip durur."))
        self.limit_spinbox = QSpinBox()
        self.limit_spinbox.setMinimum(1)
        self.limit_spinbox.setMaximum(99999)
        self.limit_spinbox.setValue(20)
        self.limit_spinbox.setEnabled(True)
        self.limit_spinbox.setFixedWidth(100)
        self.limit_checkbox.toggled.connect(self.limit_spinbox.setEnabled)

        self.shutdown_checkbox = QCheckBox(tr("right_panel.shutdown_on_complete", "⚡ Çeviri Bitince Kapat"))
        self.shutdown_checkbox.setFont(QFont("Segoe UI", 8))
        self.shutdown_checkbox.setToolTip(tr("right_panel.shutdown_on_complete_tooltip", "Çeviri tamamlanınca bilgisayarı ONAYSIZ kapar"))
        self.shutdown_checkbox.toggled.connect(self.on_shutdown_checkbox_toggled)

        self.mergeButton = QPushButton(tr("right_panel.btn_merge", "🔗  Seçili Çevirileri Birleştir"))
        self.mergeButton.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold))
        self.mergeButton.setObjectName("purpleBtn")
        self.mergeButton.setCursor(Qt.CursorShape.PointingHandCursor)
        self.mergeButton.clicked.connect(self.start_merging_process)
        self.mergeButton.setEnabled(False)

        self.stopTranslationButton = QPushButton(tr("right_panel.btn_stop", "■  Çeviriyi Durdur"))
        self.stopTranslationButton.setFont(QFont("Segoe UI", 8, QFont.Weight.Bold))
        self.stopTranslationButton.setObjectName("dangerBtn")
        self.stopTranslationButton.setCursor(Qt.CursorShape.PointingHandCursor)
        self.stopTranslationButton.clicked.connect(self.stop_translation_process)
        self.stopTranslationButton.setVisible(False)

        self.errorCheckButton = QPushButton(tr("right_panel.btn_error_check", "🔍  Çeviri Hata Kontrol"))
        self.errorCheckButton.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold))
        self.errorCheckButton.setObjectName("smallBtn")
        self.errorCheckButton.setCursor(Qt.CursorShape.PointingHandCursor)
        self.errorCheckButton.clicked.connect(self.start_error_check_process)
        self.errorCheckButton.setEnabled(False)

        self.epubButton = QPushButton(tr("right_panel.btn_epub", "📚  Seçilenleri EPUB Yap"))
        self.epubButton.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold))
        self.epubButton.setObjectName("smallBtn")
        self.epubButton.setCursor(Qt.CursorShape.PointingHandCursor)
        self.epubButton.clicked.connect(self.start_epub_process)
        self.epubButton.setEnabled(False)

        self.token_count_button = QPushButton(tr("right_panel.btn_token_count", "🔢  Token Say"))
        self.token_count_button.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold))
        self.token_count_button.setObjectName("smallBtn")
        self.token_count_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.token_count_button.clicked.connect(self.start_token_counting_manually)
        self.token_count_button.setEnabled(False)

        self.progressBar = QProgressBar()
        self.progressBar.setTextVisible(True)
        self.progressBar.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.progressBar.setVisible(False)
        self.progressBar.setFixedHeight(14)

        self.statusLabel = QLabel(tr("right_panel.status_prefix", "Durum: {}").format(tr("right_panel.status_ready", "Hazır")))
        self.statusLabel.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.statusLabel.setFont(QFont("Segoe UI", 10))
        self.statusLabel.setWordWrap(True)

        # Token etiketleri
        self.total_tokens_label = QLabel(tr("right_panel.label_total_tokens_short", "Toplam Token: {}").format(0))
        self.total_tokens_label.setFont(QFont("Segoe UI", 8))
        self.total_original_tokens_label = QLabel(tr("right_panel.label_original_tokens_short", "Orijinal Token: {}").format(0))
        self.total_original_tokens_label.setFont(QFont("Segoe UI", 8))
        self.total_translated_tokens_label = QLabel(tr("right_panel.label_translated_tokens_short", "Çevrilen Token: {}").format(0))
        self.total_translated_tokens_label.setFont(QFont("Segoe UI", 8))
        self.token_progress_bar = QProgressBar()
        self.token_progress_bar.setTextVisible(True)
        self.token_progress_bar.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.token_progress_bar.setVisible(False)
        self.token_progress_bar.setFixedHeight(10)

        self.selectHighlightedButton = QPushButton(tr("right_panel.btn_select_highlighted", "☑  Seç (Vurgulananları İşaretle)"))
        self.selectHighlightedButton.setFont(QFont("Segoe UI", 9))
        self.selectHighlightedButton.setObjectName("smallBtn")
        self.selectHighlightedButton.setCursor(Qt.CursorShape.PointingHandCursor)
        self.selectHighlightedButton.clicked.connect(self.mark_highlighted_rows_checked)

        self.generateTerminologyButton = QPushButton(tr("right_panel.btn_ai_terminology", "🤖  YZ İle Terminoloji Üret"))
        self.generateTerminologyButton.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold))
        self.generateTerminologyButton.setObjectName("purpleBtn")
        self.generateTerminologyButton.setCursor(Qt.CursorShape.PointingHandCursor)
        self.generateTerminologyButton.clicked.connect(self.start_ml_terminology_process)
        self.generateTerminologyButton.setEnabled(False)

        self.projectSettingsButton = QPushButton(tr("right_panel.btn_project_settings", "⚙  Proje Ayarları"))
        self.projectSettingsButton.setFont(QFont("Segoe UI", 9))
        self.projectSettingsButton.setObjectName("smallBtn")
        self.projectSettingsButton.setCursor(Qt.CursorShape.PointingHandCursor)
        self.projectSettingsButton.clicked.connect(self.open_project_settings_dialog)

        self.helpButton = QPushButton(tr("right_panel.btn_help", "❓  Yardım"))
        self.helpButton.setFont(QFont("Segoe UI", 9))
        self.helpButton.setObjectName("ghostBtn")
        self.helpButton.setCursor(Qt.CursorShape.PointingHandCursor)
        self.helpButton.clicked.connect(self.show_help_clicked)

        # workflowButton — bazı controller'lar kullanabilir
        self.workflowButton = QPushButton(tr("right_panel.btn_workflow", "🚀  Tam Otomatik İşlem"))
        self.workflowButton.setObjectName("primaryBtn")
        self.workflowButton.setCursor(Qt.CursorShape.PointingHandCursor)

    # ------------------------------------------------------------------
    # Navigasyon
    # ------------------------------------------------------------------

    def set_active_nav(self, name: str):
        """Sidebar'daki aktif butonu günceller."""
        if hasattr(self, 'nav_buttons'):
            for n, btn in self.nav_buttons.items():
                btn.set_active(n == name)

    def goto_terminology_page(self):
        refresh_terminology_page(self)
        if hasattr(self, 'main_stack'):
            self.main_stack.setCurrentIndex(2)
        self.set_active_nav("Terminology")

    def goto_text_editor_page(self, file_path: str | None = None):
        refresh_text_editor_page(self, target_file_path=file_path)
        if hasattr(self, 'main_stack'):
            self.main_stack.setCurrentIndex(3)
        self.set_active_nav("Text Editor")

    # ------------------------------------------------------------------
    # Uygulama Yapısı
    # ------------------------------------------------------------------

    def _maybe_migrate_frozen_data(self):
        """Dondurulmuş sürümde eski (exe yanı) veri varsa kullanıcıya sorup kopyalar."""
        try:
            should_ask, source_dir, target_dir = needs_frozen_data_migration()
            if not should_ask:
                return
            reply = QMessageBox.question(
                self,
                tr("main_window.msg_frozen_migration_title", "Eski Veriler Bulundu"),
                tr(
                    "main_window.msg_frozen_migration_body",
                    "Eski kurulum konumunda mevcut ayarlar veya projeler bulundu:\n{source}\n\n"
                    "Bunlar yeni kullanıcı veri klasörüne kopyalansın mı?\n{target}\n\n"
                    "(Eski dosyalar silinmez veya taşınmaz, yalnızca kopyalanır.)",
                ).format(source=source_dir, target=target_dir),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.Yes,
            )
            if reply == QMessageBox.StandardButton.Yes:
                result = copy_legacy_data_to_data_root(source_dir, target_dir)
                copied_str = ", ".join(result.get("copied", [])) or "—"
                app_logger.info(tr_log("main_window", 402, f"Eski veriler yeni veri klasörüne kopyalandı: {copied_str}"))
                QMessageBox.information(
                    self,
                    tr("main_window.msg_frozen_migration_done_title", "Kopyalama Tamamlandı"),
                    tr(
                        "main_window.msg_frozen_migration_done_body",
                        "Veriler başarıyla kopyalandı ({copied}).\nKonum: {target}",
                    ).format(copied=copied_str, target=target_dir),
                )
        except Exception as e:
            app_logger.warning(tr_log("main_window", 404, f"Eski veri kopyalama kontrolü başarısız: {e}"))

    def _ensure_app_structure(self):
        self._maybe_migrate_frozen_data()
        base_path = get_data_root()
        paths = [
            os.path.join(base_path, "AppConfigs"),
            os.path.join(base_path, "AppConfigs", "Promts"),
            os.path.join(base_path, "AppConfigs", "APIKeys"),
            os.path.join(base_path, "AppConfigs", "APIKeys", "MCP"),
            os.path.join(base_path, "AppConfigs", "themes"),
        ]
        try:
            for p in paths:
                if not os.path.exists(p):
                    os.makedirs(p)
        except Exception as e:
            QMessageBox.critical(self, tr("main_window.msg_structure_error_title", "Hata"), tr("main_window.msg_structure_error_body", "Klasör yapısı oluşturulamadı: {}").format(e))
        try:
            from core.theme_defaultCreate import ensure_default_themes
            ensure_default_themes(base_path)
        except Exception as e:
            app_logger.warning(tr_log('main_window', 409, f"Tema dosyaları oluşturulamadı: {e}"))
        mcp_file = os.path.join(base_path, "AppConfigs", "MCP_Endpoints.json")
        if not os.path.exists(mcp_file):
            try:
                from core.llm_provider import DEFAULT_ENDPOINTS, save_endpoints
                save_endpoints(DEFAULT_ENDPOINTS)
            except Exception as e:
                app_logger.warning(tr_log('main_window', 532, f'Varsayılan MCP_Endpoints.json oluşturulamadı: {type(e).__name__}'))

        if "secret_migration" not in self.startup_data:
            try:
                from core.secret_store import migrate_plaintext_secrets
                self.startup_data["secret_migration"] = migrate_plaintext_secrets(base_path)
            except Exception as e:
                app_logger.warning(tr_log('main_window', 419, f"API anahtarı göçü çalıştırılamadı: {e}"))

    def get_gemini_model_version(self):
        base_path = get_data_root()
        config_path = os.path.join(base_path, "AppConfigs", "GVersion.ini")
        config = configparser.ConfigParser()
        if os.path.exists(config_path):
            config.read(config_path)
            return config.get("Version", "model_name", fallback="gemini-2.5-flash")
        return "gemini-2.5-flash"

    # ------------------------------------------------------------------
    # Controller'lara yönlendirme
    # ------------------------------------------------------------------


    def start_split_process(self):          self.split_ctrl.start()
    def start_translation_process(self):    self.translation_ctrl.start()
    def stop_translation_process(self):     self.translation_ctrl.stop_translation()
    def start_merging_process(self):        self.merge_ctrl.start()
    def start_cleaning_process(self):       self.cleaning_ctrl.start()
    def start_epub_process(self):           self.epub_ctrl.start()
    def start_error_check_process(self):    self.error_check_ctrl.start()
    def start_chapter_check_process(self):  self.chapter_check_ctrl.start()
    def start_ml_terminology_process(self): self.ml_terminology_ctrl.start()
    def start_token_counting_manually(self):self.token_ctrl.start()
    def mark_highlighted_rows_checked(self):self.file_table_interactions.mark_highlighted_rows_checked()
    def show_api_stats_dialog(self):        show_api_stats_dialog(self)

    # ------------------------------------------------------------------
    # Diyalog Açma
    # ------------------------------------------------------------------

    def open_prompt_editor(self):
        PromptEditorDialog(self).exec()

    def open_apikey_editor(self):
        ApiKeyEditorDialog(self).exec()

    def open_gemini_version_dialog(self):
        GeminiVersionDialog(self).exec()

    def open_mcp_dialog(self):
        MCPServerDialog(self).exec()
        try:
            from ui.connection_bar_builder import _refresh_connection_bar
            _refresh_connection_bar(self)
        except Exception:  # noqa: S110  # ui
            pass

    def open_free_translators_dialog(self):
        from ui.free_translators_dialog import FreeTranslatorsDialog
        dlg = FreeTranslatorsDialog(self)
        dlg.exec()

    def open_app_settings_dialog(self):
        dialog = AppSettingsDialog(self)
        dialog.settings_changed.connect(self._on_app_settings_changed)
        dialog.exec()

    def open_theme_manager_dialog(self):
        from ui.theme_manager_dialog import ThemeManagerDialog
        current = load_app_settings().get("theme", "dark")
        dlg = ThemeManagerDialog(current_theme=current, parent=self)
        dlg.theme_applied.connect(self._on_theme_manager_default_changed)
        dlg.exec()

    def _on_theme_manager_default_changed(self, theme_name: str):
        apply_theme(QApplication.instance(), theme_name, force=True)
        app_logger.info(tr_log('main_window', 485, f"Tema Yöneticisinden tema uygulandı: {theme_name}"))

    def _on_app_settings_changed(self, settings: dict):
        apply_theme(QApplication.instance(), settings.get("theme", "dark"))
        app_logger.info(tr_log('main_window', 489, "Uygulama ayarları güncellendi."))

    # ------------------------------------------------------------------
    # Proje Yönetimi
    # ------------------------------------------------------------------

    def load_existing_projects(self):
        self.project_list.clear()
        projects = self.startup_data.get("projects") if hasattr(self, "startup_data") else None
        if projects is None:
            from core.project_manager import ProjectManager
            projects = ProjectManager(get_data_root()).list_projects()
        for proj in projects:
            self.project_list.addItem(proj)
        try:
            from ui.project_page import update_project_list_widgets
            update_project_list_widgets(self)
        except Exception:  # noqa: S110  # ui
            pass
        if self.project_list.count() > 0 and self.project_list.currentRow() < 0:
            self.project_list.blockSignals(True)
            self.project_list.setCurrentRow(0)
            self.project_list.blockSignals(False)
            QTimer.singleShot(0, self.update_file_list_from_selection)

    def new_project_clicked(self):
        dialog = NewProjectDialog(self)
        if dialog.exec():
            project_name, project_link, max_pages, max_retries, api_key, startpromt, api_key_name, mcp_endpoint_id, translation_provider, deepl_api, yandex_api, source_lang, batch_mode, quality_check = dialog.get_data()
            if not project_name or not project_link:
                QMessageBox.warning(self, tr("main_window.msg_project_missing_info_title", "Eksik Bilgi"), tr("main_window.msg_project_missing_info_body", "Proje adı ve linki boş bırakılamaz."))
                return
            from core.validators import validate_project_name
            ok_name, name_reason = validate_project_name(project_name)
            if not ok_name:
                QMessageBox.warning(self, tr("main_window.msg_project_invalid_name_title", "Geçersiz Proje Adı"), name_reason)
                return
            if not api_key and not mcp_endpoint_id and translation_provider == "llm":
                QMessageBox.warning(self, tr("main_window.msg_project_config_missing_title", "Yapılandırma Eksik"), tr("main_window.msg_api_mcp_reminder", "API veya MCP seçmeyi unutmayın"))
            if not deepl_api and translation_provider == "deepl":
                QMessageBox.warning(self, tr("main_window.msg_project_config_missing_title", "Yapılandırma Eksik"), tr("main_window.msg_project_config_missing_body", "Çeviri ve token sayımı için DeepL API anahtarı gereklidir."))
            if not yandex_api and translation_provider == "yandex":
                QMessageBox.warning(self, tr("main_window.msg_project_config_missing_title", "Yapılandırma Eksik"), tr("main_window.msg_project_config_missing_body", "Çeviri ve token sayımı için Yandex API anahtarı gereklidir."))
            try:
                base_path = get_project_dir(get_data_root(), project_name, create_if_new=True)
                if os.path.exists(base_path):
                    QMessageBox.warning(self, tr("main_window.msg_project_exists_title", "Hata"), tr("main_window.msg_project_exists_body", "'{}' adında bir proje zaten mevcut.").format(project_name))
                    return
                for folder in ["download", "translate", "completed", "config"]:
                    os.makedirs(os.path.join(base_path, folder), exist_ok=True)
                self.config["ProjectInfo"] = {"link": project_link, "source_lang": source_lang}
                if max_pages is not None:
                    self.config["ProjectInfo"]["max_pages"] = str(max_pages)
                self.config["ProjectInfo"]["max_retries"] = str(max_retries)
                from core.secret_store import (
                    delete_project_secrets,
                    store_project_api_keys,
                )
                delete_project_secrets(project_name)
                stored = store_project_api_keys(
                    project_name,
                    api_key=api_key,
                    api_key_name=api_key_name,
                    deepl_api=deepl_api,
                    yandex_api=yandex_api,
                )
                self.config["API"] = {
                    "gemini_api_key": stored["gemini_api_key"],
                    "api_key_name": api_key_name,
                    "translation_provider": translation_provider,
                    "deepl_api": stored["deepl_api"],
                    "yandex_api": stored["yandex_api"],
                }
                self.config["Startpromt"] = {"startpromt": startpromt}
                if not self.config.has_section("Settings"):
                    self.config.add_section("Settings")
                self.config["Settings"]["batch_mode"] = str(batch_mode).lower()
                self.config["Settings"]["quality_check"] = str(quality_check).lower()
                if mcp_endpoint_id:
                    self.config["MCP"] = {"endpoint_id": mcp_endpoint_id}
                elif "MCP" in self.config:
                    del self.config["MCP"]
                config_dir = get_subfolder_path(base_path, "config", create=True)
                config_path = os.path.join(config_dir, "config.ini")
                from core.utils import atomic_open
                with atomic_open(config_path, "w", encoding="utf-8") as configfile:
                    self.config.write(configfile)
                self.project_list.addItem(project_name)
                try:
                    from ui.project_page import update_project_list_widgets
                    update_project_list_widgets(self)
                except Exception:  # noqa: S110  # ui
                    pass
                QMessageBox.information(self, tr("main_window.msg_project_created_title", "Başarılı"), tr("main_window.msg_project_created_body", "'{}' projesi başarıyla oluşturuldu.").format(project_name))
                self.project_list.setCurrentItem(self.project_list.findItems(project_name, Qt.MatchFlag.MatchExactly)[0])
            except OSError as e:
                QMessageBox.critical(self, tr("main_window.msg_folder_error_title", "Dosya Hatası"), tr("main_window.msg_folder_error_body", "Dizin oluşturulurken bir hata oluştu:\n{}").format(e))
            except Exception as e:
                QMessageBox.critical(self, tr("main_window.msg_generic_error_title", "Genel Hata"), tr("main_window.msg_generic_error_body", "Proje oluşturulurken beklenmeyen bir hata oluştu:\n{}").format(e))

    def delete_project_clicked(self):
        current_item = self.project_list.currentItem()
        if not current_item:
            QMessageBox.warning(self, tr("main_window.msg_project_not_selected_title", "Proje Seçilmedi"), tr("main_window.msg_project_not_selected_body", "Lütfen silmek istediğiniz projeyi seçin."))
            return
        project_name = current_item.text()
        reply = QMessageBox.question(
            self,
            tr("main_window.msg_delete_project_confirm_title", "Proje Sil"),
            tr(
                "main_window.msg_delete_project_confirm_body",
                "'{}' projesi geri dönüşüm kutusuna taşınacak. Geri yüklerseniz API anahtarlarını Proje Ayarları'ndan yeniden girmeniz gerekir.",
            ).format(project_name),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return

        from core.file_deletion import delete_project_safe
        project_path = get_project_dir(get_data_root(), project_name)

        def _confirm_permanent(name, _path, exc):
            perm_reply = QMessageBox.question(
                self,
                tr("main_window.msg_delete_project_permanent_title", "Kalıcı Silme Onayı"),
                tr(
                    "main_window.msg_delete_project_permanent_body",
                    "'{name}' projesi geri dönüşüm kutusuna taşınamadı ({error}).\n\nKalıcı olarak silinsin mi? Bu işlem geri alınamaz.",
                ).format(name=name, error=exc),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            return perm_reply == QMessageBox.StandardButton.Yes

        ok, status, err = delete_project_safe(
            project_name,
            project_path,
            confirm_permanent=_confirm_permanent,
        )
        if status == "cancelled":
            return
        if ok:
            self.project_list.takeItem(self.project_list.row(current_item))
            QMessageBox.information(self, tr("main_window.msg_delete_project_success_title", "Başarılı"), tr("main_window.msg_delete_project_success_body", "'{}' projesi başarıyla silindi.").format(project_name))
            self.update_file_list_from_selection()
        else:
            QMessageBox.critical(self, tr("main_window.msg_delete_project_error_title", "Silme Hatası"), tr("main_window.msg_delete_project_error_body", "Proje silinirken bir hata oluştu:\n{}").format(err))

    def open_project_settings_dialog(self):
        current_item = self.project_list.currentItem()
        if not current_item:
            QMessageBox.warning(self, "Proje Seçilmedi", "Lütfen ayarlarını düzenlemek istediğiniz bir proje seçin.")
            return
        project_name = current_item.text()
        project_path = get_project_dir(get_data_root(), project_name)
        config_dir = get_subfolder_path(project_path, "config")
        config_path = os.path.join(config_dir, "config.ini")
        gemini_version = self.get_gemini_model_version()
        loaded = _load_project_settings_for_dialog(self.config, config_path, project_name, gemini_version)
        project_link = loaded["project_link"]
        max_pages = loaded["max_pages"]
        max_retries = loaded["max_retries"]
        api_key = loaded["api_key"]
        deepl_api = loaded["deepl_api"]
        yandex_api = loaded["yandex_api"]
        startpromt = loaded["startpromt"]
        mcp_endpoint_id = loaded["mcp_endpoint_id"]
        terminology_enabled = loaded["terminology_enabled"]
        auto_terminology_extraction = loaded["auto_terminology_extraction"]
        async_enabled = loaded["async_enabled"]
        async_threads = loaded["async_threads"]
        batch_enabled = loaded["batch_enabled"]
        max_batch_chars = loaded["max_batch_chars"]
        max_chapters_per_batch = loaded["max_chapters_per_batch"]
        translation_provider = loaded["translation_provider"]
        source_lang = loaded["source_lang"]
        self.max_retries = max_retries
        dialog = ProjectSettingsDialog(
            project_name, project_link, max_pages, api_key, startpromt, gemini_version,deepl_api,yandex_api, self,
            mcp_endpoint_id=mcp_endpoint_id, terminology_enabled=terminology_enabled,
            auto_terminology_extraction=auto_terminology_extraction,
            async_enabled=async_enabled,
            async_threads=async_threads, batch_enabled=batch_enabled,
            max_batch_chars=max_batch_chars, max_chapters_per_batch=max_chapters_per_batch,
            translation_provider=translation_provider, source_lang=source_lang
        )
        if dialog.exec():
            updated_data = dialog.get_data()
            try:
                if "ProjectInfo" not in self.config:
                    self.config["ProjectInfo"] = {}
                self.config["ProjectInfo"]["link"] = updated_data["link"]
                if updated_data.get("source_lang"):
                    self.config["ProjectInfo"]["source_lang"] = updated_data["source_lang"]
                if updated_data["max_pages"]:
                    self.config["ProjectInfo"]["max_pages"] = str(updated_data["max_pages"])
                else:
                    if "max_pages" in self.config["ProjectInfo"]:
                        del self.config["ProjectInfo"]["max_pages"]
                self.config["ProjectInfo"]["max_retries"] = str(updated_data["max_retries"])
                if "API" not in self.config:
                    self.config["API"] = {}
                from core.secret_store import store_project_api_keys
                stored = store_project_api_keys(
                    project_name,
                    api_key=updated_data["api_key"],
                    api_key_name=updated_data.get("api_key_name", ""),
                    deepl_api=updated_data["deepl_api"],
                    yandex_api=updated_data["yandex_api"],
                )
                self.config["API"]["gemini_api_key"] = stored["gemini_api_key"]
                self.config["API"]["deepl_api"] = stored["deepl_api"]
                self.config["API"]["yandex_api"] = stored["yandex_api"]
                if updated_data.get("api_key_name"):
                    self.config["API"]["api_key_name"] = updated_data["api_key_name"]
                if "Startpromt" not in self.config:
                    self.config["Startpromt"] = {}
                self.config["Startpromt"]["startpromt"] = updated_data["Startpromt"]
                if "MCP" not in self.config:
                    self.config["MCP"] = {}
                if updated_data.get("mcp_endpoint_id"):
                    self.config["MCP"]["endpoint_id"] = updated_data["mcp_endpoint_id"]
                elif "endpoint_id" in self.config["MCP"]:
                    del self.config["MCP"]["endpoint_id"]
                if "Features" not in self.config:
                    self.config["Features"] = {}
                self.config["Features"]["cache_enabled"] = str(updated_data.get("cache_enabled", True))
                self.config["Features"]["terminology_enabled"] = str(updated_data.get("terminology_enabled", True))
                self.config["Features"]["auto_terminology_extraction"] = str(updated_data.get("auto_terminology_extraction", True))
                self.config["Features"]["async_enabled"] = str(updated_data.get("async_enabled", False))
                self.config["Features"]["async_threads"] = str(updated_data.get("async_threads", 3))
                if "Batch" not in self.config:
                    self.config["Batch"] = {}
                self.config["Batch"]["batch_enabled"] = str(updated_data.get("batch_enabled", False))
                self.config["Batch"]["max_batch_chars"] = str(updated_data.get("max_batch_chars", 33000))
                self.config["Batch"]["max_chapters_per_batch"] = str(updated_data.get("max_chapters_per_batch", 5))
                self.config["API"]["translation_provider"] = updated_data.get("translation_provider", "llm")
                from core.utils import atomic_open
                with atomic_open(config_path, "w", encoding="utf-8") as configfile:
                    self.config.write(configfile)
                QMessageBox.information(self, tr("main_window.msg_settings_saved_title", "Ayarlar Kaydedildi"), tr("main_window.msg_settings_saved_body", "'{}' projesinin ayarları başarıyla kaydedildi.").format(project_name))
                self.update_file_list_from_selection()
                refresh_project_details(self)
            except Exception as e:
                QMessageBox.critical(self, tr("main_window.msg_settings_save_error_title", "Kaydetme Hatası"), tr("main_window.msg_settings_save_error_body", "Ayarlar kaydedilirken bir hata oluştu:\n{}").format(e))
    def archive_project_clicked(self):
        from core.path_resolver import get_appFolders_path

        data_root = get_data_root()
        archive_db_path = os.path.join(data_root, "AppConfigs", "archive.db")
        projects_root_dir = get_appFolders_path.prj()

        dialog = QDialog(self)
        dialog.setWindowTitle("Proje Arşivi")
        dialog.resize(900, 600)

        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(0, 0, 0, 0)

        def _get_active_project_name():
            item = self.project_list.currentItem()
            return item.text() if item else None

        def _refresh_projects():
            if hasattr(self, "startup_data") and isinstance(self.startup_data, dict):
                self.startup_data.pop("projects", None)
            self.load_existing_projects()

        page = ArchivePage(
            archive_db_path=archive_db_path,
            projects_root_dir=projects_root_dir,
            active_project_name_getter=_get_active_project_name,
            parent=dialog,
        )
        page.projects_changed.connect(_refresh_projects)

        layout.addWidget(page)
        dialog.exec()

    # ------------------------------------------------------------------
    # Dosya Listesi Güncelleme
    # ------------------------------------------------------------------

    def sync_database_if_exists(self):
        if not hasattr(self, "current_project_path") or not self.current_project_path:
            return
        try:
            from core.database_manager import DatabaseManager
            db_mgr = DatabaseManager(self.current_project_path)
            if db_mgr.db_exists():
                from core.file_list_manager import FileListManager
                legacy_flm = FileListManager(self.current_project_path)
                db_mgr.sync_directory_to_db(legacy_flm)
        except Exception as e:
            app_logger.error(tr_log('main_window', 701, f"UI DB Sync Hatası: {e}"))

    def refresh_ui_and_theme(self):
        import time
        t0 = time.perf_counter()
        self.setWindowTitle(tr("main_window.title", "Novel Çeviri Aracı V3.3.0"))
        if hasattr(self, "project_search_input"):
            self.project_search_input.setPlaceholderText(tr("main_window.search_project_placeholder", "🔍 Proje ara..."))
        if hasattr(self, "file_search_input"):
            self.file_search_input.setPlaceholderText(tr("main_window.search_file_placeholder", "🔍 Dosya ara..."))
        headers = [
            tr("main_window.table_header_check", "☑"),
            tr("main_window.table_header_original", "Orijinal"),
            tr("main_window.table_header_translated", "Çevrilen"),
            tr("main_window.table_header_date", "Tarih"),
            tr("main_window.table_header_size", "Boyut"),
            tr("main_window.table_header_status", "Durum"),
            tr("main_window.table_header_orig_token", "Orig.Token"),
            tr("main_window.table_header_trsl_token", "Trsl.Token"),
        ]
        self.file_table.setHorizontalHeaderLabels(headers)
        self.update_file_list_from_selection()
        self.update_rigt_panel()
        self.update_status_bar()
        self.update_menu_bar()
        app_settings = load_app_settings()
        apply_theme(QApplication.instance(), app_settings.get("theme", "dark"))
        t1 = time.perf_counter()
        app_logger.info(tr_log('main_window', 729, f"refresh_ui_and_theme tamamlandı (Süre: {(t1 - t0)*1000:.1f}ms)"))
        self.show_toast(tr("main_window.toast_ui_refreshed_title", "UI Yenilendi"), tr("main_window.toast_ui_refreshed_body", "Dosya listesi ve tema başarıyla yeniden yüklendi."))

    def update_rigt_panel(self):
        """Sağ panel widget metinlerini lokalizasyon ile günceller."""

        if hasattr(self, "translateButton"):
            self.translateButton.setText(tr("right_panel.btn_translate", "🌐  Seçilenleri Çevir"))
        if hasattr(self, "limit_checkbox"):
            self.limit_checkbox.setText(tr("right_panel.limit_translate", "Sayılı çevir"))
        if hasattr(self, "shutdown_checkbox"):
            self.shutdown_checkbox.setText(tr("right_panel.shutdown_on_complete", "⚡ Çeviri Bitince Kapat"))
        if hasattr(self, "mergeButton"):
            self.mergeButton.setText(tr("right_panel.btn_merge", "🔗  Seçili Çevirileri Birleştir"))
        if hasattr(self, "stopTranslationButton"):
            self.stopTranslationButton.setText(tr("right_panel.btn_stop", "■  Çeviriyi Durdur"))
        if hasattr(self, "errorCheckButton"):
            self.errorCheckButton.setText(tr("right_panel.btn_error_check", "🔍  Çeviri Hata Kontrol"))
        if hasattr(self, "epubButton"):
            self.epubButton.setText(tr("right_panel.btn_epub", "📚  Seçilenleri EPUB Yap"))
        if hasattr(self, "token_count_button"):
            self.token_count_button.setText(tr("right_panel.btn_token_count", "🔢  Token Say"))
        if hasattr(self, "statusLabel"):
            self.statusLabel.setText(tr("right_panel.status_prefix", "Durum: {}").format(self._current_status))
        if hasattr(self, "projectSettingsButton"):
            self.projectSettingsButton.setText(tr("right_panel.btn_project_settings", "⚙  Proje Ayarları"))
        if hasattr(self, "helpButton"):
            self.helpButton.setText(tr("right_panel.btn_help", "❓  Yardım"))
        if hasattr(self, "selectHighlightedButton"):
            self.selectHighlightedButton.setText(tr("right_panel.btn_select_highlighted", "☑  Seç (Vurgulananları İşaretle)"))
        if hasattr(self, "generateTerminologyButton"):
            self.generateTerminologyButton.setText(tr("right_panel.btn_ai_terminology", "🤖  YZ İle Terminoloji Üret"))

    def update_status_bar(self):
        if hasattr(self, "sb_refresh_btn"):
            self.sb_refresh_btn.setText(tr("status_bar.btn_refresh", "↻  UI Yenile"))
            self.sb_refresh_btn.setToolTip(tr("status_bar.btn_refresh_tooltip", "Dosya listesini yeniden yükle (UI Yenile)"))
        self.status_bar_mgr.update()

    def update_menu_bar(self):
        self.menuBar().clear()
        build_menu_bar(self)

    def update_file_list_from_selection(self):
        self.file_table.setRowCount(0)
        current_item = self.project_list.currentItem()

        # Sidebar aktif proje adını güncelle
        update_sidebar_project_label(self)

        if not current_item:
            self.current_project_path = None
            self.translateButton.setEnabled(False)
            self.splitButton.setEnabled(False)
            self.mergeButton.setEnabled(False)
            self.projectSettingsButton.setEnabled(False)
            self.selectHighlightedButton.setEnabled(False)
            if hasattr(self, "token_count_button"):
                self.token_count_button.setEnabled(False)
            if hasattr(self, "generateTerminologyButton"):
                self.generateTerminologyButton.setEnabled(False)
            if hasattr(self, "total_tokens_label"):
                self.total_tokens_label.setText(tr("right_panel.label_total_tokens_short", "Toplam Token: {}").format(0))
                self.total_original_tokens_label.setText(tr("right_panel.label_original_tokens_short", "Orijinal Token: {}").format(0))
                self.total_translated_tokens_label.setText(tr("right_panel.label_translated_tokens_short", "Çevrilen Token: {}").format(0))
                self.total_tokens_label.setVisible(False)
                self.total_original_tokens_label.setVisible(False)
                self.total_translated_tokens_label.setVisible(False)
            if hasattr(self, "token_progress_bar"):
                self.token_progress_bar.setVisible(False)
            update_project_files_footer(self)
            refresh_project_details(self)
            return

        project_name = current_item.text()
        self.current_project_path = get_project_dir(get_data_root(), project_name)
        self.translateButton.setEnabled(True)
        self.splitButton.setEnabled(True)
        self.mergeButton.setEnabled(True)
        self.epubButton.setEnabled(True)
        self.projectSettingsButton.setEnabled(True)
        self.selectHighlightedButton.setEnabled(True)
        if hasattr(self, "token_count_button"):
            self.token_count_button.setEnabled(True)
        if hasattr(self, "errorCheckButton"):
            self.errorCheckButton.setEnabled(True)
        if hasattr(self, "generateTerminologyButton"):
            self.generateTerminologyButton.setEnabled(True)

        from core.file_list_manager import FileListManager
        from ui.file_table_manager import FileTableManager
        manager = FileListManager(self.current_project_path)
        data = manager.get_file_list_data()
        table_manager = FileTableManager(self.file_table)
        table_manager.populate(data["sorted_entries"])

        if hasattr(self, "total_original_tokens_label"):
            self.total_original_tokens_label.setText(tr("main_window.label_total_original_tokens", "Toplam Orijinal Token: {}").format(self.project_token_cache.get("total_original_tokens", 0)))
            self.total_translated_tokens_label.setText(tr("main_window.label_total_translated_tokens", "Toplam Çevrilen Token: {}").format(self.project_token_cache.get("total_translated_tokens", 0)))
            self.total_tokens_label.setText(tr("main_window.label_total_tokens", "Toplam Token (Orijinal + Çevrilen): {}").format(self.project_token_cache.get("total_combined_tokens", 0)))
            self.total_tokens_label.setVisible(True)
            self.total_original_tokens_label.setVisible(True)
            self.total_translated_tokens_label.setVisible(True)
        if hasattr(self, "token_progress_bar"):
            self.token_progress_bar.setVisible(False)

        update_project_files_footer(self)
        refresh_project_details(self)
        update_dashboard_stats(self)
        refresh_terminology_page(self)
        refresh_text_editor_page(self)
        self._check_legacy_error_markers(self.current_project_path)

    def _check_legacy_error_markers(self, project_path: str):
        """Eski projelerdeki 'Çeviri hatası' işaretçili dosyaları tespit eder ve kullanıcıya sorar."""
        if not project_path:
            return
        if not hasattr(self, "_prompted_error_marker_projects"):
            self._prompted_error_marker_projects = set()
        if project_path in self._prompted_error_marker_projects:
            return
        self._prompted_error_marker_projects.add(project_path)

        from core.translation_error_utils import (
            find_legacy_error_marker_files,
            requeue_error_marker_files,
        )
        markers = find_legacy_error_marker_files(project_path)
        if not markers:
            return

        reply = QMessageBox.question(
            self,
            tr("main_window.legacy_error_markers_title", "Hatalı Çeviri Dosyaları Tespit Edildi"),
            tr(
                "main_window.legacy_error_markers_body",
                "Bu projede 'Çeviri hatası' işaretçisi içeren {count} adet eski çeviri dosyası bulundu.\n\n"
                "Bunları yeniden çeviri kuyruğuna almak ister misiniz? (Hayır derseniz dosyalara dokunulmaz.)",
            ).format(count=len(markers)),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            requeued = requeue_error_marker_files(project_path, markers)
            if requeued > 0:
                self.refresh_file_list_with_os_scan()

    def refresh_file_list_with_os_scan(self):
        """Kullanıcı yenileme butonuna bastığında çalışır: os.listdir ile canlı tarama yapar, DB'yi günceller ve UI'ı yeniler."""
        if not self.current_project_path:
            return
        from core.file_list_manager import FileListManager
        from ui.dashboard_page import (
            update_dashboard_stats,
            update_project_files_footer,
        )
        from ui.file_table_manager import FileTableManager
        from ui.project_page import refresh_project_details

        manager = FileListManager(self.current_project_path)
        data = manager.force_rescan_and_sync_db()
        table_manager = FileTableManager(self.file_table)
        table_manager.populate(data["sorted_entries"])

        update_project_files_footer(self)
        refresh_project_details(self)
        update_dashboard_stats(self)

        self.show_toast(tr("main_window.toast_rescan_success_title", "Tablo Yenilendi"),
                        tr("main_window.toast_rescan_success_body", "Dosyalar diskten canlı taranarak veritabanı güncellendi."))

    # ------------------------------------------------------------------
    # UI Yardımcıları (controller'lar tarafından kullanılır)
    # ------------------------------------------------------------------

    def _set_ui_state_on_process_start(self, button, text, bg_color, text_color, max_progress, status_text):
        self.splitButton.setEnabled(False)
        self.translateButton.setEnabled(False)
        self.mergeButton.setEnabled(False)
        self.projectSettingsButton.setEnabled(False)
        self.selectHighlightedButton.setEnabled(False)
        self.token_count_button.setEnabled(False)
        self.errorCheckButton.setEnabled(False)
        self.generateTerminologyButton.setEnabled(False)
        button.setEnabled(False)
        button.setText(text)
        button.setStyleSheet(f"background-color: {bg_color}; color: {text_color}; border-radius: 5px; padding: 10px;")
        self.progressBar.setValue(0)
        self.progressBar.setMaximum(max_progress)
        self.progressBar.setVisible(True)
        self.statusLabel.setText(status_text)
        self.total_tokens_label.setVisible(False)
        self.total_original_tokens_label.setVisible(False)
        self.total_translated_tokens_label.setVisible(False)
        self.token_progress_bar.setVisible(False)

    def _set_ui_state_on_process_end(self, button, text, bg_color, text_color, status_text):
        self.splitButton.setEnabled(True)
        self.translateButton.setEnabled(True)
        self.mergeButton.setEnabled(True)
        self.epubButton.setEnabled(True)
        self.projectSettingsButton.setEnabled(True)
        self.selectHighlightedButton.setEnabled(True)
        self.token_count_button.setEnabled(True)
        self.errorCheckButton.setEnabled(True)
        self.generateTerminologyButton.setEnabled(True)
        button.setEnabled(True)
        button.setText(text)
        button.setStyleSheet(f"background-color: {bg_color}; color: {text_color}; border-radius: 5px; padding: 10px;")
        self.progressBar.setVisible(False)
        self.statusLabel.setText(status_text)

    def _set_all_buttons_enabled_state(self, enabled: bool):
        self.translateButton.setEnabled(enabled)
        self.mergeButton.setEnabled(enabled)
        self.errorCheckButton.setEnabled(enabled)
        self.projectSettingsButton.setEnabled(enabled)
        self.selectHighlightedButton.setEnabled(enabled)
        self.token_count_button.setEnabled(enabled)

    def add_file_to_table(self, file_path, file_name):
        pass

    # ------------------------------------------------------------------
    # Yardımcı Metotlar
    # ------------------------------------------------------------------

    def on_shutdown_checkbox_toggled(self, checked):
        if checked:
            reply = QMessageBox.warning(self,
                tr("main_window.msg_shutdown_confirm_title", "Otomatik Kapatma"),
                tr("main_window.msg_shutdown_confirm_body", "İşlem bitince bilgisayar ONAYSIZ kapatılacak.\nDevam?"),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No)
            if reply == QMessageBox.StandardButton.No:
                self.shutdown_checkbox.blockSignals(True)
                self.shutdown_checkbox.setChecked(False)
                self.shutdown_checkbox.blockSignals(False)
    def limit_checkbox_toggled(self, checked):
        # Düzeltilecek!
        return
    def show_help_clicked(self):
        QDesktopServices.openUrl(QUrl("https://github.com/utkucanc/yznvltranslate"))

    def show_about_dialog(self):
        from version import __version__
        QMessageBox.about(self,
            tr("main_window.about_title", "Hakkında"),
            tr("main_window.about_text",
               "Novel Çeviri Aracı.\n\n"
               "Bu uygulama UtkuCanC tarafından webnovel çevirilerini yapay zeka desteği ile çevirisininin yapılması amacıyla geliştirilmiştir.\n\n"
               "Sürüm: {version}\n\n"
               "Geliştirici: UtkuCanC\n").format(version=__version__))

    # ------------------------------------------------------------------
    # Toast Bildirimi
    # ------------------------------------------------------------------

    def _setup_tray_icon(self):
        try:
            from PySide6.QtWidgets import QSystemTrayIcon
            if QSystemTrayIcon.isSystemTrayAvailable():
                self._tray_icon = QSystemTrayIcon(self)
                icon = QIcon("logo256.ico") if os.path.exists("logo256.ico") else QIcon()
                self._tray_icon.setIcon(icon)
                self._tray_icon.activated.connect(self._on_tray_activated)
                self._tray_icon.show()
        except Exception as e:
            app_logger.warning(tr_log('main_window', 956, f"Tray ikon kurulamadı: {e}"))

    def _on_tray_activated(self, reason):
        from PySide6.QtWidgets import QSystemTrayIcon
        if reason == QSystemTrayIcon.ActivationReason.DoubleClick:
            self.showNormal()
            self.activateWindow()
            self.raise_()

    def show_toast(self, title: str, message: str):
        try:
            settings = load_app_settings()
            if not settings.get("notifications_enabled", True):
                return
            toast = _ToastWidget(title, message, parent=None)
            toast.show_toast()
            app_logger.info(tr_log('main_window', 972, f"Toast bildirimi gösterildi: {title} — {message}"))
        except Exception as e:
            app_logger.debug(tr_log('main_window', 974, f"Toast gösterilemedi: {e}"))

    def _notify_translation_complete(self, total_files: int):
        self.show_toast(
            tr("main_window.toast_translation_complete_title", "✅ Çeviri Tamamlandı"),
            tr("main_window.toast_translation_complete_body", "{} dosya başarıyla çevrildi.").format(total_files)
        )

    # ------------------------------------------------------------------
    # Kapatma
    # ------------------------------------------------------------------

    def _get_shutdown_coordinator(self):
        if not hasattr(self, "_shutdown_coordinator") or self._shutdown_coordinator is None:
            from PySide6.QtCore import QTimer

            from core.shutdown_coordinator import GracefulShutdownCoordinator

            def _get_controllers():
                return [
                    self.translation_ctrl, self.cleaning_ctrl,
                    self.merge_ctrl, self.token_ctrl, self.chapter_check_ctrl,
                    self.epub_ctrl, self.error_check_ctrl, self.split_ctrl,
                    self.ml_terminology_ctrl,
                ]

            def _start_timer(timeout_ms, callback):
                timer = QTimer(self)
                timer.setSingleShot(True)
                timer.timeout.connect(callback)
                timer.start(timeout_ms)
                return timer

            def _stop_timer(timer):
                if timer is not None and timer.isActive():
                    timer.stop()

            def _confirm_stop():
                reply = QMessageBox.question(
                    self,
                    tr("main_window.shutdown_warning_title", "Uygulamayı Kapat"),
                    tr("main_window.shutdown_warning_body", "Devam eden işlemler var. Çıkmak istediğinizden emin misiniz? Tüm işlemler durdurulacaktır."),
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.No,
                )
                return reply == QMessageBox.StandardButton.Yes

            def _confirm_force_close():
                reply = QMessageBox.question(
                    self,
                    tr("main_window.shutdown_timeout_title", "Çeviri Durduruluyor…"),
                    tr(
                        "main_window.shutdown_timeout_body",
                        "Çeviri durduruluyor… Bazı işlemler henüz tamamlanmadı.\n\n"
                        "Beklemeye devam etmek ister misiniz, yoksa zorla kapatılsın mı?\n"
                        "(Atomik yazım sayesinde tamamlanmış dosyalar korunur.)",
                    ),
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.No,
                )
                return reply == QMessageBox.StandardButton.Yes

            self._shutdown_coordinator = GracefulShutdownCoordinator(
                _get_controllers,
                on_close=self.close,
                start_timer=_start_timer,
                stop_timer=_stop_timer,
                confirm_stop=_confirm_stop,
                confirm_force_close=_confirm_force_close,
                timeout_ms=5000,
            )
        return self._shutdown_coordinator

    def closeEvent(self, event):
        self._get_shutdown_coordinator().handle_close_event(event)


if __name__ == "__main__":
    app = QApplication(sys.argv)

    from core.startup_worker import StartupWorker
    from ui.splash_screen import CustomSplashScreen

    # Splash ekranını anında göster (beyaz ekran/donmayı önler)
    splash = CustomSplashScreen()
    splash.show()
    app.processEvents()

    # Arka planda açılış yüklemelerini çalıştır
    worker = StartupWorker()
    window = None

    def _on_startup_progress(msg):
        splash.set_status(msg)

    def _on_startup_finished(startup_data):
        global window
        window = MainWindow(startup_data=startup_data)
        window.show()
        window.activateWindow()
        window.raise_()
        splash.finish(window)

    worker.progress.connect(_on_startup_progress)
    worker.finished.connect(_on_startup_finished)
    worker.start()

    sys.exit(app.exec())
