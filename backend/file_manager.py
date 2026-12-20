
import sqlite3
import uuid
from pathlib import Path
from datetime import datetime, timezone


# Paths
BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
STORAGE_DIR = BASE_DIR / "storage" / "documents"
DATABASE_PATH = DATA_DIR / "memories.db"

MAX_FILE_SIZE = 25 * 1024 * 1024

ALLOWED_EXTENSIONS = {
    ".pdf", ".txt", ".docx", ".doc",
    ".xlsx", ".pptx", ".csv", ".md",
    ".png", ".jpg", ".jpeg"
}


# Database connection
def get_connection():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DATABASE_PATH)
    connection.row_factory = sqlite3.Row
    return connection


# Initialize document storage
def initialize_document_storage():
    STORAGE_DIR.mkdir(parents=True, exist_ok=True)

    connection = get_connection()

    connection.execute("""
        CREATE TABLE IF NOT EXISTS documents (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            original_name TEXT NOT NULL,
            stored_name TEXT NOT NULL UNIQUE,
            file_size INTEGER NOT NULL,
            file_type TEXT NOT NULL,
            uploaded_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
    """)

    connection.commit()
    connection.close()

    migrate_document_storage()


# Migration for pre-existing databases whose documents table has
# uploaded_at TEXT NOT NULL without a DEFAULT CURRENT_TIMESTAMP.
# Recreates the table preserving all rows so uploads keep working.
def migrate_document_storage():
    connection = get_connection()

    try:
        info = connection.execute("PRAGMA table_info(documents)").fetchall()
        columns = {row["name"]: row for row in info}

        uploaded_at = columns.get("uploaded_at")
        if not uploaded_at:
            return

        # dflt_value is None when no DEFAULT is declared
        if uploaded_at["dflt_value"] is not None:
            return

        connection.execute("BEGIN")
        connection.execute("""
            CREATE TABLE documents_new (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                original_name TEXT NOT NULL,
                stored_name TEXT NOT NULL UNIQUE,
                file_size INTEGER NOT NULL,
                file_type TEXT NOT NULL,
                uploaded_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
        """)
        connection.execute("""
            INSERT INTO documents_new
            SELECT id, original_name, stored_name, file_size, file_type, uploaded_at
            FROM documents
        """)
        connection.execute("DROP TABLE documents")
        connection.execute("ALTER TABLE documents_new RENAME TO documents")
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


# Initialize memory attachment storage
def initialize_attachment_storage():
    connection = get_connection()

    connection.execute("""
        CREATE TABLE IF NOT EXISTS memory_attachments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            memory_id INTEGER NOT NULL,
            document_id INTEGER NOT NULL,
            attached_at TEXT DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(memory_id, document_id)
        )
    """)

    connection.commit()
    connection.close()


# Save uploaded document
def save_document(original_name, content):
    STORAGE_DIR.mkdir(parents=True, exist_ok=True)

    extension = Path(original_name).suffix.lower()

    if extension not in ALLOWED_EXTENSIONS:
        raise ValueError("File type is not allowed.")

    if not content:
        raise ValueError("Empty files are not allowed.")

    if len(content) > MAX_FILE_SIZE:
        raise ValueError("File exceeds the 25 MB limit.")

    stored_name = f"{uuid.uuid4().hex}{extension}"
    file_path = STORAGE_DIR / stored_name

    with open(file_path, "wb") as file:
        file.write(content)

    connection = get_connection()

    try:
        cursor = connection.execute("""
            INSERT INTO documents (
                original_name,
                stored_name,
                file_size,
                file_type,
                uploaded_at
            )
            VALUES (?, ?, ?, ?, ?)
        """, (
            original_name,
            stored_name,
            len(content),
            extension,
            datetime.now(timezone.utc).isoformat()
        ))

        document_id = cursor.lastrowid
        connection.commit()

        return get_document_by_id(document_id)

    except Exception:
        connection.rollback()
        if file_path.exists():
            file_path.unlink()
        raise

    finally:
        connection.close()


# Get document by ID
def get_document_by_id(document_id):
    connection = get_connection()

    document = connection.execute("""
        SELECT * FROM documents WHERE id = ?
    """, (document_id,)).fetchone()

    connection.close()

    return dict(document) if document else None


# Get document by stored name
def get_document_by_name(stored_name):
    connection = get_connection()

    document = connection.execute("""
        SELECT * FROM documents WHERE stored_name = ?
    """, (stored_name,)).fetchone()

    connection.close()

    return dict(document) if document else None


# Get all documents
def get_all_documents(search=None):
    connection = get_connection()

    if search:
        documents = connection.execute("""
            SELECT * FROM documents
            WHERE original_name LIKE ?
            ORDER BY uploaded_at DESC
        """, (f"%{search}%",)).fetchall()
    else:
        documents = connection.execute("""
            SELECT * FROM documents
            ORDER BY uploaded_at DESC
        """).fetchall()

    connection.close()

    return [dict(document) for document in documents]


# Delete document
def delete_document(document_id):
    connection = get_connection()

    document = connection.execute("""
        SELECT * FROM documents WHERE id = ?
    """, (document_id,)).fetchone()

    if not document:
        connection.close()
        return False

    file_path = STORAGE_DIR / document["stored_name"]

    if file_path.exists():
        file_path.unlink()

    connection.execute("""
        DELETE FROM memory_attachments WHERE document_id = ?
    """, (document_id,))

    connection.execute("""
        DELETE FROM documents WHERE id = ?
    """, (document_id,))

    connection.commit()
    connection.close()

    return True


# Attach a document to a memory
def attach_document_to_memory(memory_id, document_id):
    connection = get_connection()

    try:
        memory = connection.execute("""
            SELECT id FROM memories WHERE id = ?
        """, (memory_id,)).fetchone()

        document = connection.execute("""
            SELECT id FROM documents WHERE id = ?
        """, (document_id,)).fetchone()

        if not memory:
            raise ValueError("Memory not found.")

        if not document:
            raise ValueError("Document not found.")

        connection.execute("""
            INSERT INTO memory_attachments (memory_id, document_id)
            VALUES (?, ?)
        """, (memory_id, document_id))

        connection.commit()
        return True

    except sqlite3.IntegrityError:
        raise ValueError("This document is already attached to this memory.")

    finally:
        connection.close()


# Get documents attached to a memory
def get_documents_for_memory(memory_id):
    connection = get_connection()

    documents = connection.execute("""
        SELECT documents.*, memory_attachments.attached_at
        FROM memory_attachments
        JOIN documents
        ON memory_attachments.document_id = documents.id
        WHERE memory_attachments.memory_id = ?
        ORDER BY memory_attachments.attached_at DESC
    """, (memory_id,)).fetchall()

    connection.close()

    return [dict(document) for document in documents]


# Remove attachment without deleting the document
def detach_document_from_memory(memory_id, document_id):
    connection = get_connection()

    cursor = connection.execute("""
        DELETE FROM memory_attachments
        WHERE memory_id = ? AND document_id = ?
    """, (memory_id, document_id))

    connection.commit()
    connection.close()

    return cursor.rowcount > 0
