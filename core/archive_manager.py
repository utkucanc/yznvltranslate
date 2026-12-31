import os
import shutil
import sqlite3
import zlib
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path

ProgressCallback = Callable[[int, int, str], None]

# Zaten sıkıştırılmış formatlarda tekrar zlib çalıştırmamak için
SKIP_COMPRESS_EXTS = {".epub", ".zip", ".7z", ".rar", ".png", ".jpg", ".jpeg", ".webp"}


class ArchiveManager:
    def __init__(self, db_path: str | Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA foreign_keys=ON;")
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS archived_projects (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    original_path TEXT NOT NULL,
                    archived_at TEXT NOT NULL,
                    file_count INTEGER NOT NULL,
                    download_count INTEGER NOT NULL DEFAULT 0,
                    translated_count INTEGER NOT NULL DEFAULT 0,
                    completed_count INTEGER NOT NULL DEFAULT 0,
                    original_size INTEGER NOT NULL,
                    stored_size INTEGER NOT NULL
                );

                CREATE TABLE IF NOT EXISTS archived_files (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    project_id INTEGER NOT NULL,
                    relative_path TEXT NOT NULL,
                    original_size INTEGER NOT NULL,
                    is_compressed INTEGER NOT NULL DEFAULT 1,
                    content_blob BLOB NOT NULL,
                    FOREIGN KEY (project_id) REFERENCES archived_projects(id) ON DELETE CASCADE
                );

                CREATE INDEX IF NOT EXISTS idx_archived_files_project_id
                ON archived_files(project_id);
                """
            )

    def _safe_rmtree(self, path: Path) -> None:
        """Salt okunur dosyaları temizleyerek klasörü siler."""
        def _on_error(func, fpath, _exc):
            os.chmod(fpath, 0o666)
            func(fpath)

        shutil.rmtree(path, onerror=_on_error)

    def list_projects(self) -> list[dict]:
        """BLOB verilerini okumadan özet bilgileri hızlıca döner."""
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, name, original_path, archived_at,
                       file_count, download_count, translated_count, completed_count,
                       original_size, stored_size
                FROM archived_projects
                ORDER BY archived_at DESC
                """
            ).fetchall()
            return [dict(row) for row in rows]

    def archive_project(
        self,
        project_dir: str | Path,
        project_name: str | None = None,
        delete_source: bool = True,
        progress_cb: ProgressCallback | None = None,
    ) -> int:
        src_dir = Path(project_dir)
        if not src_dir.is_dir():
            raise FileNotFoundError(f"Proje klasörü bulunamadı: {src_dir}")

        files = [
            p for p in src_dir.rglob("*")
            if p.is_file() and not p.name.endswith(".tmp")
        ]
        total = len(files)
        name = project_name or src_dir.name
        archived_at = datetime.now(timezone.utc).isoformat()

        file_records: list[tuple[str, int, int, bytes]] = []
        original_total = 0
        stored_total = 0
        download_count = 0
        translated_count = 0
        completed_count = 0

        for idx, file_path in enumerate(files, start=1):
            rel_path = file_path.relative_to(src_dir).as_posix()
            parts = rel_path.split("/")

            # Klasör bazlı bölüm/dosya sayaçları
            if parts[0] == "download" and file_path.suffix.lower() == ".txt":
                download_count += 1
            elif parts[0] == "translate" and len(parts) == 2 and file_path.suffix.lower() == ".txt":
                translated_count += 1
            elif parts[0] == "completed":
                completed_count += 1

            raw_data = file_path.read_bytes()
            if file_path.suffix.lower() in SKIP_COMPRESS_EXTS:
                blob = raw_data
                is_compressed = 0
            else:
                blob = zlib.compress(raw_data, level=6)
                is_compressed = 1

            original_total += len(raw_data)
            stored_total += len(blob)
            file_records.append((rel_path, len(raw_data), is_compressed, blob))

            if progress_cb:
                progress_cb(idx, total, f"İşleniyor: {rel_path}")

        with self._connect() as conn:
            cursor = conn.execute(
                """
                INSERT INTO archived_projects (
                    name, original_path, archived_at,
                    file_count, download_count, translated_count, completed_count,
                    original_size, stored_size
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    name, str(src_dir), archived_at,
                    total, download_count, translated_count, completed_count,
                    original_total, stored_total,
                ),
            )
            project_id = int(cursor.lastrowid)

            conn.executemany(
                """
                INSERT INTO archived_files (
                    project_id, relative_path, original_size, is_compressed, content_blob
                )
                VALUES (?, ?, ?, ?, ?)
                """,
                [
                    (project_id, rel, size, comp, blob)
                    for rel, size, comp, blob in file_records
                ],
            )

        if delete_source:
            self._safe_rmtree(src_dir)

        return project_id

    def restore_project(
        self,
        project_id: int,
        target_dir: str | Path,
        delete_from_archive: bool = True,
        progress_cb: ProgressCallback | None = None,
    ) -> Path:
        dest_dir = Path(target_dir)
        if dest_dir.exists() and any(dest_dir.iterdir()):
            raise FileExistsError(f"Hedef klasör boş değil: {dest_dir}")

        with self._connect() as conn:
            project = conn.execute(
                "SELECT id FROM archived_projects WHERE id = ?",
                (project_id,),
            ).fetchone()
            if not project:
                raise ValueError(f"Arşivde proje bulunamadı (id={project_id})")

            rows = conn.execute(
                """
                SELECT relative_path, is_compressed, content_blob
                FROM archived_files
                WHERE project_id = ?
                """,
                (project_id,),
            ).fetchall()

        total = len(rows)
        dest_dir.mkdir(parents=True, exist_ok=True)

        for idx, row in enumerate(rows, start=1):
            rel_path = row["relative_path"]
            out_path = dest_dir / rel_path
            out_path.parent.mkdir(parents=True, exist_ok=True)

            raw = (
                zlib.decompress(row["content_blob"])
                if row["is_compressed"]
                else row["content_blob"]
            )
            tmp_path = out_path.with_suffix(out_path.suffix + ".tmp")
            tmp_path.write_bytes(raw)
            os.replace(tmp_path, out_path)

            if progress_cb:
                progress_cb(idx, total, f"Geri yükleniyor: {rel_path}")

        if delete_from_archive:
            self.delete_archived_project(project_id)

        return dest_dir

    def delete_archived_project(self, project_id: int) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM archived_projects WHERE id = ?", (project_id,))
            
    def count_projects(self) -> int:
        """Arşivdeki toplam proje sayısını hızlıca döner."""
        with self._connect() as conn:
            row = conn.execute("SELECT COUNT(*) FROM archived_projects").fetchone()
            return int(row[0]) if row else 0

    def optimize(self) -> None:
        conn = self._connect()
        try:
            conn.execute("VACUUM;")
        finally:
            conn.close()