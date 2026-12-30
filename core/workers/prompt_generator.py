"""
Prompt Generator (PromtGen) — Proje bazlı, hikayenin ruhuna ve terimlerine
en uygun çeviri promptunu otomatik olarak üreten yapay zeka asistanı.

3 prompt üretir:
  - Prompt A (Literal): Birebir çeviri odaklı
  - Prompt B (Natural): Doğal ve akıcı çeviri odaklı
  - Prompt C (Balanced): Dengeli çeviri

PromptGeneratorDialog:  PySide6 diyalog penceresi
"""
import configparser
import os

from PySide6.QtCore import QObject, Qt, QThread, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFileDialog,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QRadioButton,
    QSizePolicy,
    QSpinBox,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from core.localization import tr, tr_log
from logger import app_logger

MAX_EXAMPLE_PROMPT_CHARS = 4000
MAX_EXAMPLE_PROMPT_FILES = 3


def contains_secret_like_string(text: str) -> bool:
    """Metin içinde API anahtarı / gizli bilgi benzeri örüntü olup olmadığını denetler."""
    if not isinstance(text, str) or not text:
        return False
    from logger import _REDACT_PATTERNS
    return any(pattern.search(text) for pattern, _ in _REDACT_PATTERNS)


def _read_and_sanitize_example_prompt(
    filepath: str,
    max_chars: int = MAX_EXAMPLE_PROMPT_CHARS,
) -> tuple[str | None, bool]:
    """Örnek prompt dosyasını okur, gizli bilgi içeriyorsa reddeder ve uzunluğu sınırlar."""
    filename = os.path.basename(filepath)
    try:
        with open(filepath, 'r', encoding='utf-8') as fh:
            content = fh.read().strip()
    except Exception as e:
        app_logger.debug(f'Örnek prompt dosyası okunamadı: {type(e).__name__}')
        return (None, False)
    if not content:
        return (None, False)
    if contains_secret_like_string(content):
        app_logger.warning(f"Örnek prompt '{filename}' gizli anahtar benzeri veri içerdiği için bağlama eklenmedi.")
        return (None, True)
    if len(content) > max_chars:
        content = content[:max_chars]
        app_logger.info(f"Örnek prompt '{filename}' {max_chars} karakter sınırını aştığı için kısaltıldı.")
    label = os.path.splitext(filename)[0]
    return (f'--- {label} ---\n{content}', False)


