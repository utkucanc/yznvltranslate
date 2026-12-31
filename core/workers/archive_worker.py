from pathlib import Path

from PySide6.QtCore import QThread, Signal

from core.archive_manager import ArchiveManager


class ArchiveWorker(QThread):
    progress = Signal(int, int, str)       # (mevcut, toplam, durum mesajı)
    item_done = Signal(str, bool, str)     # (proje_adi, basarili_mi, mesaj)
    finished_all = Signal(str)             # (mode)
    failed = Signal(str)

    def __init__(
        self,
        db_path: str | Path,
        mode: str,
        *,
        items: list[dict] | None = None,
        delete_source: bool = True,
        delete_from_archive: bool = True,
        parent=None,
    ):
        super().__init__(parent)
        self.db_path = db_path
        self.mode = mode  # "archive_batch" | "restore_batch" | "optimize"
        self.items = items or []
        self.delete_source = delete_source
        self.delete_from_archive = delete_from_archive

    def run(self) -> None:
        try:
            manager = ArchiveManager(self.db_path)

            if self.mode == "archive_batch":
                total_projects = len(self.items)
                for p_idx, item in enumerate(self.items, start=1):
                    name = item["name"]
                    project_dir = item["path"]
                    try:
                        manager.archive_project(
                            project_dir=project_dir,
                            project_name=name,
                            delete_source=self.delete_source,
                            progress_cb=lambda c, t, m, n=name, pi=p_idx: self.progress.emit(
                                c, t, f"[{pi}/{total_projects}] {n} — {m}"
                            ),
                        )
                        self.item_done.emit(name, True, "Arşivlendi")
                    except Exception as exc:
                        self.item_done.emit(name, False, str(exc))

            elif self.mode == "restore_batch":
                total_projects = len(self.items)
                for p_idx, item in enumerate(self.items, start=1):
                    name = item["name"]
                    project_id = item["id"]
                    target_dir = item["target_dir"]
                    try:
                        manager.restore_project(
                            project_id=project_id,
                            target_dir=target_dir,
                            delete_from_archive=self.delete_from_archive,
                            progress_cb=lambda c, t, m, n=name, pi=p_idx: self.progress.emit(
                                c, t, f"[{pi}/{total_projects}] {n} — {m}"
                            ),
                        )
                        self.item_done.emit(name, True, "Geri yüklendi")
                    except Exception as exc:
                        self.item_done.emit(name, False, str(exc))

            elif self.mode == "optimize":
                self.progress.emit(0, 0, "Arşiv veritabanı optimize ediliyor...")
                manager.optimize()

            else:
                raise ValueError(f"Geçersiz worker modu: {self.mode}")

            self.finished_all.emit(self.mode)

        except Exception as exc:
            self.failed.emit(str(exc))