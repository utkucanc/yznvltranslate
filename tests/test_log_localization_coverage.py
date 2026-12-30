"""
tests/test_log_localization_coverage.py — tr_log satır numarasından bağımsız arama ve
İngilizce şablon kapsamı regresyon testleri.
"""

import ast
import json
import re
from pathlib import Path

from core.localization import LogLocalizationManager

REPO_ROOT = Path(__file__).resolve().parent.parent
BASELINE_PATH = REPO_ROOT / "tests" / "data" / "log_missing_baseline.json"
TR_LOCALE_PATH = REPO_ROOT / "AppConfigs" / "locales" / "logger.json"
EN_LOCALE_PATH = REPO_ROOT / "AppConfigs" / "locales" / "loggeren.json"


def _flatten_locale(data: dict, prefix: str = "") -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    for key, val in data.items():
        mod = f"{prefix}.{key}" if prefix else key
        if isinstance(val, list):
            out[mod] = val
        elif isinstance(val, dict):
            out.update(_flatten_locale(val, mod))
    return out


def _expr_to_template(node: ast.AST) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        parts: list[str] = []
        for item in node.values:
            if isinstance(item, ast.Constant) and isinstance(item.value, str):
                parts.append(item.value)
            elif isinstance(item, ast.FormattedValue):
                parts.append("{" + ast.unparse(item.value) + "}")
        return "".join(parts)
    return None


def _normalize_template(text: str) -> str:
    return re.sub(r"\{[^{}]+\}", "{}", text).strip()


def test_tr_log_coverage_against_baseline():
    tr_flat = _flatten_locale(json.loads(TR_LOCALE_PATH.read_text(encoding="utf-8")))
    en_flat = _flatten_locale(json.loads(EN_LOCALE_PATH.read_text(encoding="utf-8")))
    baseline_items = json.loads(BASELINE_PATH.read_text(encoding="utf-8"))
    baseline = {(item["module"], item["template"]) for item in baseline_items}

    missing_now: set[tuple[str, str]] = set()
    for py_file in sorted(REPO_ROOT.rglob("*.py")):
        if any(part in ("tests", "build", "dist", ".git", "__pycache__") for part in py_file.parts):
            continue
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id == "tr_log"
                and len(node.args) >= 3
                and isinstance(node.args[0], ast.Constant)
                and isinstance(node.args[0].value, str)
            ):
                mod = node.args[0].value
                msg_tpl = _expr_to_template(node.args[2])
                if msg_tpl is None:
                    continue
                norm = _normalize_template(msg_tpl)
                tr_entries = tr_flat.get(mod, [])
                en_entries = en_flat.get(mod, [])
                en_lines = {e.get("line") for e in en_entries if isinstance(e, dict)}
                matched = [e for e in tr_entries if _normalize_template(e.get("message", "")) == norm]
                if not matched or not any(e.get("line") in en_lines for e in matched):
                    missing_now.add((mod, norm))

    new_missing = sorted(missing_now - baseline)
    assert not new_missing, f"Yeni eksik tr_log İngilizce şablonları bulundu: {new_missing}"


def test_tr_log_ignores_shifted_line_number_in_english():
    mgr = LogLocalizationManager()
    orig_lang = mgr.current_lang
    orig_log_data = mgr.log_data
    orig_fallback = mgr.fallback_log_data
    try:
        mgr.fallback_log_data = json.loads(TR_LOCALE_PATH.read_text(encoding="utf-8"))
        mgr.log_data = json.loads(EN_LOCALE_PATH.read_text(encoding="utf-8"))
        mgr.current_lang = "en"

        # logger.json içinde line=78 olan kayıt; bilerek sapmış satır numarası (99999) verilir.
        translated = mgr.get_log("ui.app_settings_dialog", 99999, "app_settings.json okunamadı: izin yok")
        assert translated == "app_settings.json could not be read: izin yok"
    finally:
        mgr.current_lang = orig_lang
        mgr.log_data = orig_log_data
        mgr.fallback_log_data = orig_fallback


def test_tr_log_preserves_turkish_behavior():
    mgr = LogLocalizationManager()
    orig_lang = mgr.current_lang
    try:
        mgr.current_lang = "tr"
        msg = "app_settings.json okunamadı: izin yok"
        assert mgr.get_log("ui.app_settings_dialog", 99999, msg) == msg
    finally:
        mgr.current_lang = orig_lang
