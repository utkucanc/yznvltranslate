from unittest.mock import MagicMock, patch

from PySide6.QtWidgets import QMessageBox

from core.translation_controller import TranslationController


class _FakeSignal:
    def __init__(self):
        self._callbacks = []

    def connect(self, cb):
        self._callbacks.append(cb)

    def emit(self):
        for cb in list(self._callbacks):
            cb()


class _FakeThread:
    def __init__(self, running=True):
        self._running = running
        self.finished = _FakeSignal()
        self.quit_called = 0

    def isRunning(self):
        return self._running

    def quit(self):
        self.quit_called += 1

    def finish(self):
        self._running = False
        self.finished.emit()


class _FakeWorker:
    def __init__(self):
        self.stop_called = 0

    def stop(self):
        self.stop_called += 1


class _FakeWidget:
    def __init__(self, text=""):
        self.text = text
        self.enabled = True
        self.visible = True
        self.style = ""

    def setText(self, text):
        self.text = text

    def setEnabled(self, enabled):
        self.enabled = enabled

    def setVisible(self, visible):
        self.visible = visible

    def setStyleSheet(self, style):
        self.style = style


def _make_fake_window():
    win = MagicMock()
    win.statusLabel = _FakeWidget()
    win.translateButton = _FakeWidget("Duraklat")
    win.stopTranslationButton = _FakeWidget("■  Çeviriyi Durdur")
    win.mergeButton = _FakeWidget()
    win.epubButton = _FakeWidget()
    win.projectSettingsButton = _FakeWidget()
    win.token_count_button = _FakeWidget()
    win.errorCheckButton = _FakeWidget()
    win.progressBar = _FakeWidget()
    return win


def test_stop_existing_runs_pending_action_on_finished():
    win = _make_fake_window()
    ctrl = TranslationController(win)
    thread = _FakeThread(running=True)
    worker = _FakeWorker()
    ctrl.thread = thread
    ctrl.worker = worker

    started_timers = []
    cancelled = []
    ctrl._start_stop_timer = lambda ms: started_timers.append(ms)
    ctrl._cancel_stop_timer = lambda: cancelled.append(True)

    actions = []
    res = ctrl._stop_existing(on_stopped=lambda: actions.append("continued"))

    assert res is False
    assert worker.stop_called == 1
    assert thread.quit_called == 1
    assert started_timers == [10000]
    assert win.stopTranslationButton.enabled is False
    assert win.translateButton.enabled is False
    assert actions == []

    # İşçi finished sinyali verince devam eylemi çalışmalı
    thread.finish()
    assert cancelled == [True]
    assert actions == ["continued"]
    assert ctrl.thread is None
    assert ctrl.worker is None
    assert ctrl._stopping is False


def test_stop_existing_timeout_restores_buttons_without_terminate(monkeypatch):
    win = _make_fake_window()
    ctrl = TranslationController(win)
    thread = _FakeThread(running=True)
    worker = _FakeWorker()
    ctrl.thread = thread
    ctrl.worker = worker

    ctrl._start_stop_timer = lambda ms: None
    ctrl._cancel_stop_timer = lambda: None

    warnings = []
    monkeypatch.setattr(
        "core.translation_controller.QMessageBox.warning",
        lambda *args, **kwargs: warnings.append(args),
    )

    actions = []
    ctrl._stop_existing(on_stopped=lambda: actions.append("should_not_run"))

    # Zaman aşımı tetiklenir, işçi hâlâ çalışıyor
    ctrl._on_stop_timeout()

    assert len(warnings) == 1
    assert actions == []
    assert ctrl._stopping is False
    assert win.stopTranslationButton.enabled is True
    assert win.translateButton.enabled is True


def test_stop_existing_ignores_double_click_while_stopping():
    win = _make_fake_window()
    ctrl = TranslationController(win)
    thread = _FakeThread(running=True)
    worker = _FakeWorker()
    ctrl.thread = thread
    ctrl.worker = worker

    ctrl._start_stop_timer = lambda ms: None
    ctrl._cancel_stop_timer = lambda: None

    actions = []
    ctrl._stop_existing(on_stopped=lambda: actions.append("first"))
    # İkinci durdurma / başlatma isteği yoksayılmalı
    res2 = ctrl._stop_existing(on_stopped=lambda: actions.append("second"))
    ctrl.start()
    with patch.object(QMessageBox, "question") as mock_q:
        ctrl.stop_translation()
        mock_q.assert_not_called()

    assert res2 is False
    assert worker.stop_called == 1

    thread.finish()
    assert actions == ["first"]


def test_controllers_inherit_qobject_for_queued_gui_signals():
    from PySide6.QtCore import QObject

    from core.merge_controller import MergeController
    from core.process_controller import (
        ChapterCheckController,
        CleaningController,
        EpubController,
        ErrorCheckController,
        MLTerminologyController,
        SplitController,
    )
    from core.token_controller import TokenController

    win = _make_fake_window()
    for cls in (
        TranslationController,
        MergeController,
        TokenController,
        CleaningController,
        SplitController,
        EpubController,
        ErrorCheckController,
        ChapterCheckController,
        MLTerminologyController,
    ):
        assert isinstance(cls(win), QObject)
