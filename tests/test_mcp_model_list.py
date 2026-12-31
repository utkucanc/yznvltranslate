import os
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from core.secret_store import KEYRING_PLACEHOLDER
from ui.mcp_server_dialog import MCPServerDialog


def test_mcp_dialog_populates_gemini_models_from_keyring(tmp_path, monkeypatch):
    QApplication.instance() or QApplication([])

    mcp_dir = tmp_path / "APIKeys" / "MCP"
    mcp_dir.mkdir(parents=True)
    (mcp_dir / "default_gemini.txt").write_text(KEYRING_PLACEHOLDER, encoding="utf-8")

    monkeypatch.setattr(
        "ui.mcp_server_dialog.get_config_path",
        lambda rel: str(tmp_path / rel),
    )
    monkeypatch.setattr(
        "core.llm_provider.load_endpoints",
        lambda: {"endpoints": [{"id": "default_gemini", "name": "Gemini", "type": "gemini"}]},
    )
    monkeypatch.setattr(
        "core.llm_provider.load_api_keys",
        lambda ep_id: ["fake-test-key"] if ep_id == "default_gemini" else [],
    )
    monkeypatch.setattr("core.secret_store.get_secret", lambda name: None)

    seen_keys = []

    class _FakeClient:
        def __init__(self, api_key):
            seen_keys.append(api_key)
            self.models = SimpleNamespace(
                list=lambda: [
                    SimpleNamespace(
                        name="models/gemini-2.5-flash",
                        supported_actions=["generateContent"],
                    ),
                    SimpleNamespace(
                        name="models/gemini-2.5-pro",
                        supported_actions=["generateContent"],
                    ),
                ]
            )

    monkeypatch.setattr("google.genai.Client", _FakeClient)

    dlg = MCPServerDialog()
    try:
        items = [dlg.model_combo.itemText(i) for i in range(dlg.model_combo.count())]
        assert seen_keys == ["fake-test-key"]
        assert items == ["gemini-2.5-flash", "gemini-2.5-pro"]
    finally:
        dlg.close()


def test_mcp_dialog_ignores_placeholder_files(tmp_path, monkeypatch):
    QApplication.instance() or QApplication([])

    mcp_dir = tmp_path / "APIKeys" / "MCP"
    mcp_dir.mkdir(parents=True)
    (mcp_dir / "default_gemini.txt").write_text(KEYRING_PLACEHOLDER, encoding="utf-8")

    monkeypatch.setattr(
        "ui.mcp_server_dialog.get_config_path",
        lambda rel: str(tmp_path / rel),
    )
    monkeypatch.setattr("core.llm_provider.load_endpoints", lambda: {"endpoints": []})
    monkeypatch.setattr("core.llm_provider.load_api_keys", lambda ep_id: [])
    monkeypatch.setattr("core.secret_store.get_secret", lambda name: None)

    dlg = MCPServerDialog()
    try:
        assert dlg._resolve_gemini_api_key_for_models() == ""
        assert dlg.model_combo.itemText(0) == "Sorun Var"
    finally:
        dlg.close()
