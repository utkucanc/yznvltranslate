"""Headless (offscreen) UI duman testleri: MainWindow, matplotlib grafik, qt-material ve ana diyaloglar."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def test_main_window_and_pages_smoke(qapp, tmp_path, monkeypatch):
    """MainWindow örneği, sayfa oluşturucular ve qt-material teması offscreen ortamda çalışmalıdır."""
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))

    from main_window import MainWindow

    win = MainWindow()
    try:
        assert win.main_stack.count() >= 4
        for idx in range(4):
            assert win.main_stack.widget(idx) is not None
        assert hasattr(win, "dashboard_log_box")
        assert hasattr(win, "project_list")
        assert hasattr(win, "editor_save_status_lbl")
    finally:
        win.close()


def test_matplotlib_stats_chart_widget_smoke(qapp):
    """Matplotlib backend_qtagg tabanlı StatsChartWidget offscreen ortamda çizim yapabilmelidir."""
    from ui.stats_chart_widget import StatsChartWidget

    class _DummyCounter:
        def get_daily_stats(self):
            return {}

    class _DummyWin:
        request_counter_manager = _DummyCounter()

    widget = StatsChartWidget(_DummyWin())
    try:
        assert widget.canvas is not None
        widget.canvas.draw()
    finally:
        widget.close()


def test_qt_material_stylesheet_smoke(qapp, tmp_path, monkeypatch):
    """qt-material apply_stylesheet PySide6 QApplication üzerinde hatasız çalışmalıdır."""
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))

    from qt_material import apply_stylesheet

    apply_stylesheet(qapp, theme="dark_teal.xml")
    assert len(qapp.styleSheet()) > 0


def test_main_dialogs_smoke(qapp, tmp_path, monkeypatch):
    """Ana diyaloglar geçici dizinle oluşturulup kapatılabilmelidir (ağ/API çağrısı yok)."""
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))

    from ui.app_settings_dialog import AppSettingsDialog
    from ui.free_translators_dialog import FreeTranslatorsDialog
    from ui.new_project_dialog import NewProjectDialog

    for dlg_cls in (NewProjectDialog, FreeTranslatorsDialog, AppSettingsDialog):
        dlg = dlg_cls()
        try:
            assert dlg is not None
        finally:
            dlg.close()
