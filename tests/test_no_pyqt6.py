"""Koruma testi: ui/, core/, tests/, logger.py, terminology/ ve ana .py dosyalarında eski Qt bağlama kalıntısı olmamalıdır."""

import os
import re


_FORBIDDEN = re.compile(
    r"\b("
    + "Py" + "Qt6"
    + "|" + "pyqt" + "Signal"
    + "|" + "pyqt" + "Slot"
    + "|" + "pyqt" + "Property"
    + r")\b"
    + r"|\.exec" + r"_\("
)

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_SKIP_DIRS = {".git", "__pycache__", ".venv", "venv", "dist", "build", ".pytest_cache", "legacy_build", "docs"}
_SKIP_ROOT_FILES = {"setup.py"}


def test_no_legacy_qt_binding_references():
    """Kapsam içi tüm .py dosyalarında eski bağlama referansı bulunmamalıdır."""
    hits = []
    for dirpath, dirnames, filenames in os.walk(_ROOT):
        dirnames[:] = [d for d in dirnames if d not in _SKIP_DIRS]
        for fname in sorted(filenames):
            if not fname.endswith(".py"):
                continue
            fpath = os.path.join(dirpath, fname)
            rel = os.path.relpath(fpath, _ROOT).replace("\\", "/")
            if rel in _SKIP_ROOT_FILES:
                continue
            with open(fpath, "r", encoding="utf-8") as f:
                for lineno, line in enumerate(f, 1):
                    if _FORBIDDEN.search(line):
                        hits.append(f"{rel}:{lineno}: {line.strip()}")

    assert hits == [], "Eski Qt bağlama referansları bulundu:\n" + "\n".join(hits)
