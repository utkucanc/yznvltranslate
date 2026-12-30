"""
new_project_dialog.py — Yeni Proje Oluştur diyaloğu (v2).

3-sütun tasarım (referans: novel_translator_pro2.py NewProjectDialog):
  Kolon 1: Temel Bilgiler (ad, link, maks sayfa/deneme, provider)
  Kolon 2: Proje Ayarları (Translation Style, model, workers slider, toggle'lar)
  Kolon 3: Gelişmiş (API Key, Prompt, MCP)


"""
import os

from PySide6.QtCore import Qt
from PySide6.QtGui import QIntValidator
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFormLayout,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSlider,
    QSpinBox,
    QTextEdit,
    QVBoxLayout,
)

from core.localization import tr, tr_log
from logger import app_logger

try:
    from dialogs import ApiKeyEditorDialog, MCPServerDialog, PromptEditorDialog
except ImportError:
    try:
        from ui.api_key_editor_dialog import ApiKeyEditorDialog
        from ui.mcp_server_dialog import MCPServerDialog
        from ui.prompt_editor_dialog import PromptEditorDialog
    except ImportError:
        ApiKeyEditorDialog = None
        PromptEditorDialog = None
        MCPServerDialog = None
from ui.dark_theme import (
    ACCENT_BLUE,
    ACCENT_ORANGE,
    BORDER,
    TEXT_DIM,
    TEXT_FAINT,
    TEXT_MAIN,
)


def get_config_path(subfolder: str) -> str:
    from core.app_paths import get_appconfigs_file
    path = get_appconfigs_file(subfolder)
    if not os.path.exists(path):
        os.makedirs(path)
    return path

def load_files_to_combo(combobox: QComboBox, subfolder: str):
    folder = get_config_path(subfolder)
    combobox.clear()
    combobox.addItem(tr('new_project.combo_select', 'Seçiniz...'), None)
    if os.path.exists(folder):
        files = sorted([f for f in os.listdir(folder) if f.endswith('.txt')])
        for f in files:
            file_path = os.path.join(folder, f)
            try:
                with open(file_path, 'r', encoding='utf-8') as fh:
                    content = fh.read().strip()
                combobox.addItem(f.replace('.txt', ''), content)
            except Exception as e:
                app_logger.debug(f'ComboBox metin dosyası okunamadı: {type(e).__name__}')

class ToggleSwitch(QCheckBox):

    def __init__(self, checked: bool=True):
        super().__init__()
        self.setChecked(checked)
        self.setObjectName('toggleSwitch')
        self.setFixedSize(38, 20)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

