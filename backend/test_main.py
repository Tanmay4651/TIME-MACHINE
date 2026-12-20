"""Backend tests for the TIME MACHINE API.

Uses a temporary SQLite database and storage directory so the real
data/memories.db is never modified. Runs with the stdlib unittest module
plus FastAPI's TestClient (httpx), both already present in the project.
"""

import os
import pathlib
import shutil
import sqlite3
import tempfile
import unittest
import json
import zipfile
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend.file_manager import migrate_document_storage

_tmp_db = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
_tmp_db.close()
_tmp_storage = pathlib.Path(tempfile.mkdtemp())
_tmp_backups = pathlib.Path(tempfile.mkdtemp())

_patches = [
    patch("backend.database.DATABASE_PATH", _tmp_db.name),
    patch("backend.file_manager.DATABASE_PATH", _tmp_db.name),
    patch("backend.file_manager.STORAGE_DIR", _tmp_storage),
    patch("backend.backup_manager.BACKUP_DIR", _tmp_backups),
    patch("backend.backup_manager.DATABASE_PATH", pathlib.Path(_tmp_db.name)),
    patch("backend.backup_manager.STORAGE_DIR", _tmp_storage),
]


def _start_patches():
    for p in _patches:
        p.start()


def _stop_patches():
    for p in _patches:
        p.stop()


_start_patches()
from backend.main import app  # noqa: E402

client = TestClient(app)


