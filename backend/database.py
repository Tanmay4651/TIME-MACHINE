import sqlite3
from pathlib import Path

# Project database location
BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
DATABASE_PATH = DATA_DIR / "memories.db"

# Ensure data directory exists
DATA_DIR.mkdir(parents=True, exist_ok=True)


def get_connection():
    connection = sqlite3.connect(DATABASE_PATH)
    connection.row_factory = sqlite3.Row
    return connection


def initialize_database():
    connection = get_connection()

    connection.execute("""
        CREATE TABLE IF NOT EXISTS memories (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            content TEXT NOT NULL,
            category TEXT DEFAULT 'General',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
    """)

    connection.commit()
    connection.close()


def get_all_memories(search=""):
    connection = get_connection()

    if search:
        memories = connection.execute("""
            SELECT * FROM memories
            WHERE title LIKE ? OR content LIKE ? OR category LIKE ?
            ORDER BY created_at DESC
        """, (f"%{search}%", f"%{search}%", f"%{search}%")).fetchall()
    else:
        memories = connection.execute("""
            SELECT * FROM memories
            ORDER BY created_at DESC
        """).fetchall()

    connection.close()
    return [dict(memory) for memory in memories]


def create_memory(title, content, category="General"):
    connection = get_connection()

    cursor = connection.execute("""
        INSERT INTO memories (title, content, category)
        VALUES (?, ?, ?)
    """, (title, content, category))

    connection.commit()
    memory_id = cursor.lastrowid
    connection.close()

    return memory_id


def update_memory(memory_id, title, content, category):
    connection = get_connection()

    cursor = connection.execute("""
        UPDATE memories
        SET title = ?,
            content = ?,
            category = ?,
            updated_at = CURRENT_TIMESTAMP
        WHERE id = ?
    """, (title, content, category, memory_id))

    connection.commit()
    updated = cursor.rowcount > 0
    connection.close()

    return updated


def delete_memory(memory_id):
    connection = get_connection()

    cursor = connection.execute(
        "DELETE FROM memories WHERE id = ?",
        (memory_id,)
    )

    connection.commit()
    deleted = cursor.rowcount > 0
    connection.close()

    return deleted