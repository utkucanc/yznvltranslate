"""
LLM Provider — Farklı yapay zeka servislerine bağlanabilme altyapısı.

Desteklenen türler:
  - gemini: Google Generative AI (google.generativeai)
  - openai_compatible: OpenAI, OpenRouter, Anthropic, DeepSeek, Groq, TogetherAI, vLLM, Ollama, LM Studio, LocalAI
"""
import json
import os
import threading

from core.app_paths import get_appconfigs_file
from core.llm_errors import ContentBlockedError, LLMEmptyResponseError
from core.localization import tr_log
from core.workers.rate_limiter import RateLimiter
from logger import app_logger

MCP_ENDPOINTS_FILE = get_appconfigs_file('MCP_Endpoints.json')
MCP_KEYS_FOLDER = get_appconfigs_file('APIKeys', 'MCP')
DEFAULT_REQUEST_TIMEOUT = 120  # saniye (varsayılan SDK zaman aşımı)

_ENDPOINT_LIMITERS: dict[str, RateLimiter] = {}
_LIMITERS_LOCK = threading.Lock()


def get_endpoint_limiter(endpoint_id: str, rpm: int = 0) -> RateLimiter:
    """Endpoint başına paylaşılan (thread-safe) tek bir RateLimiter döndürür."""
    ep_key = endpoint_id or 'default'
    try:
        rpm_val = max(0, int(rpm or 0))
    except (TypeError, ValueError):
        rpm_val = 0
    with _LIMITERS_LOCK:
        limiter = _ENDPOINT_LIMITERS.get(ep_key)
        if limiter is None:
            limiter = RateLimiter()
            _ENDPOINT_LIMITERS[ep_key] = limiter
        limiter.configure(rpm_val, 0)
        return limiter
DEFAULT_ENDPOINTS = {'active_endpoint_id': 'default_gemini', 'endpoints': [{'id': 'default_gemini', 'name': 'Standart Gemini', 'type': 'gemini', 'model_id': 'gemini-2.5-flash', 'base_url': None, 'use_key_rotation': True, 'headers': {}}]}

def load_endpoints() -> dict:
    """MCP_Endpoints.json dosyasını okur.  Yoksa varsayılan döndürür."""
    if os.path.exists(MCP_ENDPOINTS_FILE):
        try:
            with open(MCP_ENDPOINTS_FILE, 'r', encoding='utf-8') as f:
                return json.load(f)
        except Exception as e:
            app_logger.error(tr_log('core.llm_provider', 46, f'MCP_Endpoints.json okunamadı: {e}'))
    return DEFAULT_ENDPOINTS.copy()

def save_endpoints(data: dict):
    """MCP_Endpoints.json dosyasına yazar."""
    os.makedirs(os.path.dirname(MCP_ENDPOINTS_FILE), exist_ok=True)
    with open(MCP_ENDPOINTS_FILE, 'w', encoding='utf-8') as f:
        json.dump(data, f, indent=2, ensure_ascii=False)

def get_endpoint_by_id(endpoint_id: str) -> dict | None:
    """Belirli bir endpoint'i ID ile bulur."""
    data = load_endpoints()
    for ep in data.get('endpoints', []):
        if ep['id'] == endpoint_id:
            return ep
    return None

def get_active_endpoint() -> dict | None:
    """Aktif endpoint'i döndürür."""
    data = load_endpoints()
    active_id = data.get('active_endpoint_id')
    if active_id:
        return get_endpoint_by_id(active_id)
    endpoints = data.get('endpoints', [])
    return endpoints[0] if endpoints else None

def load_api_keys(endpoint_id: str) -> list[str]:
    """Belirtilen endpoint ID'ye ait API anahtarlarını secret_store'dan (veya yedek dosyadan) okur."""
    from core.secret_store import get_secret, is_placeholder
    from core.validators import slugify_endpoint_id

    safe_id = slugify_endpoint_id(endpoint_id)
    secret_val = get_secret(f'mcp:{safe_id}')
    if not secret_val and safe_id != endpoint_id:
        secret_val = get_secret(f'mcp:{endpoint_id}')
    if secret_val:
        return [line.strip() for line in secret_val.splitlines() if line.strip() and not is_placeholder(line)]

    key_file = os.path.join(MCP_KEYS_FOLDER, f'{safe_id}.txt')
    keys = []
    if os.path.exists(key_file):
        try:
            with open(key_file, 'r', encoding='utf-8') as f:
                for line in f:
                    stripped = line.strip()
                    if stripped and not is_placeholder(stripped):
                        keys.append(stripped)
        except Exception as e:
            app_logger.error(tr_log('core.llm_provider', 88, f'API anahtarları okunamadı ({endpoint_id}): {e}'))
    return keys