class TimeMachineAPITests(unittest.TestCase):
    def setUp(self):
        connection = sqlite3.connect(_tmp_db.name)
        for table in ("memory_attachments", "documents", "memories"):
            connection.execute(f"DELETE FROM {table}")
        connection.commit()
        connection.close()
        shutil.rmtree(_tmp_storage, ignore_errors=True)
        _tmp_storage.mkdir(parents=True, exist_ok=True)
        shutil.rmtree(_tmp_backups, ignore_errors=True)
        _tmp_backups.mkdir(parents=True, exist_ok=True)

    def test_home(self):
        response = client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn("TIME MACHINE API", response.json()["message"])

    def test_create_and_list_memory(self):
        payload = {"title": "First day", "content": "I arrived in the city.", "category": "Personal"}
        response = client.post("/api/memories", json=payload)
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["title"], "First day")
        self.assertEqual(data["content"], "I arrived in the city.")
        self.assertEqual(data["category"], "Personal")
        self.assertIsInstance(data["id"], int)

        response = client.get("/api/memories")
        self.assertEqual(response.status_code, 200)
        memories = response.json()
        self.assertGreaterEqual(len(memories), 1)

    def test_stats_returns_documents_count(self):
        response = client.get("/api/stats")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertIn("total_memories", data)
        self.assertIn("total_documents", data)

    def test_update_memory(self):
        create = client.post("/api/memories", json={"title": "Old", "content": "Old content", "category": "Personal"})
        memory_id = create.json()["id"]

        response = client.put(
            f"/api/memories/{memory_id}",
            json={"title": "New", "content": "New content", "category": "Work"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["title"], "New")
        self.assertEqual(response.json()["category"], "Work")

    def test_update_nonexistent_memory_returns_404(self):
        response = client.put(
            "/api/memories/999999",
            json={"title": "X", "content": "Y", "category": "Personal"},
        )
        self.assertEqual(response.status_code, 404)

    def test_delete_memory(self):
        create = client.post("/api/memories", json={"title": "Temp", "content": "Temp content", "category": "Personal"})
        memory_id = create.json()["id"]

        response = client.delete(f"/api/memories/{memory_id}")
        self.assertEqual(response.status_code, 200)

        response = client.delete(f"/api/memories/{memory_id}")
        self.assertEqual(response.status_code, 404)

    def test_upload_and_download_document(self):
        response = client.post(
            "/api/documents",
            files={"file": ("notes.txt", b"hello world", "text/plain")},
        )
        self.assertEqual(response.status_code, 200)
        doc = response.json()
        self.assertEqual(doc["original_name"], "notes.txt")
        self.assertEqual(doc["file_type"], ".txt")
        self.assertEqual(doc["file_size"], 11)

        response = client.get(f"/api/documents/{doc['id']}/download")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content, b"hello world")

    def test_upload_empty_file_returns_400(self):
        response = client.post("/api/documents", files={"file": ("empty.txt", b"", "text/plain")})
        self.assertEqual(response.status_code, 400)

    def test_upload_disallowed_type_returns_400(self):
        response = client.post("/api/documents", files={"file": ("script.sh", b"echo hi", "application/x-sh")})
        self.assertEqual(response.status_code, 400)

    def test_delete_document(self):
        response = client.post(
            "/api/documents",
            files={"file": ("notes.txt", b"hello world", "text/plain")},
        )
        doc_id = response.json()["id"]

        response = client.delete(f"/api/documents/{doc_id}")
        self.assertEqual(response.status_code, 200)

        response = client.delete(f"/api/documents/{doc_id}")
        self.assertEqual(response.status_code, 404)

    def test_upload_document_on_old_schema(self):
        # Simulate a legacy database: documents table with
        # uploaded_at TEXT NOT NULL and no DEFAULT CURRENT_TIMESTAMP.
        connection = sqlite3.connect(_tmp_db.name)
        connection.execute("DROP TABLE IF EXISTS documents")
        connection.execute("""
            CREATE TABLE documents (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                original_name TEXT NOT NULL,
                stored_name TEXT NOT NULL UNIQUE,
                file_size INTEGER NOT NULL,
                file_type TEXT NOT NULL,
                uploaded_at TEXT NOT NULL
            )
        """)
        connection.commit()
        connection.close()

        # Migration should upgrade the schema to add the DEFAULT.
        migrate_document_storage()

        info = sqlite3.connect(_tmp_db.name).execute(
            "PRAGMA table_info(documents)"
        ).fetchall()
        uploaded_at = [row for row in info if row[1] == "uploaded_at"][0]
        self.assertIsNotNone(uploaded_at[4])  # dflt_value is not None

        # Upload should now work on the migrated schema.
        response = client.post(
            "/api/documents",
            files={"file": ("notes.txt", b"hello world", "text/plain")},
        )
        self.assertEqual(response.status_code, 200)
        doc = response.json()
        self.assertIsNotNone(doc.get("uploaded_at"))

    def test_timeline(self):
        client.post("/api/memories", json={"title": "M", "content": "C", "category": "Personal"})
        client.post("/api/documents", files={"file": ("notes.txt", b"hi", "text/plain")})

        response = client.get("/api/timeline")
        self.assertEqual(response.status_code, 200)
        timeline = response.json()
        self.assertGreaterEqual(len(timeline), 2)
        types = {item["type"] for item in timeline}
        self.assertIn("memory", types)
        self.assertIn("document", types)

    def test_attach_and_detach_document(self):
        mem = client.post("/api/memories", json={"title": "M", "content": "C", "category": "Personal"}).json()
        doc = client.post("/api/documents", files={"file": ("notes.txt", b"hi", "text/plain")}).json()

        response = client.post(f"/api/memories/{mem['id']}/documents/{doc['id']}")
        self.assertEqual(response.status_code, 200)

        response = client.get(f"/api/memories/{mem['id']}/documents")
        self.assertEqual(response.status_code, 200)
        attached = response.json()
        self.assertEqual(len(attached), 1)
        self.assertEqual(attached[0]["id"], doc["id"])

        response = client.delete(f"/api/memories/{mem['id']}/documents/{doc['id']}")
        self.assertEqual(response.status_code, 200)

        response = client.get(f"/api/memories/{mem['id']}/documents")
        self.assertEqual(len(response.json()), 0)

    # ----- AI engine tests -----

    def test_ai_summarize(self):
        mem = client.post("/api/memories", json={"title": "Day one", "content": "I arrived in the city. It was raining. I met a friend.", "category": "Personal"}).json()

        response = client.post("/api/ai/summarize", json={"memory_id": mem["id"]})
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertIn("summary", data)
        self.assertGreater(len(data["summary"]), 0)

    def test_ai_summarize_not_found(self):
        response = client.post("/api/ai/summarize", json={"memory_id": 999999})
        self.assertEqual(response.status_code, 404)

    def test_ai_reflect(self):
        client.post("/api/memories", json={"title": "A", "content": "First memory content here.", "category": "Personal"})
        response = client.post("/api/ai/reflect")
        self.assertEqual(response.status_code, 200)
        self.assertIn("reflection", response.json())
        self.assertIsInstance(response.json()["reflection"], str)

    def test_ai_insights(self):
        client.post("/api/memories", json={"title": "A", "content": "x", "category": "Work"})
        client.post("/api/documents", files={"file": ("notes.txt", b"hi", "text/plain")})

        response = client.get("/api/ai/insights")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertIn("total_memories", data)
        self.assertIn("total_documents", data)
        self.assertIn("categories", data)

    def test_ai_search(self):
        client.post("/api/memories", json={"title": "Project X", "content": "Finished the big project.", "category": "Work"})
        response = client.get("/api/ai/search?query=project")
        self.assertEqual(response.status_code, 200)
        results = response.json()["results"]
        self.assertGreaterEqual(len(results), 1)
        self.assertEqual(results[0]["title"], "Project X")

    def test_create_list_and_download_backup(self):
        client.post("/api/memories", json={
            "title": "Backup memory",
            "content": "Keep this data.",
            "category": "Personal",
        })

        create = client.post("/api/backups")
        self.assertEqual(create.status_code, 200)
        backup = create.json()
        self.assertIn("filename", backup)
        self.assertIn("size_bytes", backup)

        history = client.get("/api/backups")
        self.assertEqual(history.status_code, 200)
        self.assertGreaterEqual(len(history.json()["backups"]), 1)

        download = client.get(
            f"/api/backups/{backup['filename']}/download"
        )
        self.assertEqual(download.status_code, 200)
        self.assertGreater(len(download.content), 0)

    def test_backup_bundle_contains_database_and_document_files(self):
        upload = client.post(
            "/api/documents",
            files={"file": ("bundle.txt", b"bundle document content", "text/plain")},
        )
        self.assertEqual(upload.status_code, 200)

        created = client.post("/api/backups")
        self.assertEqual(created.status_code, 200)
        backup_path = _tmp_backups / created.json()["filename"]
        self.assertEqual(backup_path.suffix, ".zip")

        with zipfile.ZipFile(backup_path, "r") as archive:
            manifest = json.loads(archive.read("manifest.json").decode("utf-8"))
            self.assertEqual(manifest["format"], "time-machine-backup")
            self.assertIn("database/memories.db", archive.namelist())
            document_names = [
                name for name in archive.namelist()
                if name.startswith("documents/")
            ]
            self.assertEqual(len(document_names), 1)
            restored_name = document_names[0].split("/", 1)[1]
            self.assertEqual(
                archive.read(f"documents/{restored_name}"),
                b"bundle document content",
            )

    def test_backup_history_survives_reinitialized_history_view(self):
        first = client.post("/api/backups")
        self.assertEqual(first.status_code, 200)

        from backend.backup_manager import initialize_backup_storage, list_backup_history

        initialize_backup_storage()
        history = list_backup_history()
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0]["filename"], first.json()["filename"])

    def test_exports_include_existing_data_and_metadata(self):
        memory = client.post("/api/memories", json={
            "title": "Exported memory",
            "content": "Memory export content.",
            "category": "Work",
        }).json()
        document = client.post(
            "/api/documents",
            files={"file": ("export.txt", b"document export", "text/plain")},
        ).json()
        client.post(
            f"/api/memories/{memory['id']}/documents/{document['id']}"
        )

        memories = client.get("/api/export/memories")
        self.assertEqual(memories.status_code, 200)
        self.assertEqual(
            memories.json()["format"],
            "time-machine-memories",
        )
        self.assertEqual(
            memories.json()["memories"][0]["title"],
            "Exported memory",
        )
        self.assertIn("attached_documents", memories.json()["memories"][0])
        self.assertEqual(
            memories.json()["memories"][0]["attached_document_ids"][0],
            document["id"],
        )

        documents = client.get("/api/export/documents")
        self.assertEqual(documents.status_code, 200)
        self.assertEqual(
            documents.json()["format"],
            "time-machine-documents",
        )
        self.assertEqual(
            documents.json()["documents"][0]["original_name"],
            "export.txt",
        )
        self.assertIn("attachments", documents.json()["documents"][0])
        self.assertEqual(
            documents.json()["documents"][0]["attached_memory_ids"][0],
            memory["id"],
        )

    def test_restore_requires_confirmation(self):
        created = client.post("/api/backups")
        filename = created.json()["filename"]
        backup_path = _tmp_backups / filename

        response = client.post(
            "/api/backups/restore",
            files={"file": ("restore.db", backup_path.read_bytes(), "application/vnd.sqlite3")},
        )
        self.assertEqual(response.status_code, 409)

    def test_restore_valid_backup_replaces_database_and_creates_safety_backup(self):
        client.post("/api/memories", json={
            "title": "Original",
            "content": "Must survive restore.",
            "category": "Personal",
        })
        created = client.post("/api/backups")
        filename = created.json()["filename"]
        backup_path = _tmp_backups / filename

        client.post("/api/memories", json={
            "title": "Temporary",
            "content": "This should be removed by restore.",
            "category": "Personal",
        })

        response = client.post(
            "/api/backups/restore?confirm=true",
            files={"file": ("restore.db", backup_path.read_bytes(), "application/vnd.sqlite3")},
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("safety_backup", response.json())

        memories = client.get("/api/memories").json()
        titles = {memory["title"] for memory in memories}
        self.assertIn("Original", titles)
        self.assertNotIn("Temporary", titles)

        history = client.get("/api/backups").json()["backups"]
        self.assertGreaterEqual(len(history), 2)

    def test_restore_bundle_restores_document_file_without_deleting_extra_files(self):
        upload = client.post(
            "/api/documents",
            files={"file": ("restored.txt", b"restored document content", "text/plain")},
        )
        document = upload.json()
        created = client.post("/api/backups")
        backup_path = _tmp_backups / created.json()["filename"]

        existing_extra = _tmp_storage / "extra.txt"
        existing_extra.write_bytes(b"must remain")

        response = client.post(
            "/api/backups/restore?confirm=true",
            files={"file": ("restore.zip", backup_path.read_bytes(), "application/zip")},
        )
        self.assertEqual(response.status_code, 200)

        restored_file = _tmp_storage / document["stored_name"]
        self.assertEqual(
            restored_file.read_bytes(),
            b"restored document content",
        )
        self.assertEqual(existing_extra.read_bytes(), b"must remain")

    def test_restore_rejects_invalid_sqlite_file(self):
        response = client.post(
            "/api/backups/restore?confirm=true",
            files={"file": ("invalid.db", b"not sqlite", "application/vnd.sqlite3")},
        )
        self.assertEqual(response.status_code, 400)

    def test_restore_rejects_sqlite_database_with_wrong_schema(self):
        with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as file:
            wrong_schema_path = pathlib.Path(file.name)

        connection = sqlite3.connect(wrong_schema_path)
        connection.execute("CREATE TABLE memories (id INTEGER)")
        connection.execute("CREATE TABLE documents (id INTEGER)")
        connection.execute("CREATE TABLE memory_attachments (id INTEGER)")
        connection.commit()
        connection.close()

        try:
            response = client.post(
                "/api/backups/restore?confirm=true",
                files={
                    "file": (
                        "wrong-schema.db",
                        wrong_schema_path.read_bytes(),
                        "application/vnd.sqlite3",
                    )
                },
            )
            self.assertEqual(response.status_code, 400)
        finally:
            wrong_schema_path.unlink(missing_ok=True)


if __name__ == "__main__":
    try:
        unittest.main()
    finally:
        _stop_patches()
        os.unlink(_tmp_db.name)
        shutil.rmtree(_tmp_storage, ignore_errors=True)
        shutil.rmtree(_tmp_backups, ignore_errors=True)
