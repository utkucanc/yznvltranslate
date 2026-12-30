import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QObject, QThread, Signal
from PySide6.QtWidgets import QApplication, QMainWindow, QMessageBox, QPushButton, QTextEdit


class _FakeRetranslateWorker(QObject):
    finished = Signal(str)
    error = Signal(str)

    def __init__(self, should_fail: bool = True):
        super().__init__()
        self._should_fail = should_fail

    def run(self):
        if self._should_fail:
            self.error.emit("503 UNAVAILABLE")
        else:
            self.finished.emit("Çevrilmiş metin")


def _setup_win(tmp_path):
    win = QMainWindow()
    win.current_project_path = str(tmp_path)
    (tmp_path / "download").mkdir(exist_ok=True)
    (tmp_path / "download" / "bolum_0001.txt").write_text("Hello", encoding="utf-8")
    (tmp_path / "translate").mkdir(exist_ok=True)
    (tmp_path / "config").mkdir(exist_ok=True)
    (tmp_path / "config" / "config.ini").write_text("[API]\n", encoding="utf-8")
    (tmp_path / "translate" / "bolum_0001.txt").write_text("Old", encoding="utf-8")
    win._editor_current_file_path = str(tmp_path / "translate" / "bolum_0001.txt")
    win.editor_target_text = QTextEdit(win)
    win.editor_retranslate_btn = QPushButton(win)
    return win


def test_text_editor_retranslate_error_runs_on_gui_thread(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    gui_thread = app.thread()
    win = _setup_win(tmp_path)

    callback_threads = []
    monkeypatch.setattr(
        QMessageBox,
        "critical",
        lambda *a, **kw: callback_threads.append(QThread.currentThread()),
    )
    monkeypatch.setattr(
        QMessageBox,
        "warning",
        lambda *a, **kw: None,
    )
    monkeypatch.setattr(
        "core.retranslate_helper.prepare_retranslation",
        lambda *a, **kw: ("llm", "prompt", "fake-key", None),
    )
    monkeypatch.setattr(
        "ui.text_editor_page.RetranslateWorker",
        lambda *a, **kw: _FakeRetranslateWorker(should_fail=True),
    )

    from ui.text_editor_page import _retranslate_current_chapter

    _retranslate_current_chapter(win)

    for _ in range(100):
        app.processEvents()
        if callback_threads and getattr(win, "_retranslate_thread", None) is None:
            break
        QThread.msleep(20)

    assert callback_threads == [gui_thread]
    assert win.editor_retranslate_btn.isEnabled() is True
    win.close()


def test_text_editor_retranslate_success_runs_on_gui_thread(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    gui_thread = app.thread()
    win = _setup_win(tmp_path)

    callback_threads = []
    monkeypatch.setattr(
        QMessageBox,
        "information",
        lambda *a, **kw: callback_threads.append(QThread.currentThread()),
    )
    monkeypatch.setattr(
        QMessageBox,
        "warning",
        lambda *a, **kw: None,
    )
    monkeypatch.setattr(
        "core.retranslate_helper.prepare_retranslation",
        lambda *a, **kw: ("llm", "prompt", "fake-key", None),
    )
    monkeypatch.setattr(
        "ui.text_editor_page.save_current_editor_file",
        lambda w: callback_threads.append(QThread.currentThread()),
    )
    monkeypatch.setattr(
        "ui.text_editor_page.RetranslateWorker",
        lambda *a, **kw: _FakeRetranslateWorker(should_fail=False),
    )

    from ui.text_editor_page import _retranslate_current_chapter

    _retranslate_current_chapter(win)

    for _ in range(100):
        app.processEvents()
        if len(callback_threads) >= 2 and getattr(win, "_retranslate_thread", None) is None:
            break
        QThread.msleep(20)

    assert callback_threads == [gui_thread, gui_thread]
    assert win.editor_target_text.toPlainText() == "Çevrilmiş metin"
    assert win.editor_retranslate_btn.isEnabled() is True
    win.close()
