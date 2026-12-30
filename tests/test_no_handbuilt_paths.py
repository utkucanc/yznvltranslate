import ast
import os
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from core.path_resolver import (
    get_config_path,
    get_subfolder_path,
    get_terminology_path,
    resolve_project_path,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
ALLOWED_CWD_SECOND_ARGS = {"AppConfigs", "Project"}
# AppConfigs (M6) ve kök dizin JS şablonu dışındaki değişkenlerle os.path.join(os.getcwd(), <var>) yasaktır.
ALLOWED_CWD_VAR_NAMES = {"config_folder", "js_filename"}


def _find_handbuilt_path_violations() -> list[str]:
    """ui/ ve core/ altındaki dosyalarda yasaklı elle kurulmuş yol kalıplarını arar."""
    violations: list[str] = []
    scan_dirs = [REPO_ROOT / "core", REPO_ROOT / "ui"]

    for base_dir in scan_dirs:
        if not base_dir.exists():
            continue
        for py_file in sorted(base_dir.rglob("*.py")):
            rel_path = py_file.relative_to(REPO_ROOT).as_posix()
            if rel_path == "core/path_resolver.py" or "/tests/" in rel_path:
                continue

            source = py_file.read_text(encoding="utf-8")
            tree = ast.parse(source, filename=rel_path)

            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue
                func = node.func
                is_os_path_join = (
                    isinstance(func, ast.Attribute)
                    and func.attr == "join"
                    and isinstance(func.value, ast.Attribute)
                    and func.value.attr == "path"
                    and isinstance(func.value.value, ast.Name)
                    and func.value.value.id == "os"
                )
                if not is_os_path_join:
                    continue

                args = node.args
                # 1) os.path.join(os.getcwd(), <değişken/yasaklı>)
                if len(args) >= 2 and isinstance(args[0], ast.Call):
                    first_call = args[0].func
                    is_getcwd = (
                        isinstance(first_call, ast.Attribute)
                        and first_call.attr == "getcwd"
                        and isinstance(first_call.value, ast.Name)
                        and first_call.value.id == "os"
                    )
                    if is_getcwd:
                        second = args[1]
                        is_allowed_const = (
                            isinstance(second, ast.Constant)
                            and isinstance(second.value, str)
                            and second.value in ALLOWED_CWD_SECOND_ARGS
                        )
                        is_allowed_var = (
                            isinstance(second, ast.Name)
                            and second.id in ALLOWED_CWD_VAR_NAMES
                        )
                        if not (is_allowed_const or is_allowed_var):
                            violations.append(
                                f"{rel_path}:{node.lineno} — os.path.join(os.getcwd(), ...)"
                            )

                # 2) os.path.join(..., 'config', 'config.ini')
                for idx in range(len(args) - 1):
                    cur_arg = args[idx]
                    nxt_arg = args[idx + 1]
                    if (
                        isinstance(cur_arg, ast.Constant)
                        and cur_arg.value == "config"
                        and isinstance(nxt_arg, ast.Constant)
                        and nxt_arg.value == "config.ini"
                    ):
                        violations.append(
                            f"{rel_path}:{node.lineno} — 'config', 'config.ini' elle birleştirme"
                        )

    return violations


def test_no_handbuilt_project_or_config_paths():
    violations = _find_handbuilt_path_violations()
    assert not violations, "Elle kurulmuş proje/config yolları bulundu:\n" + "\n".join(violations)


def _create_project(base: Path, name: str, *, new_structure: bool, dl_count: int, tr_count: int) -> Path:
    proj_dir = (base / "Project" / name) if new_structure else (base / name)
    cfg_dir = proj_dir / "config"
    dl_dir = proj_dir / ("download" if new_structure else "dwnld")
    tr_dir = proj_dir / ("translate" if new_structure else "trslt")

    cfg_dir.mkdir(parents=True, exist_ok=True)
    dl_dir.mkdir(parents=True, exist_ok=True)
    tr_dir.mkdir(parents=True, exist_ok=True)

    (cfg_dir / "config.ini").write_text("[API]\ntranslation_provider = llm\n", encoding="utf-8")
    (cfg_dir / "terminology.json").write_text('{"terms": []}', encoding="utf-8")

    for i in range(1, dl_count + 1):
        (dl_dir / f"ch{i}.txt").write_text(f"source {i}", encoding="utf-8")
    for i in range(1, tr_count + 1):
        (tr_dir / f"translated_ch{i}.txt").write_text(f"translated {i}", encoding="utf-8")

    return proj_dir


def test_resolve_and_config_paths_for_new_and_legacy_projects(tmp_path):
    proj_a = _create_project(tmp_path, "a", new_structure=True, dl_count=2, tr_count=2)
    proj_b = _create_project(tmp_path, "b", new_structure=False, dl_count=3, tr_count=1)

    assert os.path.normpath(resolve_project_path("a", str(tmp_path))) == os.path.normpath(str(proj_a))
    assert os.path.normpath(resolve_project_path("b", str(tmp_path))) == os.path.normpath(str(proj_b))

    assert os.path.normpath(get_config_path(str(proj_a))) == os.path.normpath(str(proj_a / "config" / "config.ini"))
    assert os.path.normpath(get_config_path(str(proj_b))) == os.path.normpath(str(proj_b / "config" / "config.ini"))

    assert os.path.normpath(get_terminology_path(str(proj_a))) == os.path.normpath(
        str(proj_a / "config" / "terminology.json")
    )
    assert os.path.normpath(get_terminology_path(str(proj_b))) == os.path.normpath(
        str(proj_b / "config" / "terminology.json")
    )


def test_project_page_counts_both_new_and_legacy_projects(tmp_path, monkeypatch):
    _create_project(tmp_path, "a", new_structure=True, dl_count=2, tr_count=2)
    _create_project(tmp_path, "b", new_structure=False, dl_count=3, tr_count=1)

    monkeypatch.chdir(tmp_path)

    from ui.project_page import _count_projects, _read_project_meta

    total, active, done = _count_projects()
    assert total == 2
    assert done == 1
    assert active == 1

    meta_a = _read_project_meta("a")
    assert os.path.normpath(meta_a["_path"]) == os.path.normpath(str(tmp_path / "Project" / "a"))


def test_preview_and_json_output_resolve_new_structure_project(tmp_path, monkeypatch):
    proj_a = _create_project(tmp_path, "a", new_structure=True, dl_count=1, tr_count=1)
    monkeypatch.chdir(tmp_path)

    # 1. FileTableInteractions.show_file_preview yeni yapıdaki Project/a/translate dosyasını açmalı
    from ui.file_table_interactions import FileTableInteractions

    win = MagicMock()
    proj_item = MagicMock()
    proj_item.text.return_value = "a"
    win.project_list.currentItem.return_value = proj_item

    tr_item = MagicMock()
    tr_item.text.return_value = "translated_ch1.txt"
    orig_item = MagicMock()
    orig_item.text.return_value = "ch1.txt"
    win.file_table.currentRow.return_value = 0
    win.file_table.item.side_effect = lambda r, c: tr_item if c == 2 else orig_item

    with patch("ui.file_table_interactions.FilePreviewDialog") as mock_dlg:
        FileTableInteractions(win).show_file_preview()
        mock_dlg.assert_called_once()
        preview_path = mock_dlg.call_args[0][0]
        assert os.path.normpath(preview_path) == os.path.normpath(str(proj_a / "translate" / "translated_ch1.txt"))

    # 2. _run_json_output yeni yapıdaki Project/a/translate dosyasını toplamalı
    from ui.menu_bar_builder import _run_json_output

    win.file_table.rowCount.return_value = 1
    win.json_worker.isRunning.return_value = False
    chk_item = MagicMock()
    from PySide6.QtCore import Qt

    chk_item.checkState.return_value = Qt.CheckState.Checked
    win.file_table.item.side_effect = lambda r, c: chk_item if c == 0 else tr_item

    with patch("core.workers.jsonoutput.JsonOutputWorker") as mock_worker_cls:
        mock_worker = MagicMock()
        mock_worker_cls.return_value = mock_worker
        _run_json_output(win)
        mock_worker_cls.assert_called_once()
        selected_files, resolved_proj_path, resolved_name = mock_worker_cls.call_args[0]
        assert [os.path.normpath(p) for p in selected_files] == [
            os.path.normpath(str(proj_a / "translate" / "translated_ch1.txt"))
        ]
        assert os.path.normpath(resolved_proj_path) == os.path.normpath(str(proj_a))
        assert resolved_name == "a"