def save_api_keys(endpoint_id: str, keys: list[str]):
    """API anahtarlarını secret_store'a (keyring veya yedek dosyaya) kaydeder."""
    from core.secret_store import (
        KEYRING_PLACEHOLDER,
        is_keyring_available,
        is_placeholder,
        set_secret,
    )
    from core.validators import slugify_endpoint_id

    safe_id = slugify_endpoint_id(endpoint_id)
    cleaned = [k.strip() for k in keys if k and k.strip() and not is_placeholder(k)]
    set_secret(f'mcp:{safe_id}', '\n'.join(cleaned))

    if is_keyring_available():
        os.makedirs(MCP_KEYS_FOLDER, exist_ok=True)
        key_file = os.path.join(MCP_KEYS_FOLDER, f'{safe_id}.txt')
        if cleaned:
            with open(key_file, 'w', encoding='utf-8') as f:
                f.write(KEYRING_PLACEHOLDER)
        elif os.path.exists(key_file):
            try:
                os.remove(key_file)
            except OSError:
                pass

class KeyPool:
    """Bir endpoint için API anahtar havuzu yönetir."""

    def __init__(self, endpoint_id: str, use_rotation: bool=True):
        self.endpoint_id = endpoint_id
        self.use_rotation = use_rotation
        self.keys = load_api_keys(endpoint_id)
        self._index = 0

    def get_key(self) -> str | None:
        """Havuzdan bir anahtar döndürür."""
        if not self.keys:
            return None
        if self.use_rotation:
            key = self.keys[self._index % len(self.keys)]
            self._index += 1
            return key
        return self.keys[0]

    def has_keys(self) -> bool:
        return len(self.keys) > 0