class NewProjectDialog(QDialog):

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr('new_project.window_title', 'Yeni Proje Oluştur'))
        self.setModal(True)
        self.setMinimumSize(1020, 660)
        self.resize(1060, 700)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        panel = QFrame()
        panel.setObjectName('card')
        outer.addWidget(panel)
        lay = QVBoxLayout(panel)
        lay.setContentsMargins(24, 20, 24, 20)
        lay.setSpacing(16)
        header = QHBoxLayout()
        icon_lbl = QLabel('📁')
        icon_lbl.setStyleSheet(f'background:{ACCENT_BLUE}22; color:{ACCENT_BLUE}; border-radius:8px; font-size:16px; padding:6px 10px;')
        header.addWidget(icon_lbl)
        title_lbl = QLabel(tr('new_project.window_title', 'Yeni Proje Oluştur'))
        title_lbl.setStyleSheet(f'color:{TEXT_MAIN}; font-size:17px; font-weight:700;')
        header.addWidget(title_lbl)
        header.addStretch()
        close_btn = QPushButton('✕')
        close_btn.setObjectName('iconBtn')
        close_btn.clicked.connect(self.reject)
        header.addWidget(close_btn)
        lay.addLayout(header)
        cols = QHBoxLayout()
        cols.setSpacing(20)
        cols.addLayout(self._build_column1(), 1)
        cols.addWidget(self._vline())
        cols.addLayout(self._build_column2(), 1)
        cols.addWidget(self._vline())
        cols.addLayout(self._build_column3(), 1)
        lay.addLayout(cols, 1)
        footer = QHBoxLayout()
        footer.addStretch()
        cancel_btn = QPushButton(tr('new_project.btn_cancel', 'İptal'))
        cancel_btn.setObjectName('smallBtn')
        cancel_btn.clicked.connect(self.reject)
        create_btn = QPushButton('+  ' + tr('new_project.btn_create', 'Proje Oluştur'))
        create_btn.setObjectName('primaryBtn')
        create_btn.clicked.connect(self.accept)
        footer.addWidget(cancel_btn)
        footer.addWidget(create_btn)
        lay.addLayout(footer)

    def _build_column1(self) -> QVBoxLayout:
        col = QVBoxLayout()
        col.setSpacing(8)
        col.addWidget(self._section_title('1. ' + tr('new_project.col1_title', 'Temel Bilgiler')))
        col.addWidget(self._field_label(tr('new_project.label_project_name', 'Proje Adı')))
        self.projectNameInput = QLineEdit()
        self.projectNameInput.setPlaceholderText(tr('new_project_extra.placeholder_project_name', 'Proje adını girin...'))
        col.addWidget(self.projectNameInput)
        col.addWidget(self._field_label(tr('new_project.label_project_link', 'Proje Linki / URL')))
        self.projectLinkInput = QLineEdit()
        self.projectLinkInput.setPlaceholderText(tr('new_project_extra.placeholder_project_link', 'https://...'))
        col.addWidget(self.projectLinkInput)
        col.addWidget(self._field_label(tr('new_project.label_max_pages', 'Maksimum Sayfa (isteğe bağlı)')))
        self.maxPagesInput = QLineEdit()
        self.maxPagesInput.setValidator(QIntValidator(1, 999999))
        self.maxPagesInput.setPlaceholderText(tr('new_project_extra.placeholder_max_pages', 'Boş bırakın = sınırsız'))
        col.addWidget(self.maxPagesInput)
        col.addWidget(self._field_label(tr('new_project.label_max_retries', 'Maksimum Deneme')))
        self.maxRetriesInput = QSpinBox()
        self.maxRetriesInput.setMinimum(1)
        self.maxRetriesInput.setMaximum(20)
        self.maxRetriesInput.setValue(3)
        self.maxRetriesInput.setToolTip(tr('new_project_extra.tooltip_max_retries', 'API hatasında tekrar deneme sayısı'))
        col.addWidget(self.maxRetriesInput)
        col.addWidget(self._field_label(tr('project_settings.label_provider_select', 'Çeviri Sağlayıcısı')))
        self.provider_combo = QComboBox()
        self.provider_combo.addItem(tr('project_settings.provider_llm', 'Yapay Zeka (LLM / MCP)'), 'llm')
        self.provider_combo.addItem(tr('project_settings.provider_google', 'Google Translate (Ücretsiz)'), 'google')
        self.provider_combo.addItem(tr('project_settings.provider_yandex', 'Yandex Translate (Ücretsiz)'), 'yandex')
        self.provider_combo.addItem(tr('project_settings.provider_deepl', 'DeepL Translate (Ücretli)'), 'deepl')
        self.provider_combo.currentIndexChanged.connect(self.on_provider_changed)
        col.addWidget(self.provider_combo)
        self.deepl_api_group = QGroupBox(tr('project_settings.provider_deepl', 'DeepL API Key'))
        self.deepl_api_group_layout = QFormLayout(self.deepl_api_group)
        self.deepl_api_group_layout.addWidget(QLabel(tr('project_settings.provider_deepl', 'DeepL API Key')))
        self.deepl_api_key_input = QLineEdit()
        self.deepl_api_key_input.setPlaceholderText(tr('project_setting.provider_deepl_api_key_placeholder', 'DeepL API Key'))
        self.deepl_api_group_layout.addWidget(self.deepl_api_key_input)
        col.addWidget(self.deepl_api_group)
        self.yandex_api_group = QGroupBox(tr('project_settings.provider_yandex', 'Yandex API Key'))
        self.yandex_api_group_layout = QFormLayout(self.yandex_api_group)
        self.yandex_api_group_layout.addWidget(QLabel(tr('project_settings.provider_yandex', 'Yandex API Key')))
        self.yandex_api_key_input = QLineEdit()
        self.yandex_api_key_input.setPlaceholderText(tr('project_setting.provider_yandex_api_key_placeholder', 'Yandex API Key'))
        self.yandex_api_group_layout.addWidget(self.yandex_api_key_input)
        col.addWidget(self.yandex_api_group)
        prov = self.provider_combo.currentData()
        self.isllm = prov == 'llm'
        col.addStretch()
        return col

    def _build_column2(self) -> QVBoxLayout:
        col = QVBoxLayout()
        col.setSpacing(8)
        col.addWidget(self._section_title('2. ' + tr('new_project.col2_title', 'Proje Ayarları')))
        col.addWidget(self._field_label(tr('new_project.label_source_lang', 'Kaynak Dil')))
        self.source_lang_combo = QComboBox()
        _LANG_CODES = [
            ('en', tr('languages.en', 'İngilizce (en)')),
            ('ko', tr('languages.ko', 'Korece (ko)')),
            ('zh-cn', tr('languages.zh_cn', 'Çince Basitleştirilmiş (zh-cn)')),
            ('zh-tw', tr('languages.zh_tw', 'Çince Geleneksel (zh-tw)')),
            ('ja', tr('languages.ja', 'Japonca (ja)')),
            ('tr', tr('languages.tr', 'Türkçe (tr)')),
            ('de', tr('languages.de', 'Almanca (de)')),
            ('fr', tr('languages.fr', 'Fransızca (fr)')),
            ('es', tr('languages.es', 'İspanyolca (es)')),
        ]
        for code, label in _LANG_CODES:
            self.source_lang_combo.addItem(label, code)
        try:
            from ui.app_settings_dialog import load_app_settings
            default_src = load_app_settings().get('langdetect_source_lang', 'en')
        except Exception:
            default_src = 'en'
        all_codes = [self.source_lang_combo.itemData(i) for i in range(self.source_lang_combo.count())]
        idx = all_codes.index(default_src) if default_src in all_codes else 0
        self.source_lang_combo.setCurrentIndex(idx)
        col.addWidget(self.source_lang_combo)
        col.addWidget(self._field_label(tr('new_project.label_model', 'Varsayılan Model')))
        self.model_combo = QComboBox()
        self._populate_models()
        col.addWidget(self.model_combo)
        col.addWidget(self._hint_label(tr('new_project.model_exp', 'Proje ayarlarından daha sonra değiştirilebilir.')))
        workers_hdr = QHBoxLayout()
        workers_hdr.addWidget(self._field_label(tr('new_project.label_parallel_workers', 'Paralel Worker')))
        workers_hdr.addStretch()
        self._workers_val_lbl = QLabel('3')
        self._workers_val_lbl.setStyleSheet(f'color:{TEXT_MAIN}; font-size:12px; font-weight:700;')
        workers_hdr.addWidget(self._workers_val_lbl)
        col.addLayout(workers_hdr)
        self.workers_slider = QSlider(Qt.Orientation.Horizontal)
        self.workers_slider.setMinimum(1)
        self.workers_slider.setMaximum(10)
        self.workers_slider.setValue(3)
        self.workers_slider.valueChanged.connect(lambda v: self._workers_val_lbl.setText(str(v)))
        col.addWidget(self.workers_slider)
        self.minmax = QHBoxLayout()
        self.l1 = QLabel('1')
        self.l1.setStyleSheet(f'color:{TEXT_FAINT}; font-size:10px;')
        self.l2 = QLabel('10')
        self.l2.setStyleSheet(f'color:{TEXT_FAINT}; font-size:10px;')
        self.minmax.addWidget(self.l1)
        self.minmax.addStretch()
        self.minmax.addWidget(self.l2)
        col.addLayout(self.minmax)
        col.addWidget(self._hint_label('Öneri: Gemini için 3 (RPM: 11-12)'))
        col.addLayout(self._toggle_row('Batch Mode', 'Birden fazla bölümü tek istekte paketler (kota tasarrufu).', False))
        col.addLayout(self._toggle_row('Quality Check', 'Benzerlik kontrolü, dil tespiti ve CJK taraması.', True))
        col.addStretch()
        return col

    def _build_column3(self) -> QVBoxLayout:
        col = QVBoxLayout()
        col.setSpacing(8)
        col.addWidget(self._section_title('3. ' + tr('new_project.col3_title', 'Bağlantı & Gelişmiş')))
        col.addWidget(self._field_label(tr('new_project.label_api_key_select', 'API Key Seç')))
        key_row = QHBoxLayout()
        self.api_key_combo = QComboBox()
        self.api_key_combo.currentIndexChanged.connect(self.on_api_combo_changed)
        key_row.addWidget(self.api_key_combo, 1)
        if ApiKeyEditorDialog:
            self.edit_keys_btn = QPushButton(tr('app_settings.btn_edit', 'Düzenle'))
            self.edit_keys_btn.setObjectName('smallBtn')
            self.edit_keys_btn.setFixedWidth(60)
            self.edit_keys_btn.clicked.connect(self.open_key_editor)
            key_row.addWidget(self.edit_keys_btn)
        col.addLayout(key_row)
        col.addWidget(self._field_label(tr('new_project.label_selected_api_key', 'Seçili API Key')))
        self.api_key_input = QLineEdit()
        self.api_key_input.setPlaceholderText(tr('new_project.placeholder_api_key', 'Manuel giriş veya listeden seçin...'))
        self.api_key_input.setEchoMode(QLineEdit.EchoMode.Password)
        col.addWidget(self.api_key_input)
        col.addWidget(self._field_label(tr('new_project.label_prompt_select', 'Prompt Seç')))
        promt_row = QHBoxLayout()
        self.promt_combo = QComboBox()
        self.promt_combo.currentIndexChanged.connect(self.on_promt_combo_changed)
        promt_row.addWidget(self.promt_combo, 1)
        if PromptEditorDialog:
            self.edit_promt_btn = QPushButton(tr('app_settings.btn_edit', 'Düzenle'))
            self.edit_promt_btn.setObjectName('smallBtn')
            self.edit_promt_btn.setFixedWidth(60)
            self.edit_promt_btn.clicked.connect(self.open_promt_editor)
            promt_row.addWidget(self.edit_promt_btn)
        col.addLayout(promt_row)
        col.addWidget(self._field_label(tr('new_project.label_prompt_content', 'Prompt İçeriği')))
        self.startpromtinput = QTextEdit()
        self.startpromtinput.setPlaceholderText("Seçilen veya manuel girilen prompt metni buraya gelecek...\n(Prompt seçerek veya Prompt Editörü'nden seçebilirsiniz)")
        self.startpromtinput.setMinimumHeight(110)
        self.startpromtinput.setMaximumHeight(180)
        col.addWidget(self.startpromtinput)
        mcp_group = QGroupBox(tr('new_project.group_mcp', 'Yapay Zeka Kaynağı (MCP)'))
        mcp_lay = QVBoxLayout()
        self.use_custom_endpoint = QCheckBox(tr('new_project.checkbox_custom_mcp', 'Bu proje için özel bağlantı kullan'))
        mcp_lay.addWidget(self.use_custom_endpoint)
        ep_row = QHBoxLayout()
        self.endpoint_combo = QComboBox()
        self.endpoint_combo.setEnabled(False)
        self._load_endpoints()
        ep_row.addWidget(self.endpoint_combo, 1)
        if MCPServerDialog:
            self.mcp_manage_btn = QPushButton(tr('new_project.btn_mcp_manage', 'MCP Yönet'))
            self.mcp_manage_btn.setObjectName('smallBtn')
            self.mcp_manage_btn.setFixedWidth(100)
            self.mcp_manage_btn.clicked.connect(self.open_mcp_dialog)
            ep_row.addWidget(self.mcp_manage_btn)
        mcp_lay.addLayout(ep_row)
        mcp_group.setLayout(mcp_lay)
        self.use_custom_endpoint.toggled.connect(self.endpoint_combo.setEnabled)
        col.addWidget(mcp_group)
        col.addStretch()
        self.refresh_combos()
        self.on_provider_changed()
        return col

    def _section_title(self, text: str) -> QLabel:
        l = QLabel(text)
        l.setStyleSheet(f'color:{TEXT_MAIN}; font-size:13px; font-weight:700;')
        return l

    def _field_label(self, text: str) -> QLabel:
        l = QLabel(text)
        l.setStyleSheet(f'color:{TEXT_DIM}; font-size:11px;')
        return l

    def _hint_label(self, text: str) -> QLabel:
        l = QLabel(text)
        l.setWordWrap(True)
        l.setStyleSheet(f'color:{TEXT_FAINT}; font-size:10px;')
        return l

    def _vline(self) -> QFrame:
        v = QFrame()
        v.setFrameShape(QFrame.Shape.VLine)
        v.setStyleSheet(f'color: {BORDER};')
        return v

    def _toggle_row(self, title: str, sub: str, checked: bool) -> QVBoxLayout:
        row = QVBoxLayout()
        row.setSpacing(2)
        top = QHBoxLayout()
        t = QLabel(title)
        t.setStyleSheet(f'color:{TEXT_MAIN}; font-size:12px; font-weight:600;')
        top.addWidget(t)
        top.addStretch()
        sw = ToggleSwitch(checked)
        attr_name = title.lower().replace(' ', '_').replace('(', '').replace(')', '')
        setattr(self, f'_toggle_{attr_name}', sw)
        top.addWidget(sw)
        row.addLayout(top)
        hint = self._hint_label(sub)
        setattr(self, f'_hint_{attr_name}', hint)
        row.addWidget(hint)
        return row

    def on_provider_changed(self):
        prov = self.provider_combo.currentData()
        is_llm = prov == 'llm'
        isdeepl = prov == 'deepl'
        isyandex = prov == 'yandex'
        self.model_combo.setEnabled(is_llm)
        self.workers_slider.setEnabled(is_llm)
        self.minmax.setEnabled(is_llm)
        self.deepl_api_group.setVisible(isdeepl)
        self.yandex_api_group.setVisible(isyandex)
        try:
            from core.free_translators import load_free_translators_config
            free_cfg = load_free_translators_config()
            if isdeepl and (not self.deepl_api_key_input.text().strip()):
                if free_cfg.get('deepl_keys'):
                    self.deepl_api_key_input.setText(free_cfg['deepl_keys'][0])
            if isyandex and (not self.yandex_api_key_input.text().strip()):
                if free_cfg.get('yandex_keys'):
                    self.yandex_api_key_input.setText(free_cfg['yandex_keys'][0])
        except Exception as e:
            app_logger.debug(f'Ücretsiz çevirici anahtar ön-doldurma başarısız: {type(e).__name__}')
        if hasattr(self, '_toggle_batch_mode'):
            self._toggle_batch_mode.setEnabled(is_llm)
            if not is_llm:
                self._toggle_batch_mode.setChecked(False)
                msg = 'Batch Mode sadece LLM tabanlı sağlayıcılarda kullanılabilir'
                self._toggle_batch_mode.setToolTip(msg)
                if hasattr(self, '_hint_batch_mode'):
                    self._hint_batch_mode.setText(f'ℹ️ {msg}')
                    self._hint_batch_mode.setStyleSheet(f'color:{ACCENT_ORANGE}; font-size:10px;')
            else:
                self._toggle_batch_mode.setToolTip('')
                if hasattr(self, '_hint_batch_mode'):
                    self._hint_batch_mode.setText('Birden fazla bölümü tek istekte paketler (kota tasarrufu).')
                    self._hint_batch_mode.setStyleSheet(f'color:{TEXT_FAINT}; font-size:10px;')
        self.api_key_combo.setEnabled(is_llm)
        self.api_key_input.setEnabled(is_llm)
        if hasattr(self, 'edit_keys_btn'):
            self.edit_keys_btn.setEnabled(is_llm)
        self.promt_combo.setEnabled(is_llm)
        if hasattr(self, 'edit_promt_btn'):
            self.edit_promt_btn.setEnabled(is_llm)
        self.startpromtinput.setEnabled(is_llm)
        self.use_custom_endpoint.setEnabled(is_llm)
        self.endpoint_combo.setEnabled(is_llm and self.use_custom_endpoint.isChecked())
        if hasattr(self, 'mcp_manage_btn'):
            self.mcp_manage_btn.setEnabled(is_llm)

    def refresh_combos(self):
        load_files_to_combo(self.api_key_combo, 'APIKeys')
        load_files_to_combo(self.promt_combo, 'Promts')

    def on_api_combo_changed(self):
        data = self.api_key_combo.currentData()
        if data:
            self.api_key_input.setText(data)

    def on_promt_combo_changed(self):
        data = self.promt_combo.currentData()
        if data:
            self.startpromtinput.setText(data)

    def open_key_editor(self):
        if ApiKeyEditorDialog:
            dlg = ApiKeyEditorDialog(self)
            dlg.exec()
            self.refresh_combos()

    def _load_endpoints(self, selected_id=None):
        self.endpoint_combo.clear()
        self.endpoint_combo.addItem(tr('new_project.combo_global_endpoint', 'Global Aktif Endpoint'), None)
        try:
            from core.llm_provider import load_endpoints
            data = load_endpoints()
            for ep in data.get('endpoints', []):
                self.endpoint_combo.addItem(f"{ep['name']} ({ep['type']})", ep['id'])
                if selected_id and ep['id'] == selected_id:
                    self.endpoint_combo.setCurrentIndex(self.endpoint_combo.count() - 1)
        except Exception as e:
            app_logger.debug(f'MCP endpoint listesi yüklenemedi: {type(e).__name__}')

    def open_mcp_dialog(self):
        if MCPServerDialog:
            dlg = MCPServerDialog(self)
            dlg.exec()
            current_id = self.endpoint_combo.currentData()
            self._load_endpoints(current_id)

    def open_promt_editor(self):
        if PromptEditorDialog:
            dlg = PromptEditorDialog(self)
            dlg.exec()
            self.refresh_combos()

    def _populate_models(self):
        models = []
        try:
            from google import genai

            from core.llm_provider import load_api_keys
            from core.secret_store import get_secret, is_placeholder

            candidate_keys = []
            apikeys_dir = get_config_path('APIKeys')
            if os.path.exists(apikeys_dir):
                for kf in sorted(f for f in os.listdir(apikeys_dir) if f.endswith('.txt')):
                    name = kf[:-4]
                    val = get_secret(f'apikey:{name}')
                    if not val:
                        try:
                            with open(os.path.join(apikeys_dir, kf), 'r', encoding='utf-8') as f:
                                raw = f.read().strip()
                            if raw and not is_placeholder(raw):
                                val = raw
                        except Exception as e:
                            app_logger.debug(f'APIKeys klasörü okunamadı: {type(e).__name__}')
                    if val:
                        candidate_keys.append(val)

            mcp_dir = get_config_path('APIKeys/MCP')
            if os.path.exists(mcp_dir):
                for kf in sorted(f for f in os.listdir(mcp_dir) if f.endswith('.txt')):
                    candidate_keys.extend(load_api_keys(kf[:-4]))

            for k in candidate_keys:
                try:
                    client = genai.Client(api_key=k)
                    fetched = []
                    for m in client.models.list():
                        supported = getattr(m, 'supported_actions', []) or getattr(m, 'supported_generation_methods', [])
                        if not supported or 'generateContent' in supported:
                            name = m.name.replace('models/', '') if hasattr(m, 'name') and m.name else str(m)
                            if name and name not in fetched:
                                fetched.append(name)
                    if fetched:
                        models = fetched
                        break
                except Exception as e:
                    app_logger.debug(f'Gemini model listesi sorgulanamadı: {type(e).__name__}')
        except Exception as e:
            app_logger.debug(tr_log('ui.new_project_dialog', 561, f'Gemini model listesi alınırken uyarı: {e}'))
        if not models:
            models = ['gemini-2.5-flash', 'gemini-2.5-pro', 'gemini-2.0-flash', 'gemini-2.0-flash-lite', 'gemini-1.5-flash', 'gemini-1.5-pro']
        self.model_combo.clear()
        self.model_combo.addItems(models)

    def accept(self):
        from PySide6.QtWidgets import QMessageBox

        from core.validators import validate_project_name

        ok, reason = validate_project_name(self.projectNameInput.text())
        if not ok:
            QMessageBox.warning(
                self,
                tr('main_window.msg_project_invalid_name_title', 'Geçersiz Proje Adı'),
                reason,
            )
            return
        super().accept()

    def get_data(self):
        """
        Döndürür:
            (project_name, project_link, max_pages, max_retries,
             api_key, startpromt, api_key_name, mcp_endpoint_id, translation_provider,
             deepl_api, yandex_api, source_lang, batch_mode, quality_check)
        """
        max_pages_text = self.maxPagesInput.text()
        max_pages = int(max_pages_text) if max_pages_text.isdigit() else None
        api_key_name = self.api_key_combo.currentText()
        if api_key_name == tr('new_project.combo_select', 'Seçiniz...'):
            api_key_name = ''
        mcp_endpoint_id = None
        if self.use_custom_endpoint.isChecked():
            mcp_endpoint_id = self.endpoint_combo.currentData()
        batch_mode = self._toggle_batch_mode.isChecked() if hasattr(self, '_toggle_batch_mode') else False
        quality_check = self._toggle_quality_check.isChecked() if hasattr(self, '_toggle_quality_check') else True
        return (self.projectNameInput.text(), self.projectLinkInput.text(), max_pages, self.maxRetriesInput.value(), self.api_key_input.text(), self.startpromtinput.toPlainText(), api_key_name, mcp_endpoint_id, self.provider_combo.currentData(), self.deepl_api_key_input.text(), self.yandex_api_key_input.text(), self.source_lang_combo.currentData(), batch_mode, quality_check)