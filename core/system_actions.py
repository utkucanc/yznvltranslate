"""
core/system_actions.py — Platforma uygun güvenli sistem kapatma/iptal yardımcıları.

`os.system` yerine `subprocess.run(..., shell=False)` ile liste biçiminde komut
çalıştırır ve her zaman `(ok: bool, message: str)` döndürür.
"""

from __future__ import annotations

import math
import subprocess
import sys

from core.localization import tr, tr_log
from logger import app_logger


def _run_command(cmd: list[str]) -> tuple[bool, str]:
    """Verilen komut listesini shell=False ile çalıştırır."""
    try:
        proc = subprocess.run(
            cmd,
            shell=False,
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode == 0:
            return True, (proc.stdout or "").strip()
        detail = (proc.stderr or "").strip() or (proc.stdout or "").strip() or f"kod={proc.returncode}"
        return False, detail
    except FileNotFoundError:
        return False, tr("system_actions.command_not_found", "Sistem komutu bulunamadı: {cmd}").format(cmd=cmd[0])
    except PermissionError as exc:
        return False, tr("system_actions.permission_denied", "Yetki hatası: {err}").format(err=exc)
    except Exception as exc:
        return False, str(exc)


def schedule_shutdown(delay_seconds: int = 60) -> tuple[bool, str]:
    """
    Bilgisayarın kapatılmasını zamanlar.

    - Windows (`win32`): `shutdown /s /t <N>`
    - Linux (`linux*`): `shutdown -P +<dakika>`
    - macOS (`darwin`): `osascript -e 'tell application "System Events" to shut down'` (yetkisiz GUI oturumu)
    """
    delay = max(0, int(delay_seconds))

    if sys.platform == "win32":
        cmd = ["shutdown", "/s", "/t", str(delay)]
    elif sys.platform == "darwin":
        cmd = ["osascript", "-e", 'tell application "System Events" to shut down']
    elif sys.platform.startswith("linux"):
        minutes = math.ceil(delay / 60) if delay > 0 else 0
        cmd = ["shutdown", "-P", f"+{minutes}"]
    else:
        return False, tr(
            "system_actions.unsupported_platform",
            "Kapatma işlemi bu platformda ({platform}) desteklenmiyor.",
        ).format(platform=sys.platform)

    ok, detail = _run_command(cmd)
    if ok:
        app_logger.info(tr_log("core.system_actions", 1, f"Sistem kapatma zamanlandı ({sys.platform})."))
        return True, tr("system_actions.shutdown_scheduled", "Bilgisayar kapatma işlemi zamanlandı.")

    app_logger.warning(tr_log("core.system_actions", 2, f"Sistem kapatma başarısız ({sys.platform}): {detail}"))
    return False, tr(
        "system_actions.shutdown_failed",
        "Bilgisayar kapatma komutu başarısız oldu: {detail}",
    ).format(detail=detail)


def cancel_shutdown() -> tuple[bool, str]:
    """
    Zamanlanmış kapatma işlemini iptal eder.

    - Windows (`win32`): `shutdown /a`
    - Linux (`linux*`): `shutdown -c`
    - macOS (`darwin`) ve diğerleri: desteklenmiyor sonucu döndürür.
    """
    if sys.platform == "win32":
        cmd = ["shutdown", "/a"]
    elif sys.platform.startswith("linux"):
        cmd = ["shutdown", "-c"]
    elif sys.platform == "darwin":
        return False, tr(
            "system_actions.cancel_unsupported",
            "Zamanlanmış kapatma iptali bu platformda ({platform}) desteklenmiyor.",
        ).format(platform=sys.platform)
    else:
        return False, tr(
            "system_actions.cancel_unsupported",
            "Zamanlanmış kapatma iptali bu platformda ({platform}) desteklenmiyor.",
        ).format(platform=sys.platform)

    ok, detail = _run_command(cmd)
    if ok:
        app_logger.info(tr_log("core.system_actions", 3, f"Sistem kapatma iptal edildi ({sys.platform})."))
        return True, tr("system_actions.shutdown_cancelled", "Zamanlanmış kapatma iptal edildi.")

    app_logger.warning(tr_log("core.system_actions", 4, f"Sistem kapatma iptali başarısız ({sys.platform}): {detail}"))
    return False, tr(
        "system_actions.cancel_failed",
        "Kapatma iptal edilemedi: {detail}",
    ).format(detail=detail)
