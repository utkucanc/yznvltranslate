from unittest.mock import MagicMock

from core.process_controller import SplitController
from core.workers.split_worker import SplitWorker


def test_split_worker_throttles_progress_for_many_chapters(tmp_path):
    in_file = tmp_path / "many.txt"
    out_dir = tmp_path / "out"
    lines = [f"## Bölüm - {i} ##\nİçerik {i}\n\n" for i in range(1, 251)]
    in_file.write_text("".join(lines), encoding="utf-8")

    worker = SplitWorker(str(in_file), str(out_dir))
    progress_events = []
    finished_events = []
    worker.progress.connect(lambda c, t: progress_events.append((c, t)))
    worker.finished.connect(lambda: finished_events.append(True))

    worker.run()

    assert len(finished_events) == 1
    assert len(list(out_dir.glob("bolum_*.txt"))) == 250
    # 250 bölüm için her bölümde değil, kısıtlı sayıda progress sinyali üretilmeli
    assert len(progress_events) < 100
    assert progress_events[0] == (1, 250)
    assert progress_events[-1] == (250, 250)


def test_split_controller_on_progress_sets_maximum_before_value():
    win = MagicMock()
    calls = []
    win.progressBar.maximum.return_value = 100
    win.progressBar.setMaximum.side_effect = lambda m: calls.append(("max", m))
    win.progressBar.setValue.side_effect = lambda v: calls.append(("val", v))

    ctrl = SplitController(win)
    ctrl._on_progress(150, 250)

    assert calls == [("max", 250), ("val", 150)]


def test_split_controller_on_finished_restores_ui_before_dialog(monkeypatch):
    win = MagicMock()
    order = []
    win._set_ui_state_on_process_end.side_effect = lambda *a, **kw: order.append("restore_ui")
    win.sync_database_if_exists.side_effect = lambda: order.append("sync_db")
    win.update_file_list_from_selection.side_effect = lambda: order.append("update_list")

    scheduled = []
    monkeypatch.setattr(
        "core.process_controller.QTimer.singleShot",
        lambda ms, cb: scheduled.append((ms, cb)),
    )

    ctrl = SplitController(win)
    ctrl.thread = MagicMock()
    ctrl.worker = MagicMock()
    ctrl._on_finished()

    # Thread referansları _on_finished içinde erken silinmemeli; _on_thread_done temizlemeli
    assert ctrl.thread is not None
    assert ctrl.worker is not None
    assert order == ["restore_ui", "sync_db", "update_list"]
    assert len(scheduled) == 1

    ctrl._on_thread_done()
    assert ctrl.thread is None
    assert ctrl.worker is None


def test_split_controller_is_qobject():
    from PySide6.QtCore import QObject

    ctrl = SplitController(MagicMock())
    assert isinstance(ctrl, QObject)


def test_split_controller_is_running_handles_deleted_qt_object():
    win = MagicMock()
    ctrl = SplitController(win)

    class _DeletedThread:
        def isRunning(self):
            raise RuntimeError("Internal C++ object (QThread) already deleted.")

    ctrl.thread = _DeletedThread()
    ctrl.worker = MagicMock()

    assert ctrl.is_running() is False
    assert ctrl.thread is None
    assert ctrl.worker is None
