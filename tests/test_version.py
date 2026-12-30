import json
from pathlib import Path

import version

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_version_single_source_across_setup_splash_and_about():
    expected = version.__version__
    assert expected == "3.3.0"

    setup_src = (REPO_ROOT / "setup.py").read_text(encoding="utf-8")
    assert '"version.py"' in setup_src
    assert 'APP_VERSION = _version_ns["__version__"]' in setup_src
    assert '"version",' in setup_src
    assert f'APP_VERSION = "{expected}"' not in setup_src

    splash_src = (REPO_ROOT / "ui" / "splash_screen.py").read_text(encoding="utf-8")
    assert "from version import __version__" in splash_src
    assert "3.1.0" not in splash_src

    main_src = (REPO_ROOT / "main_window.py").read_text(encoding="utf-8")
    assert "from version import __version__" in main_src
    assert "2.4.0" not in main_src

    for locale_name in ("tr.json", "en.json"):
        data = json.loads((REPO_ROOT / "AppConfigs" / "locales" / locale_name).read_text(encoding="utf-8"))
        about_text = data["main_window"]["about_text"]
        assert "{version}" in about_text
        assert "2.4.0" not in about_text
        assert expected in about_text.format(version=expected)