class ContextBuilder:
    """Prompt üretimi için bağlam veri toplama."""

    def __init__(self, project_path: str, sample_count: int=2):
        self.project_path = project_path
        self.sample_count = sample_count
        self.last_skipped_secret_files: list[str] = []

    def get_saved_prompts(
        self,
        project_path: str | None = None,
        example_files: list[str] | None = None,
    ) -> str:
        """Yalnızca hedef projeye ait kayıtlı promptları ve kullanıcının seçtiği örnekleri toplar."""
        from core.app_paths import get_appconfigs_file
        from core.path_resolver import get_subfolder_path

        self.last_skipped_secret_files = []
        target_project = project_path or self.project_path
        project_name = os.path.basename(os.path.normpath(target_project)) if target_project else ''
        prefix = f'{project_name}_Prompt_' if project_name else ''

        candidate_files: list[str] = []
        seen_names: set[str] = set()

        if prefix:
            search_dirs = [
                get_subfolder_path(target_project, 'config'),
                get_appconfigs_file('Promts'),
            ]
            for folder in search_dirs:
                if not folder or not os.path.exists(folder):
                    continue
                for fname in sorted(os.listdir(folder)):
                    if fname.startswith(prefix) and fname.endswith('.txt') and fname not in seen_names:
                        seen_names.add(fname)
                        candidate_files.append(os.path.join(folder, fname))
                        if len(candidate_files) >= MAX_EXAMPLE_PROMPT_FILES:
                            break
                if len(candidate_files) >= MAX_EXAMPLE_PROMPT_FILES:
                    break

        if example_files:
            for fp in example_files[:MAX_EXAMPLE_PROMPT_FILES]:
                if fp and fp not in candidate_files and os.path.isfile(fp):
                    candidate_files.append(fp)

        prompts: list[str] = []
        for filepath in candidate_files:
            formatted, skipped_secret = _read_and_sanitize_example_prompt(filepath)
            if skipped_secret:
                self.last_skipped_secret_files.append(os.path.basename(filepath))
                continue
            if formatted:
                prompts.append(formatted)
        return '\n\n'.join(prompts)

    def get_wiki_content(self, wiki_text: str='') -> str:
        """Wiki metni varsa döndürür."""
        return wiki_text.strip() if wiki_text else ''

    def get_sample_chapters(self, token_limit: int | None=None) -> tuple[str, int]:
        """2+2+2 metodu ile bölüm örnekleri toplar. Token limiti aşılırsa durur."""
        if token_limit is None:
            try:
                import json as _json

                from core.app_paths import get_appconfigs_file
                _settings_file = get_appconfigs_file('app_settings.json')
                if os.path.exists(_settings_file):
                    with open(_settings_file, 'r', encoding='utf-8') as _f:
                        _settings = _json.load(_f)
                    token_limit = _settings.get('promt_generator_max_tokens', 40000)
                else:
                    token_limit = 40000
            except Exception:
                token_limit = 40000
            app_logger.info(tr_log('core.workers.prompt_generator', 71, f'Prompt Gen token limiti ayarlardan okundu: {token_limit}'))
        try:
            from core.workers.token_counter import get_local_token_count_approx
        except ImportError:

            def get_local_token_count_approx(text):
                return int(len(text) / 2.5)
        from core.path_resolver import get_subfolder_path
        dwnld_folder = get_subfolder_path(self.project_path, 'download')
        if not os.path.exists(dwnld_folder):
            return ('', 0)
        files = sorted([f for f in os.listdir(dwnld_folder) if f.endswith('.txt')])
        if not files:
            return ('', 0)
        n = self.sample_count
        total = len(files)
        selected = []
        selected.extend(files[:n])
        mid = total // 2
        mid_start = max(n, mid - n // 2)
        selected.extend(files[mid_start:mid_start + n])
        selected.extend(files[max(0, total - n):])
        seen = set()
        unique = []
        for f in selected:
            if f not in seen:
                seen.add(f)
                unique.append(f)
        samples = []
        acc_tokens = 0
        for f in unique:
            try:
                with open(os.path.join(dwnld_folder, f), 'r', encoding='utf-8') as fh:
                    content = fh.read()
                file_tokens = get_local_token_count_approx(content)
                if acc_tokens + file_tokens > token_limit and samples:
                    app_logger.info(tr_log('core.workers.prompt_generator', 112, f"Prompt örnekleme token limiti ({token_limit}) aşılacak, '{f}' atlandı."))
                    continue
                samples.append(f'--- {f} ---\n{content}')
                acc_tokens += file_tokens
            except Exception as e:
                app_logger.debug(f'Örnek bölüm dosyası okunamadı: {type(e).__name__}')
        return ('\n\n'.join(samples), acc_tokens)

    def build_context(
        self,
        wiki_text: str = '',
        example_files: list[str] | None = None,
    ) -> tuple[str, int]:
        """Tam bağlam metni oluşturur. (context, total_tokens) döndürür."""
        parts = []
        total_tokens = 0
        prompts = self.get_saved_prompts(self.project_path, example_files=example_files)
        if prompts:
            parts.append(f'## Kayıtlı Başarılı Çeviri Promptları:\n{prompts}')
        wiki = self.get_wiki_content(wiki_text)
        if wiki:
            parts.append(f'## Hikaye Wiki / Karakter ve Evren Bilgileri:\n{wiki}')
        (samples, sample_tokens) = self.get_sample_chapters()
        total_tokens += sample_tokens
        if samples:
            parts.append(f'## Hikaye Bölüm Örnekleri (Orijinal Dil):\n{samples}')
        return ('\n\n'.join(parts), total_tokens)

def _get_meta_prompt_template() -> str:
    """
    app_settings.json'daki prompt_gen_prompt_override boş değilse onu döndürür,
    boşsa locale'den gelen META_PROMPT_TEMPLATE varsayılanını kullanır.
    """
    try:
        import json as _json

        from core.app_paths import get_appconfigs_file
        _settings_file = get_appconfigs_file('app_settings.json')
        if os.path.exists(_settings_file):
            with open(_settings_file, 'r', encoding='utf-8') as _f:
                _data = _json.load(_f)
            override = _data.get('prompt_gen_prompt_override', '').strip()
            if override:
                return override
    except Exception as e:
        app_logger.debug(f'Prompt oluşturucu ayarı okunamadı: {type(e).__name__}')
    return tr('promt_generator.promt', 'deneme')
META_PROMPT_TEMPLATE = tr('promt_generator.promt', 'deneme')

class PromptGenWorker(QObject):
    """Arka planda prompt üretim işlemi."""
    finished = Signal(str)
    error = Signal(str)
    progress = Signal(str)

    def __init__(self, context: str, model_version: str='gemini-2.5-flash', api_key: str | None=None, endpoint_id: str | None=None):
        super().__init__()
        self.context = context
        self.model_version = model_version
        self.api_key = api_key
        self.endpoint_id = endpoint_id

    def run(self):
        try:
            self.progress.emit(tr('prompt_generator_dialog.progress_initializing', 'LLM sağlayıcı başlatılıyor...'))
            app_logger.info(tr_log('core.workers.prompt_generator', 183, 'LLM sağlayıcı başlatılıyor...'))
            from core.llm_provider import LLMProvider
            provider = None
            if self.endpoint_id:
                provider = LLMProvider(endpoint_id=self.endpoint_id)
            elif self.api_key:
                provider = LLMProvider(endpoint={'id': 'project_gemini', 'name': 'Proje Gemini', 'type': 'gemini', 'model_id': self.model_version, 'base_url': None, 'use_key_rotation': False, 'headers': {}}, api_key=self.api_key)
            if provider is None:
                provider = LLMProvider()
            info = provider.get_info()
            self.progress.emit(tr('prompt_generator_dialog.progress_generating', 'Prompt üretiliyor ({name} — {model_id})... Bu işlem 30-60 saniye sürebilir').format(name=info['name'], model_id=info['model_id']))
            app_logger.warning(tr_log('core.workers.prompt_generator', 210, f"Debug - Model: {info['name']} ({info['model_id']}) "))
            app_logger.info(tr_log('core.workers.prompt_generator', 211, f"Prompt üretiliyor ({info['name']} — {info['model_id']})... Bu işlem 30-60 saniye sürebilir"))
            full_prompt = _get_meta_prompt_template().format(context=self.context)
            result = provider.generate(full_prompt)
            self.finished.emit(result)
        except Exception as e:
            self.error.emit(tr('prompt_generator_dialog.error_generation', 'Prompt üretim hatası: {error}').format(error=str(e)))

def parse_generated_prompts(raw_text: str) -> dict:
    """LLM yanıtından 3 promptu ayrıştırır."""
    prompts = {'A': '', 'B': '', 'C': ''}
    try:
        if '===PROMPT_A===' in raw_text:
            parts = raw_text.split('===PROMPT_A===')
            if len(parts) > 1:
                rest = parts[1]
                if '===PROMPT_B===' in rest:
                    (a_part, rest) = rest.split('===PROMPT_B===', 1)
                    prompts['A'] = a_part.strip()
                    if '===PROMPT_C===' in rest:
                        (b_part, rest) = rest.split('===PROMPT_C===', 1)
                        prompts['B'] = b_part.strip()
                        if '===END===' in rest:
                            c_part = rest.split('===END===')[0]
                        else:
                            c_part = rest
                        prompts['C'] = c_part.strip()
    except Exception as e:
        app_logger.error(tr_log('core.workers.prompt_generator', 243, f'Prompt ayrıştırma hatası: {e}'))
        app_logger.error(tr_log('core.workers.prompt_generator', 244, f'Ayrıştırma hatası: {str(e)}'))
    if not any(prompts.values()):
        prompts['A'] = raw_text.strip()
        QMessageBox.information(None, tr('prompt_generator_dialog.msg_parse_fail_title', 'Ayırma Başarısız!'), tr('prompt_generator_dialog.msg_parse_fail_body', 'Prompt ayrıştırma başarısız, ham metin A promptuna kaydedildi.'))
        app_logger.error(tr_log('core.workers.prompt_generator', 250, 'Ayrıştırma başarısız, ham metin A promptuna kaydedildi.'))
    return prompts

class PromptGeneratorDialog(QDialog):
    """Prompt Generator UI penceresi."""

    def __init__(self, project_name: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr('prompt_generator_dialog.window_title', 'Prompt Generator — {project_name}').format(project_name=project_name))
        self.resize(800, 700)
        from core.app_paths import get_data_root
        from core.path_resolver import get_project_dir
        self.project_name = project_name
        self.project_path = get_project_dir(get_data_root(), project_name)
        self.generated_prompts = {'A': '', 'B': '', 'C': ''}
        self.selected_prompt = ''
        self._thread = None
        self._worker = None
        self._selected_example_files: list[str] = []
        layout = QVBoxLayout(self)
        layout.setSpacing(8)
        wiki_group = QGroupBox()
        wiki_group.setTitle('')
        wiki_layout = QVBoxLayout()
        wiki_layout.setSpacing(5)
        wiki_layout.setContentsMargins(8, 8, 8, 8)
        wiki_title = QLabel(f"{tr('prompt_generator_dialog.wiki_title', '📚  Wiki / Karakter Bilgileri')} <span style='color:#F9E2AF; font-size:9pt;'>{tr('prompt_generator_dialog.wiki_title_optional', '(OPSİYONEL — Boş bırakılabilir)')}</span>")
        wiki_title.setFont(QFont('Segoe UI', 11, QFont.Weight.Bold))
        wiki_title.setTextFormat(Qt.TextFormat.RichText)
        wiki_title.setStyleSheet('color: #89B4FA; margin-bottom: 4px;')
        wiki_layout.addWidget(wiki_title)
        self.wiki_edit = QTextEdit()
        self.wiki_edit.setPlaceholderText(tr('prompt_generator_dialog.wiki_placeholder', ''))
        self.wiki_edit.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.wiki_edit.setMinimumHeight(140)
        self.wiki_edit.setMaximumHeight(220)
        wiki_layout.addWidget(self.wiki_edit)
        wiki_group.setLayout(wiki_layout)
        layout.addWidget(wiki_group)
        sample_layout = QHBoxLayout()
        sample_layout.addWidget(QLabel(tr('prompt_generator_dialog.label_sample_count', 'Bölüm örnekleme sayısı (baştan/ortadan/sondan):')))
        self.sample_spin = QSpinBox()
        self.sample_spin.setMinimum(1)
        self.sample_spin.setMaximum(5)
        self.sample_spin.setValue(2)
        sample_layout.addWidget(self.sample_spin)
        sample_layout.addStretch()
        layout.addLayout(sample_layout)

        example_layout = QHBoxLayout()
        self.example_btn = QPushButton(tr('prompt_generator_dialog.btn_add_examples', '📄 Örnek prompt ekle (isteğe bağlı, en fazla 3)'))
        self.example_btn.clicked.connect(self._select_example_files)
        example_layout.addWidget(self.example_btn)
        self.example_clear_btn = QPushButton(tr('prompt_generator_dialog.btn_clear_examples', 'Temizle'))
        self.example_clear_btn.setVisible(False)
        self.example_clear_btn.clicked.connect(self._clear_example_files)
        example_layout.addWidget(self.example_clear_btn)
        self.example_label = QLabel(tr('prompt_generator_dialog.label_no_examples', 'Seçili örnek yok'))
        example_layout.addWidget(self.example_label)
        example_layout.addStretch()
        layout.addLayout(example_layout)

        self.generate_btn = QPushButton(tr('prompt_generator_dialog.btn_generate', '🚀 Prompt Üret (3 Varyant)'))
        self.generate_btn.setStyleSheet('background-color: #E91E63; color: white; font-weight: bold; padding: 12px; border-radius: 6px; font-size: 13pt;')
        self.generate_btn.clicked.connect(self.start_generation)
        layout.addWidget(self.generate_btn)
        self.progress_label = QLabel('')
        self.progress_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.progress_label)
        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 0)
        self.progress_bar.setVisible(False)
        layout.addWidget(self.progress_bar)
        self.tabs = QTabWidget()
        self.tabs.setVisible(False)
        self.prompt_edits = {}
        self.radio_buttons = {}
        labels = {
            'A': tr('prompt_generator_dialog.tab_label_a', '📖 Prompt A — Literal (Birebir)'),
            'B': tr('prompt_generator_dialog.tab_label_b', '💬 Prompt B — Natural (Doğal)'),
            'C': tr('prompt_generator_dialog.tab_label_c', '⚖️ Prompt C — Balanced (Dengeli)'),
        }
        for (key, label) in labels.items():
            tab = QWidget()
            tab_layout = QVBoxLayout(tab)
            radio = QRadioButton(tr('prompt_generator_dialog.radio_use_prompt', 'Bu promptu kullan ({key})').format(key=key))
            radio.setFont(QFont('Arial', 10, QFont.Weight.Bold))
            self.radio_buttons[key] = radio
            tab_layout.addWidget(radio)
            edit = QTextEdit()
            edit.setPlaceholderText(tr('prompt_generator_dialog.placeholder_prompt_not_generated', 'Prompt henüz üretilmedi...'))
            self.prompt_edits[key] = edit
            tab_layout.addWidget(edit)
            self.tabs.addTab(tab, label)
        self.radio_buttons['C'].setChecked(True)
        layout.addWidget(self.tabs)
        bottom_layout = QHBoxLayout()
        self.save_btn = QPushButton(tr('prompt_generator_dialog.btn_save_and_use', '💾 Seçileni Kaydet ve Kullan'))
        self.save_btn.setStyleSheet('background-color: #4CAF50; color: white; font-weight: bold; padding: 10px; border-radius: 5px;')
        self.save_btn.setVisible(False)
        self.save_btn.clicked.connect(self.save_and_use)
        bottom_layout.addWidget(self.save_btn)
        layout.addLayout(bottom_layout)

    def _select_example_files(self):
        """Kullanıcının isteğe bağlı örnek prompt dosyalarını (en fazla 3) seçmesini sağlar."""
        files, _ = QFileDialog.getOpenFileNames(
            self,
            tr('prompt_generator_dialog.dialog_select_examples_title', 'Örnek Prompt Seç (En fazla 3)'),
            '',
            tr('prompt_generator_dialog.dialog_select_examples_filter', 'Metin Dosyaları (*.txt);;Tüm Dosyalar (*)'),
        )
        if not files:
            return
        if len(files) > MAX_EXAMPLE_PROMPT_FILES:
            QMessageBox.information(
                self,
                tr('prompt_generator_dialog.msg_max_examples_title', 'Örnek Sınırı'),
                tr('prompt_generator_dialog.msg_max_examples_body', 'En fazla {limit} örnek dosya seçilebilir; ilk {limit} dosya kullanılacak.').format(limit=MAX_EXAMPLE_PROMPT_FILES),
            )
            files = files[:MAX_EXAMPLE_PROMPT_FILES]
        self._selected_example_files = list(files)
        names = ', '.join(os.path.basename(f) for f in self._selected_example_files)
        self.example_label.setText(names)
        self.example_clear_btn.setVisible(True)

    def _clear_example_files(self):
        """Seçili örnek prompt dosyalarını temizler."""
        self._selected_example_files = []
        self.example_label.setText(tr('prompt_generator_dialog.label_no_examples', 'Seçili örnek yok'))
        self.example_clear_btn.setVisible(False)

    def start_generation(self):
        """Prompt üretimini başlatır."""
        self.generate_btn.setEnabled(False)
        self.progress_bar.setVisible(True)
        self.progress_label.setText(tr('prompt_generator_dialog.progress_building_context', 'Bağlam derleniyor...'))
        app_logger.info(tr_log('core.workers.prompt_generator', 381, 'Bağlam derleniyor...'))
        QApplication.processEvents()
        builder = ContextBuilder(self.project_path, self.sample_spin.value())
        (context, total_tokens) = builder.build_context(
            self.wiki_edit.toPlainText(),
            example_files=self._selected_example_files,
        )
        if builder.last_skipped_secret_files:
            QMessageBox.warning(
                self,
                tr('prompt_generator_dialog.msg_secret_warning_title', 'Güvenlik Uyarısı'),
                tr(
                    'prompt_generator_dialog.msg_secret_warning_body',
                    'Seçilen bazı örnek dosyalar API anahtarı veya gizli bilgi benzeri metin içerdiği için bağlama eklenmedi:\n{files}',
                ).format(files=', '.join(builder.last_skipped_secret_files)),
            )
        if not context.strip():
            QMessageBox.warning(self, tr('prompt_generator_dialog.msg_no_context_title', 'Uyarı'), tr('prompt_generator_dialog.msg_no_context_body', 'Bağlam oluşturulamadı. Lütfen wiki bilgisi girin veya proje dosyalarını kontrol edin.'))
            app_logger.error(tr_log('core.workers.prompt_generator', 390, 'Bağlam oluşturulamadı. Lütfen wiki bilgisi girin veya proje dosyalarını kontrol edin.'))
            self.generate_btn.setEnabled(True)
            self.progress_bar.setVisible(False)
            self.progress_label.clear()
            return
        self.progress_label.setText(tr('prompt_generator_dialog.progress_sample_ready', '📊 Örneklem hazırlandı: ~{total_tokens} token. LLM bağlantısı kuruluyor...').format(total_tokens=f'{total_tokens:,}'))
        app_logger.info(tr_log('core.workers.prompt_generator', 398, f'📊 Örneklem hazırlandı: ~{total_tokens:,} token. LLM bağlantısı kuruluyor...'))
        import configparser
        model_version = 'gemini-2.5-flash'
        from core.app_paths import get_appconfigs_file
        gversion_path = get_appconfigs_file('GVersion.ini')
        if os.path.exists(gversion_path):
            try:
                gconfig = configparser.ConfigParser()
                gconfig.read(gversion_path)
                model_version = gconfig.get('Version', 'model_name', fallback=model_version)
            except Exception as e:
                app_logger.debug(f'GVersion.ini okunamadı: {type(e).__name__}')
        config = configparser.ConfigParser()
        from core.path_resolver import get_subfolder_path
        from core.secret_store import resolve_project_api_key
        config_path = os.path.join(get_subfolder_path(self.project_path, 'config'), 'config.ini')
        api_key = resolve_project_api_key(config, self.project_name, provider='llm') or None
        endpoint_id = None
        if os.path.exists(config_path):
            try:
                with open(config_path, 'r', encoding='utf-8') as f:
                    config.read_file(f)
                from core.secret_store import resolve_project_api_key
                api_key = resolve_project_api_key(config, os.path.basename(self.project_path), provider='llm') or None
                endpoint_id = config.get('MCP', 'endpoint_id', fallback=None)
            except Exception as e:
                app_logger.debug(f'Proje config.ini okunamadı: {type(e).__name__}')
        self._thread = QThread()
        self._worker = PromptGenWorker(context, model_version=model_version, api_key=api_key, endpoint_id=endpoint_id)
        self._worker.moveToThread(self._thread)
        self._thread.started.connect(self._worker.run)
        self._worker.finished.connect(self.on_generation_finished)
        self._worker.error.connect(self.on_generation_error)
        self._worker.progress.connect(self.on_progress)
        self._worker.finished.connect(self._thread.quit)
        self._worker.error.connect(self._thread.quit)
        self._thread.start()

    def on_progress(self, msg):
        self.progress_label.setText(msg)

    def on_generation_finished(self, raw_result):
        self.progress_bar.setVisible(False)
        self.progress_label.setText(tr('prompt_generator_dialog.progress_done', 'Prompt üretimi tamamlandı!'))
        app_logger.info(tr_log('core.workers.prompt_generator', 446, 'Prompt üretimi tamamlandı!'))
        self.generate_btn.setEnabled(True)
        self.generated_prompts = parse_generated_prompts(raw_result)
        for key in ['A', 'B', 'C']:
            self.prompt_edits[key].setText(self.generated_prompts[key])
        self.tabs.setVisible(True)
        self.save_btn.setVisible(True)
        self._cleanup_thread()

    def on_generation_error(self, msg):
        self.progress_bar.setVisible(False)
        self.progress_label.setText(tr('prompt_generator_dialog.progress_error', 'Hata: {msg}').format(msg=msg))
        self.generate_btn.setEnabled(True)
        QMessageBox.critical(self, tr('prompt_generator_dialog.msg_error_title', 'Prompt Üretim Hatası'), msg)
        app_logger.error(tr_log('core.workers.prompt_generator', 463, f'Prompt Üretim Hatası: {str(msg)}'))
        self._cleanup_thread()

    def _cleanup_thread(self):
        """Thread ve worker'ı güvenli şekilde temizler."""
        if self._thread is not None:
            self._thread.quit()
            self._thread.wait(5000)
        self._worker = None
        self._thread = None

    def closeEvent(self, event):
        """Dialog kapatılırken çalışan thread varsa bekle."""
        if self._thread is not None and self._thread.isRunning():
            self._thread.quit()
            self._thread.wait(5000)
        self._worker = None
        self._thread = None
        event.accept()

    def save_and_use(self):
        """Seçili promptu kaydeder ve diyaloğu kapatır."""
        from core.path_resolver import get_subfolder_path
        selected_key = None
        for (key, radio) in self.radio_buttons.items():
            if radio.isChecked():
                selected_key = key
                break
        if not selected_key:
            QMessageBox.warning(self, tr('prompt_generator_dialog.msg_no_selection_title', 'Seçim Yok'), tr('prompt_generator_dialog.msg_no_selection_body', 'Lütfen bir prompt seçin.'))
            return
        prompt_text = self.prompt_edits[selected_key].toPlainText().strip()
        if not prompt_text:
            QMessageBox.warning(self, tr('prompt_generator_dialog.msg_empty_prompt_title', 'Boş Prompt'), tr('prompt_generator_dialog.msg_empty_prompt_body', 'Seçili prompt boş. Lütfen önce prompt üretin.'))
            return
        self.selected_prompt = prompt_text
        try:
            from core.app_paths import get_appconfigs_file
            prompts_folder = get_appconfigs_file('Promts')
            os.makedirs(prompts_folder, exist_ok=True)
            label_map = {'A': 'Literal', 'B': 'Natural', 'C': 'Balanced'}
            for key in ['A', 'B', 'C']:
                content = self.prompt_edits[key].toPlainText().strip()
                if content:
                    filename = f'{self.project_name}_Prompt_{key}.txt'
                    filepath = os.path.join(prompts_folder, filename)
                    with open(filepath, 'w', encoding='utf-8') as f:
                        f.write(content)
            QMessageBox.information(self, tr('prompt_generator_dialog.msg_save_success_title', 'Başarılı'), tr('prompt_generator_dialog.msg_save_success_body', '3 prompt kaydedildi.\nSeçilen: Prompt {key} ({label})').format(key=selected_key, label=label_map[selected_key]))
        except Exception as e:
            QMessageBox.warning(self, tr('prompt_generator_dialog.msg_save_warn_title', 'Kayıt Uyarı'), tr('prompt_generator_dialog.msg_save_warn_body', 'Prompt kullanılacak ancak dosyaya kaydedilemedi: {error}').format(error=e))
        # Projenin config.ini'sine de yaz
        try:
            config_dir = get_subfolder_path(self.project_path, 'config', create=True)
            config_path = os.path.join(config_dir, 'config.ini')
            cfg = configparser.ConfigParser()
            if os.path.exists(config_path):
                with open(config_path, 'r', encoding='utf-8') as f:
                    cfg.read_file(f)
            if not cfg.has_section('Startpromt'):
                cfg.add_section('Startpromt')
            cfg['Startpromt']['startpromt'] = prompt_text
            from core.utils import atomic_open
            with atomic_open(config_path, 'w', encoding='utf-8') as f:
                cfg.write(f)
            app_logger.info(tr_log('core.workers.prompt_generator', 408, f'Prompt proje config.ini\'ye kaydedildi: {config_path}'))
        except Exception as e:
            app_logger.warning(tr_log('core.workers.prompt_generator', 410, f'Prompt config.ini\'ye kaydedilemedi: {e}'))
        self.accept()

    def get_selected_prompt(self) -> str:
        """Seçilen prompt metnini döndürür."""
        return self.selected_prompt