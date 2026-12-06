"""
tests/test_system_actions.py — core/system_actions.py platform komut ve hata testleri.
Qt gerektirmez. `subprocess.run` ve `sys.platform` monkeypatch ile test edilir.
"""

import subprocess
import sys
from types import SimpleNamespace

import pytest

from core import system_actions


@pytest.mark.parametrize(
    "platform,delay,expected_cmd",
    [
        ("win32", 60, ["shutdown", "/s", "/t", "60"]),
        ("win32", 0, ["shutdown", "/s", "/t", "0"]),
        ("linux", 60, ["shutdown", "-P", "+1"]),
        ("linux", 90, ["shutdown", "-P", "+2"]),
        ("darwin", 60, ["osascript", "-e", 'tell application "System Events" to shut down']),
    ],
)
def test_schedule_shutdown_commands_per_platform(monkeypatch, platform, delay, expected_cmd):
    captured = {}

    def _fake_run(cmd, **kwargs):
        captured["cmd"] = cmd
        captured["kwargs"] = kwargs
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(sys, "platform", platform)
    monkeypatch.setattr(subprocess, "run", _fake_run)

    ok, msg = system_actions.schedule_shutdown(delay)
    assert ok is True
    assert msg
    assert captured["cmd"] == expected_cmd
    assert captured["kwargs"]["shell"] is False


def test_schedule_shutdown_unsupported_platform(monkeypatch):
    monkeypatch.setattr(sys, "platform", "freebsd13")
    ok, msg = system_actions.schedule_shutdown(60)
    assert ok is False
    assert "freebsd13" in msg


def test_schedule_shutdown_failure_returns_reason(monkeypatch):
    def _fake_run(cmd, **kwargs):
        return SimpleNamespace(returncode=1, stdout="", stderr="Access is denied.")

    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(subprocess, "run", _fake_run)

    ok, msg = system_actions.schedule_shutdown(60)
    assert ok is False
    assert "Access is denied." in msg


@pytest.mark.parametrize(
    "platform,expected_cmd",
    [
        ("win32", ["shutdown", "/a"]),
        ("linux", ["shutdown", "-c"]),
    ],
)
def test_cancel_shutdown_supported_platforms(monkeypatch, platform, expected_cmd):
    captured = {}

    def _fake_run(cmd, **kwargs):
        captured["cmd"] = cmd
        captured["kwargs"] = kwargs
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(sys, "platform", platform)
    monkeypatch.setattr(subprocess, "run", _fake_run)

    ok, msg = system_actions.cancel_shutdown()
    assert ok is True
    assert msg
    assert captured["cmd"] == expected_cmd
    assert captured["kwargs"]["shell"] is False


def test_cancel_shutdown_unsupported_on_macos(monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    ok, msg = system_actions.cancel_shutdown()
    assert ok is False
    assert "darwin" in msg or "desteklenmiyor" in msg.lower() or "supported" in msg.lower()