class LLMProvider:
    """
    Farklı LLM servislerine bağlanabilme soyutlaması.

    Kullanım:
        provider = LLMProvider(endpoint_id="default_gemini")
        # veya
        provider = LLMProvider(endpoint={"id":..., "type":..., ...}, api_key="xxx")

        result = provider.generate(prompt_text)
        tokens = provider.count_tokens(text)
    """

    def __init__(self, endpoint_id: str | None=None, endpoint: dict | None=None, api_key: str | None=None, timeout: float | None = None):
        """
        Args:
            endpoint_id: MCP_Endpoints.json'daki endpoint ID.  endpoint parametresi verilmemişse kullanılır.
            endpoint:    Doğrudan endpoint dict.  Verilirse endpoint_id yok sayılır.
            api_key:     Eski uyumluluk: doğrudan tek bir API anahtarı.  Verilirse key pool atlanır.
            timeout:     SDK düzeyinde istek zaman aşımı (saniye). Belirtilmezse endpoint ayarı veya 120s.
        """
        if endpoint:
            self.endpoint = endpoint
        elif endpoint_id:
            self.endpoint = get_endpoint_by_id(endpoint_id)
        else:
            self.endpoint = get_active_endpoint()
        if not self.endpoint:
            raise ValueError('Geçerli bir LLM endpoint bulunamadı.')
        self.ep_type = self.endpoint.get('type', 'gemini')
        self.model_id = self.endpoint.get('model_id', 'gemini-2.5-flash')
        self.base_url = self.endpoint.get('base_url')
        self.headers = self.endpoint.get('headers', {})
        self.ep_id = self.endpoint.get('id', 'unknown')
        self.ep_name = self.endpoint.get('name', self.ep_id)
        raw_timeout = timeout if timeout is not None else self.endpoint.get('timeout_seconds', DEFAULT_REQUEST_TIMEOUT)
        try:
            self.timeout_seconds = max(1.0, float(raw_timeout))
        except (TypeError, ValueError):
            self.timeout_seconds = float(DEFAULT_REQUEST_TIMEOUT)
        try:
            self.rpm = max(0, int(self.endpoint.get('rpm', 0) or 0))
        except (TypeError, ValueError):
            self.rpm = 0
        if api_key:
            self._key_pool = None
            self._single_key = api_key
        else:
            self._key_pool = KeyPool(self.ep_id, self.endpoint.get('use_key_rotation', True))
            self._single_key = None
        self._tried_key_count = 1
        import threading
        self._client_lock = threading.Lock()
        self._gemini_client = None
        self._openai_client = None
        self._gemini_initialized = False
        self._openai_initialized = False

    def _get_api_key(self) -> str:
        if self._single_key:
            return self._single_key
        if self._key_pool and self._key_pool.has_keys():
            return self._key_pool.get_key()
        raise ValueError(f"'{self.ep_name}' için API anahtarı bulunamadı.")

    def _create_gemini_client(self):
        from google import genai
        from google.genai import types as genai_types
        http_opts = genai_types.HttpOptions(timeout=int(self.timeout_seconds * 1000))
        return genai.Client(api_key=self._get_api_key(), http_options=http_opts)

    def _create_openai_client(self):
        try:
            from openai import OpenAI
        except ImportError:
            raise ImportError('openai paketi yüklü değil.  Lütfen `pip install openai` ile yükleyin.')
        return OpenAI(
            api_key=self._get_api_key(),
            base_url=self.base_url,
            default_headers=self.headers if self.headers else None,
            timeout=float(self.timeout_seconds),
        )

    def _ensure_gemini(self):
        with self._client_lock:
            if not self._gemini_initialized or self._gemini_client is None:
                self._gemini_client = self._create_gemini_client()
                self._gemini_initialized = True
            return self._gemini_client

    def _gemini_generate(self, prompt: str) -> str:
        client = self._ensure_gemini()
        response = client.models.generate_content(model=self.model_id, contents=prompt)
        if hasattr(response, 'prompt_feedback') and response.prompt_feedback and response.prompt_feedback.block_reason:
            raise ContentBlockedError(f'İçerik engellendi: {response.prompt_feedback.block_reason.name}')
        if not response.text:
            raise LLMEmptyResponseError("API'den boş veya geçersiz metin alındı.")
        return response.text

    def _gemini_count_tokens(self, text: str) -> int:
        client = self._ensure_gemini()
        response = client.models.count_tokens(model=self.model_id, contents=text)
        return response.total_tokens

    def _ensure_openai(self):
        with self._client_lock:
            if not self._openai_initialized or self._openai_client is None:
                self._openai_client = self._create_openai_client()
                self._openai_initialized = True
            return self._openai_client

    def rotate_key(self) -> bool:
        """
        Pool içinde bir sonraki API anahtarına geçer (429 sonrası çağrılır).

        Dönüş değeri:
          True  → Yeni anahtar mevcut, istemci atomik olarak yenilendi. Devam et.
          False → Rotasyon kapalı veya havuzdaki tüm anahtarlar tükendi.
        """
        if self._single_key is not None:
            return False
        if self._key_pool is None or len(self._key_pool.keys) == 0:
            return False
        if not self._key_pool.use_rotation:
            app_logger.info(tr_log('core.llm_provider', 258, f"Anahtar rotasyonu kapalı: '{self.ep_name}' (rotasyon yok)."))
            return False
        with self._client_lock:
            if self._tried_key_count >= len(self._key_pool.keys):
                app_logger.info(tr_log('core.llm_provider', 262, f"Pool tükendi: '{self.ep_name}' — {self._tried_key_count}/{len(self._key_pool.keys)} anahtar denendi."))
                return False
            self._tried_key_count += 1
            if self.ep_type == 'gemini' and self._gemini_initialized:
                new_client = self._create_gemini_client()
                self._gemini_client = new_client
            elif self.ep_type != 'gemini' and self._openai_initialized:
                new_client = self._create_openai_client()
                self._openai_client = new_client
        app_logger.info(tr_log('core.llm_provider', 276, f"Pool anahtarı rotasyonu: '{self.ep_name}' ({self._tried_key_count}/{len(self._key_pool.keys)}. anahtar kullanılacak)"))
        return True

    def _openai_generate(self, prompt: str) -> str:
        client = self._ensure_openai()
        response = client.chat.completions.create(model=self.model_id, messages=[{'role': 'user', 'content': prompt}], temperature=0.7)
        if not response.choices:
            raise LLMEmptyResponseError("API'den boş yanıt alındı.")
        return response.choices[0].message.content

    def _openai_count_tokens(self, text: str) -> int:
        """OpenAI-uyumlu servisler için yaklaşık token sayısı (karakter/4 tahmini)."""
        try:
            import tiktoken
            enc = tiktoken.encoding_for_model(self.model_id)
            return len(enc.encode(text))
        except Exception:
            return max(1, len(text) // 4)

    def generate(self, prompt: str, stop_check=None) -> str:
        """Prompt göndererek LLM'den yanıt alır (endpoint başına paylaşılan RateLimiter ile)."""
        if self.rpm > 0:
            limiter = get_endpoint_limiter(self.ep_id, self.rpm)
            if not limiter.acquire(1, stop_check=stop_check):
                raise InterruptedError('Oran sınırlayıcı beklenirken işlem durduruldu.')
        if self.ep_type == 'gemini':
            return self._gemini_generate(prompt)
        else:
            return self._openai_generate(prompt)

    def count_tokens(self, text: str) -> int:
        """Metnin token sayısını hesaplar."""
        if self.ep_type == 'gemini':
            return self._gemini_count_tokens(text)
        else:
            return self._openai_count_tokens(text)

    def test_connection(self) -> tuple[bool, str]:
        """Hızlı bağlantı testi yapar.  (success, message) döndürür."""
        try:
            result = self.generate("Merhaba, bu bir bağlantı testidir. Sadece 'OK' yaz.")
            if result:
                return (True, f'Bağlantı başarılı. Yanıt: {result[:100]}')
            return (False, 'Boş yanıt alındı.')
        except Exception as e:
            return (False, f'Bağlantı hatası: {str(e)}')

    def get_info(self) -> dict:
        """Endpoint bilgilerini döndürür (UI için)."""
        return {'id': self.ep_id, 'name': self.ep_name, 'type': self.ep_type, 'model_id': self.model_id, 'base_url': self.base_url or '(varsayılan)'}

def create_provider_from_config(project_path: str, fallback_api_key: str | None=None, strict: bool=False) -> LLMProvider:
    """
    Proje config'inden veya global ayarlardan bir LLMProvider oluşturur.

    Proje config'inde `[MCP] endpoint_id` varsa onu kullanır.
    - `strict=True` iken proje endpoint_id yüklenemezse global endpoint'e veya
      `legacy_gemini`'ye DÜŞMEZ; açık bir `ValueError` fırlatır.
    - `strict=False` (varsayılan) iken eski geri dönüş davranışı korunur.
    """
    import configparser

    from core.path_resolver import get_config_path
    config_path = get_config_path(project_path)
    config = configparser.ConfigParser()
    project_endpoint_id = None
    api_key = fallback_api_key
    api_timeout = DEFAULT_REQUEST_TIMEOUT
    if os.path.exists(config_path):
        try:
            with open(config_path, 'r', encoding='utf-8') as f:
                config.read_file(f)
            raw_ep = config.get('MCP', 'endpoint_id', fallback=None)
            project_endpoint_id = raw_ep.strip() if raw_ep and raw_ep.strip() else None
            api_timeout = config.getint('API', 'api_timeout_seconds', fallback=DEFAULT_REQUEST_TIMEOUT)
            if not api_key:
                from core.secret_store import resolve_project_api_key
                api_key = resolve_project_api_key(config, os.path.basename(project_path), provider='llm') or None
        except Exception as e:
            app_logger.warning(tr_log('core.llm_provider', 355, f"Proje config.ini okunamadı: {e}"))
            if strict:
                raise ValueError(f"Proje config.ini okunamadı: {e}") from e
    if project_endpoint_id:
        try:
            provider = LLMProvider(endpoint_id=project_endpoint_id, timeout=api_timeout)
            app_logger.info(tr_log('core.llm_provider', 362, f"Sağlayıcı seçildi: endpoint_id={provider.ep_id}, tür={provider.ep_type}"))
            return provider
        except Exception as e:
            if strict:
                raise ValueError(
                    f"Projede seçili MCP endpoint'i '{project_endpoint_id}' MCP_Endpoints.json içinde bulunamadı"
                ) from e
            app_logger.warning(tr_log('core.llm_provider', 374, f"Proje endpoint'i yüklenemedi ({project_endpoint_id}): {e}"))
    try:
        active = get_active_endpoint()
        if active:
            pool = KeyPool(active['id'])
            if pool.has_keys():
                provider = LLMProvider(endpoint=active, timeout=api_timeout)
                app_logger.info(tr_log('core.llm_provider', 378, f"Sağlayıcı seçildi (global): endpoint_id={provider.ep_id}, tür={provider.ep_type}"))
                return provider
    except Exception as e:
        app_logger.warning(tr_log('core.llm_provider', 385, f'Global endpoint yüklenemedi: {e}'))
    if api_key:
        api_rpm = config.getint('API', 'api_rpm', fallback=0)
        provider = LLMProvider(endpoint={'id': 'legacy_gemini', 'name': 'Eski Gemini', 'type': 'gemini', 'model_id': 'gemini-2.5-flash', 'base_url': None, 'use_key_rotation': False, 'headers': {}, 'rpm': api_rpm}, api_key=api_key, timeout=api_timeout)
        app_logger.info(tr_log('core.llm_provider', 388, f"Sağlayıcı seçildi (legacy): endpoint_id={provider.ep_id}, tür={provider.ep_type}"))
        return provider
    raise ValueError("Hiçbir LLM endpoint'i veya API anahtarı bulunamadı.")