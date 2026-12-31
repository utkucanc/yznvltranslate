from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from core.archive_manager import ArchiveManager
from core.workers.archive_worker import ArchiveWorker


def _format_size(num_bytes: int) -> str:
    value = float(num_bytes)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            return f"{value:.1f} {unit}"
        value /= 1024
    return f"{num_bytes} B"


class ArchivePage(QWidget):
    # MainWindow'un proje listesini yenilemesi için sinyal
    projects_changed = Signal()

    def __init__(
        self,
        archive_db_path: str | Path,
        projects_root_dir: str | Path,
        active_project_name_getter=None,
        parent=None,
    ):
        super().__init__(parent)
        self.archive_db_path = Path(archive_db_path)
        self.projects_root_dir = Path(projects_root_dir)
        self._get_active_project_name = active_project_name_getter
        self._manager = ArchiveManager(self.archive_db_path)
        self._worker: ArchiveWorker | None = None
        self._errors: list[str] = []

        self._build_ui()
        self.refresh_all()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(10)

        header = QHBoxLayout()
        title = QLabel("Proje Arşivi")
        title.setStyleSheet("font-size: 16px; font-weight: bold;")
        header.addWidget(title)
        header.addStretch()

        self.refresh_btn = QPushButton("Yenile")
        self.refresh_btn.clicked.connect(self.refresh_all)
        header.addWidget(self.refresh_btn)
        root.addLayout(header)

        self.tabs = QTabWidget()
        root.addWidget(self.tabs, 1)

        # --- Sekme 1: Aktif Projeler ---
        active_tab = QWidget()
        active_layout = QVBoxLayout(active_tab)

        self.active_table = QTableWidget(0, 4)
        self.active_table.setHorizontalHeaderLabels(
            ["Proje Adı", "İndirilen (.txt)", "Çevrilen (.txt)", "Klasör Yolu"]
        )
        self._setup_table(self.active_table)
        active_layout.addWidget(self.active_table, 1)

        active_btns = QHBoxLayout()
        active_btns.addWidget(QLabel("İpucu: Ctrl veya Shift ile birden fazla proje seçebilirsiniz."))
        active_btns.addStretch()
        self.archive_btn = QPushButton("Seçilenleri Arşivle")
        self.archive_btn.clicked.connect(self._on_archive_clicked)
        active_btns.addWidget(self.archive_btn)
        active_layout.addLayout(active_btns)

        self.tabs.addTab(active_tab, "Aktif Projeler")

        # --- Sekme 2: Arşivlenmiş Projeler ---
        archived_tab = QWidget()
        archived_layout = QVBoxLayout(archived_tab)

        self.archived_table = QTableWidget(0, 6)
        self.archived_table.setHorizontalHeaderLabels(
            ["Proje Adı", "Arşiv Tarihi", "Ham / Çeviri", "Orijinal Boyut", "Arşiv Boyutu", "Tamamlanan"]
        )
        self._setup_table(self.archived_table)
        archived_layout.addWidget(self.archived_table, 1)

        archived_btns = QHBoxLayout()
        self.optimize_btn = QPushButton("Arşivi Optimize Et (VACUUM)")
        self.optimize_btn.clicked.connect(self._on_optimize_clicked)
        archived_btns.addWidget(self.optimize_btn)

        archived_btns.addStretch()

        self.delete_btn = QPushButton("Arşivden Kalıcı Sil")
        self.delete_btn.clicked.connect(self._on_delete_archived_clicked)
        archived_btns.addWidget(self.delete_btn)

        self.restore_btn = QPushButton("Seçilenleri Geri Yükle")
        self.restore_btn.clicked.connect(self._on_restore_clicked)
        archived_btns.addWidget(self.restore_btn)
        archived_layout.addLayout(archived_btns)

        self.tabs.addTab(archived_tab, "Arşivlenmiş Projeler")

        # --- Alt Durum ve İlerleme Alanı ---
        self.status_label = QLabel("Hazır.")
        self.progress_bar = QProgressBar()
        self.progress_bar.setVisible(False)
        root.addWidget(self.status_label)
        root.addWidget(self.progress_bar)

    def _setup_table(self, table: QTableWidget) -> None:
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.verticalHeader().setVisible(False)
        table.horizontalHeader().setStretchLastSection(True)
        table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)

    def _set_busy(self, busy: bool) -> None:
        self.refresh_btn.setEnabled(not busy)
        self.archive_btn.setEnabled(not busy)
        self.restore_btn.setEnabled(not busy)
        self.delete_btn.setEnabled(not busy)
        self.optimize_btn.setEnabled(not busy)
        self.progress_bar.setVisible(busy)

    def refresh_all(self) -> None:
        self._load_active_projects()
        self._load_archived_projects()

    def _load_active_projects(self) -> None:
        self.active_table.setRowCount(0)
        if not self.projects_root_dir.is_dir():
            return

        dirs = sorted(
            [p for p in self.projects_root_dir.iterdir() if p.is_dir()],
            key=lambda p: p.name.lower(),
        )
        for row, p_dir in enumerate(dirs):
            # Sadece gerçek proje klasörlerini listele
            if not (p_dir / "config").is_dir() and not (p_dir / "download").is_dir():
                continue

            dl_count = sum(1 for f in (p_dir / "download").glob("*.txt")) if (p_dir / "download").is_dir() else 0
            tr_count = sum(1 for f in (p_dir / "translate").glob("*.txt")) if (p_dir / "translate").is_dir() else 0

            self.active_table.insertRow(row)
            name_item = QTableWidgetItem(p_dir.name)
            name_item.setData(Qt.ItemDataRole.UserRole, str(p_dir))

            self.active_table.setItem(row, 0, name_item)
            self.active_table.setItem(row, 1, QTableWidgetItem(str(dl_count)))
            self.active_table.setItem(row, 2, QTableWidgetItem(str(tr_count)))
            self.active_table.setItem(row, 3, QTableWidgetItem(str(p_dir)))

    def _load_archived_projects(self) -> None:
        self.archived_table.setRowCount(0)
        records = self._manager.list_projects()
        for row, rec in enumerate(records):
            self.archived_table.insertRow(row)
            name_item = QTableWidgetItem(rec["name"])
            name_item.setData(Qt.ItemDataRole.UserRole, rec)

            archived_date = rec["archived_at"][:19].replace("T", " ")
            self.archived_table.setItem(row, 0, name_item)
            self.archived_table.setItem(row, 1, QTableWidgetItem(archived_date))
            self.archived_table.setItem(row, 2, QTableWidgetItem(f"{rec['download_count']} / {rec['translated_count']}"))
            self.archived_table.setItem(row, 3, QTableWidgetItem(_format_size(rec["original_size"])))
            self.archived_table.setItem(row, 4, QTableWidgetItem(_format_size(rec["stored_size"])))
            self.archived_table.setItem(row, 5, QTableWidgetItem(str(rec["completed_count"])))

    def _selected_rows(self, table: QTableWidget) -> list[int]:
        return sorted({idx.row() for idx in table.selectionModel().selectedRows()})

    def _on_archive_clicked(self) -> None:
        rows = self._selected_rows(self.active_table)
        if not rows:
            QMessageBox.information(self, "Seçim Yok", "Lütfen arşivlemek için en az bir proje seçin.")
            return

        active_name = self._get_active_project_name() if self._get_active_project_name else None
        items = []
        for r in rows:
            item = self.active_table.item(r, 0)
            name = item.text()
            if active_name and name == active_name:
                QMessageBox.warning(
                    self,
                    "Açık Proje",
                    f"'{name}' şu anda uygulamada açık. Arşivlemeden önce başka bir projeye geçin.",
                )
                return
            items.append({"name": name, "path": item.data(Qt.ItemDataRole.UserRole)})

        reply = QMessageBox.question(
            self,
            "Arşivlemeyi Onayla",
            f"{len(items)} proje arşiv veritabanına taşınacak ve diskteki klasörleri silinecek. Devam edilsin mi?",
        )
        if reply != QMessageBox.StandardButton.Yes:
            return

        self._start_worker("archive_batch", items=items)

    def _on_restore_clicked(self) -> None:
        rows = self._selected_rows(self.archived_table)
        if not rows:
            QMessageBox.information(self, "Seçim Yok", "Lütfen geri yüklemek için en az bir proje seçin.")
            return

        items = []
        for r in rows:
            rec = self.archived_table.item(r, 0).data(Qt.ItemDataRole.UserRole)
            target_dir = Path(rec["original_path"])
            if not target_dir.parent.exists():
                target_dir = self.projects_root_dir / rec["name"]
            items.append({"id": rec["id"], "name": rec["name"], "target_dir": str(target_dir)})

        self._start_worker("restore_batch", items=items)

    def _on_delete_archived_clicked(self) -> None:
        rows = self._selected_rows(self.archived_table)
        if not rows:
            return

        reply = QMessageBox.question(
            self,
            "Kalıcı Silme",
            f"Seçilen {len(rows)} proje arşivden kalıcı olarak silinecek. Bu işlem geri alınamaz. Devam edilsin mi?",
        )
        if reply != QMessageBox.StandardButton.Yes:
            return

        for r in rows:
            rec = self.archived_table.item(r, 0).data(Qt.ItemDataRole.UserRole)
            self._manager.delete_archived_project(rec["id"])

        self.refresh_all()
        self.status_label.setText(f"{len(rows)} proje arşivden silindi.")

    def _on_optimize_clicked(self) -> None:
        self._start_worker("optimize")

    def _start_worker(self, mode: str, items: list[dict] | None = None) -> None:
        self._errors.clear()
        self._set_busy(True)
        self.progress_bar.setRange(0, 0)

        self._worker = ArchiveWorker(
            db_path=self.archive_db_path,
            mode=mode,
            items=items,
            delete_source=True,
            delete_from_archive=True,
            parent=self,
        )
        self._worker.progress.connect(self._on_progress)
        self._worker.item_done.connect(self._on_item_done)
        self._worker.finished_all.connect(self._on_finished_all)
        self._worker.failed.connect(self._on_failed)
        self._worker.start()

    def _on_progress(self, current: int, total: int, message: str) -> None:
        if total > 0:
            self.progress_bar.setRange(0, total)
            self.progress_bar.setValue(current)
        else:
            self.progress_bar.setRange(0, 0)
        self.status_label.setText(message)

    def _on_item_done(self, name: str, ok: bool, message: str) -> None:
        if not ok:
            self._errors.append(f"{name}: {message}")

    def _on_finished_all(self, mode: str) -> None:
        self._set_busy(False)
        self.refresh_all()
        if mode in ("archive_batch", "restore_batch"):
            self.projects_changed.emit()

        if self._errors:
            QMessageBox.warning(
                self,
                "Bazı Hatalar Oluştu",
                "İşlem tamamlandı ancak şu projelerde hata alındı:\n\n" + "\n".join(self._errors),
            )
            self.status_label.setText(f"Tamamlandı ({len(self._errors)} hata).")
        else:
            self.status_label.setText("İşlem başarıyla tamamlandı.")

    def _on_failed(self, err: str) -> None:
        self._set_busy(False)
        QMessageBox.critical(self, "Arşiv Hatası", err)
        self.status_label.setText(f"Hata: {err}")