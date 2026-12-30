import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import shutil
import tempfile

import pytest


@pytest.fixture
def temp_dir():
    """Geçici bir çalışma dizini oluşturur ve test bitiminde temizler."""
    tmp = tempfile.mkdtemp()
    yield tmp
    shutil.rmtree(tmp, ignore_errors=True)

@pytest.fixture
def sample_project_dir(temp_dir):
    """Standart dizin yapısına sahip örnek bir proje klasörü oluşturur."""
    project_path = os.path.join(temp_dir, "Project", "TestNovel")
    os.makedirs(os.path.join(project_path, "download"), exist_ok=True)
    os.makedirs(os.path.join(project_path, "translate"), exist_ok=True)
    os.makedirs(os.path.join(project_path, "completed"), exist_ok=True)
    os.makedirs(os.path.join(project_path, "config"), exist_ok=True)
    return project_path

@pytest.fixture
def mock_llm_provider():
    """Otomatik terim çıkarma ve LLM testleri için sahte (mock) provider."""
    class MockLLMProvider:
        def generate(self, prompt: str) -> str:
            return (
                "Nascent Soul → Ruh Embriyosu :: hayır\n"
                "Spirit Beast → Ruh Canavarı :: hayır\n"
                "Elder Lin → Yaşlı Lin :: hayır\n"
                "Brother → Kardeş :: evet\n"
            )

        def count_tokens(self, text: str) -> int:
            return len(text) // 4
    return MockLLMProvider()
