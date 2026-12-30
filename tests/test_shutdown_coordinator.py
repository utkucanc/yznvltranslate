from core.shutdown_coordinator import GracefulShutdownCoordinator


class _FakeEvent:
    def __init__(self):
        self.accepted = False
        self.ignored = False

    def accept(self):
        self.accepted = True

    def ignore(self):
        self.ignored = True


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
        self.running = running
        self.finished = _FakeSignal()


class _FakeController:
    def __init__(self, running=True):
        self.thread = _FakeThread(running=running)
        self.stop_called = False

    def is_running(self):
        return self.thread.running

    def stop(self):
        self.stop_called = True

    def finish(self):
        self.thread.running = False
        self.thread.finished.emit()


def test_close_immediately_when_no_workers_running():
    ctrl = _FakeController(running=False)
    closed = []
    timers = []

    coord = GracefulShutdownCoordinator(
        lambda: [ctrl],
        on_close=lambda: closed.append(True),
        start_timer=lambda ms, cb: timers.append((ms, cb)) or "timer",
        confirm_stop=lambda: True,
        confirm_force_close=lambda: True,
    )

    ev = _FakeEvent()
    result = coord.handle_close_event(ev)

    assert result == "accepted"
    assert ev.accepted is True
    assert ev.ignored is False
    assert closed == []
    assert timers == []


def test_close_deferred_and_completes_when_workers_finish():
    c1 = _FakeController(running=True)
    c2 = _FakeController(running=True)
    closed = []
    stopped_timers = []
    active_timers = []

    def _start_timer(ms, cb):
        tok = ("timer", ms, cb)
        active_timers.append(tok)
        return tok

    coord = GracefulShutdownCoordinator(
        lambda: [c1, c2],
        on_close=lambda: closed.append(True),
        start_timer=_start_timer,
        stop_timer=lambda t: stopped_timers.append(t),
        confirm_stop=lambda: True,
        confirm_force_close=lambda: False,
        timeout_ms=5000,
    )

    ev = _FakeEvent()
    result = coord.handle_close_event(ev)

    assert result == "deferred"
    assert ev.ignored is True
    assert c1.stop_called and c2.stop_called
    assert len(active_timers) == 1
    assert active_timers[0][1] == 5000
    assert closed == []

    # Birinci işçi bitince henüz kapanmamalı
    c1.finish()
    assert closed == []

    # İkinci işçi de bitince zamanlayıcı durdurulup kapanmalı
    c2.finish()
    assert len(stopped_timers) == 1
    assert closed == [True]

    # Yeniden tetiklenen closeEvent doğrudan kabul edilmeli
    ev2 = _FakeEvent()
    assert coord.handle_close_event(ev2) == "accepted"
    assert ev2.accepted is True


def test_close_timeout_asks_force_close_or_continues_waiting():
    c1 = _FakeController(running=True)
    closed = []
    force_answers = iter([False, True])
    timer_callbacks = []

    def _start_timer(ms, cb):
        timer_callbacks.append(cb)
        return cb

    coord = GracefulShutdownCoordinator(
        lambda: [c1],
        on_close=lambda: closed.append(True),
        start_timer=_start_timer,
        stop_timer=lambda t: None,
        confirm_stop=lambda: True,
        confirm_force_close=lambda: next(force_answers),
        timeout_ms=5000,
    )

    ev = _FakeEvent()
    assert coord.handle_close_event(ev) == "deferred"
    assert len(timer_callbacks) == 1

    # İlk zaman aşımında kullanıcı beklemeyi seçer -> kapanmaz, yeni timer başlar
    timer_callbacks[0]()
    assert closed == []
    assert len(timer_callbacks) == 2

    # İkinci zaman aşımında kullanıcı zorla kapatmayı seçer -> kapanır
    timer_callbacks[1]()
    assert closed == [True]


def test_close_cancelled_by_user_does_not_stop_workers():
    c1 = _FakeController(running=True)
    coord = GracefulShutdownCoordinator(
        lambda: [c1],
        on_close=lambda: None,
        start_timer=lambda ms, cb: None,
        confirm_stop=lambda: False,
        confirm_force_close=lambda: True,
    )

    ev = _FakeEvent()
    assert coord.handle_close_event(ev) == "cancelled"
    assert ev.ignored is True
    assert c1.stop_called is False
