import json
import os
import hashlib
import shutil
import sqlite3
import tempfile
import uuid
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from backend.database import DATABASE_PATH
from backend.file_manager import STORAGE_DIR


BASE_DIR = Path(DATABASE_PATH).resolve().parent.parent
BACKUP_DIR = BASE_DIR / "storage" / "backups"
MAX_RESTORE_SIZE = 100 * 1024 * 1024


def _utc_now():
    return datetime.now(timezone.utc).isoformat()


def initialize_backup_storage():
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)


def create_database_backup():
    initialize_backup_storage()
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)

    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    filename = f"time-machine-{timestamp}-{uuid.uuid4().hex[:8]}.zip"
    backup_path = BACKUP_DIR / filename

    database_temp = tempfile.NamedTemporaryFile(
        suffix=".db",
        dir=BACKUP_DIR,
        delete=False,
    )
    database_temp_path = Path(database_temp.name)
    database_temp.close()

    source = sqlite3.connect(Path(DATABASE_PATH))
    target = sqlite3.connect(database_temp_path)
    try:
        source.backup(target)
        target.commit()
    finally:
        target.close()
        source.close()

    validate_database_file(database_temp_path)

    document_files = {}
    if STORAGE_DIR.is_dir():
        for path in sorted(STORAGE_DIR.iterdir()):
            if path.is_file():
                document_files[path.name] = hashlib.sha256(
                    path.read_bytes()
                ).hexdigest()

    manifest = {
        "id": uuid.uuid4().hex,
        "filename": filename,
        "created_at": _utc_now(),
        "kind": "time-machine-bundle",
        "format": "time-machine-backup",
        "version": 1,
        "database": "database/memories.db",
        "database_sha256": hashlib.sha256(database_temp_path.read_bytes()).hexdigest(),
        "documents": document_files,
    }

    bundle_temp = tempfile.NamedTemporaryFile(
        suffix=".zip",
        dir=BACKUP_DIR,
        delete=False,
    )
    bundle_temp_path = Path(bundle_temp.name)
    bundle_temp.close()
    try:
        with zipfile.ZipFile(bundle_temp_path, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("manifest.json", json.dumps(manifest, indent=2))
            archive.write(database_temp_path, arcname="database/memories.db")
            for name in document_files:
                archive.write(STORAGE_DIR / name, arcname=f"documents/{name}")
        os.replace(bundle_temp_path, backup_path)
    finally:
        if bundle_temp_path.exists():
            bundle_temp_path.unlink()
        if database_temp_path.exists():
            database_temp_path.unlink()

    validate_backup_bundle(backup_path)
    manifest["size_bytes"] = backup_path.stat().st_size
    return manifest


def list_backup_history():
    initialize_backup_storage()
    backups = []
    for path in list(BACKUP_DIR.glob("*.db")) + list(BACKUP_DIR.glob("*.zip")):
        try:
            if path.suffix.lower() == ".zip":
                validate_backup_bundle(path)
                kind = "bundle"
            else:
                validate_database_file(path)
                kind = "database"
            backups.append({
                "filename": path.name,
                "created_at": datetime.fromtimestamp(
                    path.stat().st_mtime,
                    tz=timezone.utc,
                ).isoformat(),
                "size_bytes": path.stat().st_size,
                "kind": kind,
            })
        except (sqlite3.DatabaseError, ValueError, zipfile.BadZipFile, json.JSONDecodeError):
            continue
    return sorted(backups, key=lambda item: item["created_at"], reverse=True)


def get_backup_path(filename):
    if not filename or Path(filename).name != filename:
        return None
    path = BACKUP_DIR / filename
    return path if path.is_file() else None


def validate_database_file(path):
    path = Path(path)
    if not path.is_file():
        raise ValueError("Backup file does not exist.")

    connection = sqlite3.connect(path)
    try:
        integrity = connection.execute("PRAGMA integrity_check").fetchone()
        if not integrity or integrity[0] != "ok":
            raise ValueError("Backup failed SQLite integrity validation.")

        tables = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        required = {"memories", "documents", "memory_attachments"}
        missing = required - tables
        if missing:
            raise ValueError(
                "Backup is missing required tables: " + ", ".join(sorted(missing))
            )

        required_columns = {
            "memories": {
                "id", "title", "content", "category", "created_at", "updated_at",
            },
            "documents": {
                "id", "original_name", "stored_name", "file_size",
                "file_type", "uploaded_at",
            },
            "memory_attachments": {
                "id", "memory_id", "document_id", "attached_at",
            },
        }
        for table, required_names in required_columns.items():
            columns = {
                row[1]
                for row in connection.execute(f'PRAGMA table_info("{table}")').fetchall()
            }
            missing_columns = required_names - columns
            if missing_columns:
                raise ValueError(
                    f'Backup table "{table}" is missing required columns: '
                    + ", ".join(sorted(missing_columns))
                )
            connection.execute(f'SELECT * FROM "{table}" LIMIT 1').fetchone()
    except sqlite3.DatabaseError as error:
        raise ValueError("Backup is not a valid SQLite database.") from error
    finally:
        connection.close()
    return True


def validate_backup_bundle(path):
    path = Path(path)
    if not path.is_file():
        raise ValueError("Backup file does not exist.")

    with zipfile.ZipFile(path, "r") as archive:
        bad_member = archive.testzip()
        if bad_member:
            raise ValueError("Backup archive contains a corrupted file.")

        names = set(archive.namelist())
        for name in names:
            member = Path(name)
            if member.is_absolute() or ".." in member.parts:
                raise ValueError("Backup archive contains an unsafe path.")

        if "manifest.json" not in names:
            raise ValueError("Backup archive is missing manifest.json.")
        manifest = json.loads(archive.read("manifest.json").decode("utf-8"))
        if (
            manifest.get("format") != "time-machine-backup"
            or manifest.get("version") != 1
        ):
            raise ValueError("Unsupported backup archive format.")
        if manifest.get("database") != "database/memories.db":
            raise ValueError("Backup archive has an invalid database path.")
        if "database/memories.db" not in names:
            raise ValueError("Backup archive is missing the SQLite database.")

        database_bytes = archive.read("database/memories.db")
        expected_database_hash = manifest.get("database_sha256")
        if expected_database_hash:
            if hashlib.sha256(database_bytes).hexdigest() != expected_database_hash:
                raise ValueError("Backup database checksum does not match.")

        database_temp = tempfile.NamedTemporaryFile(
            suffix=".db",
            dir=BACKUP_DIR,
            delete=False,
        )
        database_temp_path = Path(database_temp.name)
        try:
            database_temp.write(database_bytes)
            database_temp.close()
            validate_database_file(database_temp_path)
        finally:
            if not database_temp.closed:
                database_temp.close()
            if database_temp_path.exists():
                database_temp_path.unlink()

        document_hashes = manifest.get("documents", {})
        if not isinstance(document_hashes, dict):
            raise ValueError("Backup archive has invalid document metadata.")
        for name, expected_hash in document_hashes.items():
            if not name or Path(name).name != name:
                raise ValueError("Backup archive has an unsafe document name.")
            member_name = f"documents/{name}"
            if member_name not in names:
                raise ValueError("Backup archive is missing a documented file.")
            if hashlib.sha256(archive.read(member_name)).hexdigest() != expected_hash:
                raise ValueError("Backup document checksum does not match.")
    return True


def export_memories_json(memories):
    exported_memories = []
    for memory in memories:
        memory_copy = dict(memory)
        memory_copy["attached_document_ids"] = []
        exported_memories.append(memory_copy)

    connection = sqlite3.connect(Path(DATABASE_PATH))
    connection.row_factory = sqlite3.Row
    try:
        for memory in exported_memories:
            rows = connection.execute(
                """
                SELECT document_id, attached_at
                FROM memory_attachments
                WHERE memory_id = ?
                ORDER BY attached_at
                """,
                (memory["id"],),
            ).fetchall()
            memory["attached_documents"] = [
                {
                    "document_id": row["document_id"],
                    "attached_at": row["attached_at"],
                }
                for row in rows
            ]
            memory["attached_document_ids"] = [
                row["document_id"] for row in rows
            ]
    finally:
        connection.close()

    return {
        "format": "time-machine-memories",
        "version": 1,
        "exported_at": _utc_now(),
        "memories": exported_memories,
    }


def export_documents_json(documents):
    exported_documents = [dict(document) for document in documents]
    connection = sqlite3.connect(Path(DATABASE_PATH))
    connection.row_factory = sqlite3.Row
    try:
        for document in exported_documents:
            rows = connection.execute(
                """
                SELECT memory_id, attached_at
                FROM memory_attachments
                WHERE document_id = ?
                ORDER BY attached_at
                """,
                (document["id"],),
            ).fetchall()
            document["attached_memory_ids"] = [row["memory_id"] for row in rows]
            document["attachments"] = [
                {
                    "memory_id": row["memory_id"],
                    "attached_at": row["attached_at"],
                }
                for row in rows
            ]
    finally:
        connection.close()

    return {
        "format": "time-machine-documents",
        "version": 1,
        "exported_at": _utc_now(),
        "documents": exported_documents,
    }


def stage_and_validate_restore(content):
    if len(content) > MAX_RESTORE_SIZE:
        raise ValueError("Restore file exceeds the 100 MB limit.")
    if not content:
        raise ValueError("Restore file is empty.")

    archive_signature = content.startswith(b"PK")
    suffix = ".zip" if archive_signature else ".db"
    handle = tempfile.NamedTemporaryFile(
        suffix=suffix,
        dir=BACKUP_DIR,
        delete=False,
    )
    staged_path = Path(handle.name)
    try:
        handle.write(content)
        handle.close()
        if archive_signature:
            validate_backup_bundle(staged_path)
        else:
            validate_database_file(staged_path)
        return staged_path
    except Exception:
        handle.close()
        if staged_path.exists():
            staged_path.unlink()
        raise


def restore_database(content):
    initialize_backup_storage()
    staged_path = stage_and_validate_restore(content)

    safety_backup = None
    if DATABASE_PATH.is_file():
        safety_backup = create_database_backup()

    staged_database = None
    extraction_dir = None
    try:
        if staged_path.suffix.lower() == ".zip":
            extraction_dir = Path(tempfile.mkdtemp(dir=BACKUP_DIR))
            with zipfile.ZipFile(staged_path, "r") as archive:
                archive.extractall(extraction_dir)
            staged_database = extraction_dir / "database" / "memories.db"
        else:
            staged_database = staged_path

        os.replace(staged_database, Path(DATABASE_PATH))

        for sidecar_suffix in ("-wal", "-shm"):
            sidecar = Path(str(DATABASE_PATH) + sidecar_suffix)
            if sidecar.exists():
                sidecar.unlink()

        if staged_path.suffix.lower() == ".zip":
            manifest = json.loads(
                (extraction_dir / "manifest.json").read_text(encoding="utf-8")
            )
            STORAGE_DIR.mkdir(parents=True, exist_ok=True)
            documents_dir = extraction_dir / "documents"
            for name in manifest.get("documents", {}):
                source_file = documents_dir / name
                if source_file.is_file():
                    shutil.copyfile(source_file, STORAGE_DIR / name)

        if staged_path.exists():
            staged_path.unlink()
        if extraction_dir and extraction_dir.exists():
            shutil.rmtree(extraction_dir)
        return {
            "message": "Database restored successfully.",
            "safety_backup": safety_backup,
        }
    except Exception:
        if staged_path.exists():
            staged_path.unlink()
        if extraction_dir and extraction_dir.exists():
            shutil.rmtree(extraction_dir)
        raise
