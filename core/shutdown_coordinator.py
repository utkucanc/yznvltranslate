"""
core/shutdown_coordinator.py — Arayüzü dondurmadan güvenli kapanış koordinatörü.

Qt'ye bağımlı değildir; sinyal/zamanlayıcı bağlamalarını dışarıdan verilen
geri çağrılar üzerinden yürütür ve birim testlerinde sahte işçilerle test edilebilir.
"""

from collections.abc import Callable


def get_controller_finished_signal(ctrl):
    """Controller üzerindeki QThread/QObject finished sinyalini döndürür (yoksa None)."""
    thread = getattr(ctrl, "thread", None)
    if thread is not None and hasattr(thread, "finished"):
        return thread.finished
    worker = getattr(ctrl, "worker", None)
    if worker is not None and hasattr(worker, "finished"):
        return worker.finished
    if hasattr(ctrl, "finished"):
        return ctrl.finished
    return None


class GracefulShutdownCoordinator:
    """
    Çalışan arka plan işçilerini engellemeden durdurur; tüm işçiler bittiğinde
    veya zaman aşımı dolduğunda kapanışı tamamlar.
    """

    def __init__(
        self,
        get_controllers: Callable[[], list],
        *,
        on_close: Callable[[], None],
        start_timer: Callable[[int, Callable[[], None]], object],
        stop_timer: Callable[[object], None] | None = None,
        confirm_stop: Callable[[], bool],
        confirm_force_close: Callable[[], bool],
        timeout_ms: int = 5000,
    ):
        self._get_controllers = get_controllers
        self._on_close = on_close
        self._start_timer = start_timer
        self._stop_timer = stop_timer
        self._confirm_stop = confirm_stop
        self._confirm_force_close = confirm_force_close
        self._timeout_ms = timeout_ms

        self._closing_in_progress = False
        self._force_closing = False
        self._pending = 0
        self._running: list = []
        self._timer = None

    def handle_close_event(self, event) -> str:
        """
        Pencere closeEvent olayını yönetir.

        Dönüş değerleri (test ve izleme için):
          - "accepted": Kapanış onaylandı
          - "cancelled": Kullanıcı iptal etti veya kapanış zaten sürüyor
          - "deferred": Kapanış ertelendi, işçilerin bitmesi bekleniyor
        """
        if self._force_closing:
            event.accept()
            return "accepted"

        if self._closing_in_progress:
            event.ignore()
            return "cancelled"

        controllers = self._get_controllers()
        running = [c for c in controllers if c.is_running()]
        if not running:
            event.accept()
            return "accepted"

        if not self._confirm_stop():
            event.ignore()
            return "cancelled"

        self._closing_in_progress = True
        self._running = running
        self._pending = 0
        event.ignore()

        for ctrl in running:
            sig = get_controller_finished_signal(ctrl)
            if sig is not None:
                try:
                    sig.connect(self.on_worker_finished)
                    self._pending += 1
                except Exception:  # noqa: S110  # kapanis
                    pass
            try:
                ctrl.stop()
            except Exception:  # noqa: S110  # kapanis
                pass

        if self._pending == 0 or not any(c.is_running() for c in running):
            self._complete_close()
            return "accepted"

        self._timer = self._start_timer(self._timeout_ms, self.on_timeout)
        return "deferred"

    def on_worker_finished(self, *_args):
        """Bir işçi tamamlandığında çağrılır; tümü bittiyse kapanışı tetikler."""
        if not self._closing_in_progress or self._force_closing:
            return
        if self._pending > 0:
            self._pending -= 1
        if self._pending <= 0 or not any(c.is_running() for c in self._running):
            self._complete_close()

    def on_timeout(self):
        """Zaman aşımı dolduğunda hâlâ çalışan işçi varsa kullanıcıya zorla kapatma sorar."""
        if not self._closing_in_progress or self._force_closing:
            return
        still_running = [c for c in self._running if c.is_running()]
        if not still_running:
            self._complete_close()
            return

        if self._confirm_force_close():
            self._complete_close()
        else:
            # Kullanıcı beklemeyi seçti; zamanlayıcıyı yeniden başlat
            self._timer = self._start_timer(self._timeout_ms, self.on_timeout)

    def _complete_close(self):
        if self._timer is not None and self._stop_timer is not None:
            try:
                self._stop_timer(self._timer)
            except Exception:  # noqa: S110  # kapanis
                pass
            self._timer = None
        self._force_closing = True
        self._closing_in_progress = False
        self._on_close()
