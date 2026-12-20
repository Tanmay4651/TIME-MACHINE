from fastapi import UploadFile, File
from fastapi.responses import FileResponse, JSONResponse
from pathlib import Path


from backend.file_manager import (
    initialize_document_storage,
    initialize_attachment_storage,
    save_document,
    get_all_documents,
    delete_document,
    get_documents_for_memory,
    attach_document_to_memory,
    detach_document_from_memory,
    STORAGE_DIR
)

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from backend.database import (
    initialize_database,
    get_all_memories,
    create_memory,
    update_memory,
    delete_memory,
)
from backend.ai_engine import (
    summarize_memory,
    reflect_on_memories,
    category_insights,
    search_relevance,
)
from backend.backup_manager import (
    initialize_backup_storage,
    create_database_backup,
    list_backup_history,
    get_backup_path,
    export_memories_json,
    export_documents_json,
    restore_database,
)

# Initialize SQLite database
initialize_database()
initialize_document_storage()
initialize_attachment_storage()
initialize_backup_storage()

app = FastAPI(title="TIME MACHINE API")

# Allow the React frontend to communicate with the backend
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class MemoryCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    content: str = Field(min_length=1)
    category: str = Field(default="General", max_length=80)


class MemoryUpdate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    content: str = Field(min_length=1)
    category: str = Field(default="General", max_length=80)


@app.get("/")
def home():
    return {"message": "TIME MACHINE API is running"}


@app.get("/api/memories")
def list_memories(search: str = ""):
    return get_all_memories(search)


@app.post("/api/memories")
def add_memory(memory: MemoryCreate):
    memory_id = create_memory(
        memory.title,
        memory.content,
        memory.category,
    )

    memories = get_all_memories()
    for item in memories:
        if item["id"] == memory_id:
            return item

    raise HTTPException(status_code=500, detail="Memory creation failed")


@app.put("/api/memories/{memory_id}")
def edit_memory(memory_id: int, memory: MemoryUpdate):
    updated = update_memory(
        memory_id,
        memory.title,
        memory.content,
        memory.category,
    )

    if not updated:
        raise HTTPException(status_code=404, detail="Memory not found")

    for item in get_all_memories():
        if item["id"] == memory_id:
            return item

    raise HTTPException(status_code=500, detail="Could not retrieve updated memory")


@app.delete("/api/memories/{memory_id}")
def remove_memory(memory_id: int):
    deleted = delete_memory(memory_id)

    if not deleted:
        raise HTTPException(status_code=404, detail="Memory not found")

    return {"message": "Memory deleted successfully"}


@app.get("/api/stats")
def get_stats():
    memories = get_all_memories()
    documents = get_all_documents()
    return {"total_memories": len(memories), "total_documents": len(documents)}

@app.get("/api/documents")
def list_documents(search: str = ""):
    return get_all_documents(search)


@app.post("/api/documents")
async def upload_document(file: UploadFile = File(...)):
    try:
        content = await file.read()
        document = save_document(file.filename or "", content)
        return document
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))
    finally:
        await file.close()


@app.get("/api/documents/{document_id}/download")
def download_document(document_id: int):
    from backend.file_manager import get_all_documents

    documents = get_all_documents()

    document = next(
        (item for item in documents if item["id"] == document_id),
        None
    )

    if not document:
        raise HTTPException(status_code=404, detail="Document not found")

    file_path = STORAGE_DIR / document["stored_name"]

    if not file_path.is_file():
        raise HTTPException(status_code=404, detail="File missing from storage")

    return FileResponse(
        path=file_path,
        filename=document["original_name"]
    )


@app.delete("/api/documents/{document_id}")
def remove_document(document_id: int):
    deleted = delete_document(document_id)

    if not deleted:
        raise HTTPException(status_code=404, detail="Document not found")

    return {"message": "Document deleted successfully"}

from datetime import datetime, timezone


@app.get("/api/timeline")
def get_timeline():
    timeline = []

    # Add memories
    memories = get_all_memories()

    for memory in memories:
        date = datetime.fromisoformat(
            memory["created_at"].replace(" ", "T", 1)
        )

        if date.tzinfo is None:
            date = date.replace(tzinfo=timezone.utc)

        timeline.append({
            "id": memory["id"],
            "type": "memory",
            "title": memory["title"],
            "description": memory["content"],
            "category": memory["category"],
            "created_at": date.isoformat()
        })

    # Add uploaded documents
    documents = get_all_documents()

    for document in documents:
        date = datetime.fromisoformat(
            document["uploaded_at"]
        )

        if date.tzinfo is None:
            date = date.replace(tzinfo=timezone.utc)

        timeline.append({
            "id": document["id"],
            "type": "document",
            "title": document["original_name"],
            "description": (
                f'{document["file_type"]} · '
                f'{document["file_size"]} bytes'
            ),
            "category": "Document",
            "created_at": date.isoformat(),
            "download_url": (
                f'/api/documents/{document["id"]}/download'
            )
        })

    # Newest entries first
    timeline.sort(
        key=lambda item: datetime.fromisoformat(
            item["created_at"]
        ),
        reverse=True
    )

    return timeline

from fastapi import HTTPException


@app.post("/api/memories/{memory_id}/documents/{document_id}")
def attach_memory_document(memory_id: int, document_id: int):
    try:
        attach_document_to_memory(memory_id, document_id)
        return {"message": "Document attached successfully."}
    except ValueError as error:
        raise HTTPException(status_code=404, detail=str(error))


@app.get("/api/memories/{memory_id}/documents")
def list_memory_documents(memory_id: int):
    return get_documents_for_memory(memory_id)


@app.delete("/api/memories/{memory_id}/documents/{document_id}")
def remove_memory_document(memory_id: int, document_id: int):
    removed = detach_document_from_memory(memory_id, document_id)

    if not removed:
        raise HTTPException(
            status_code=404,
            detail="Attachment not found."
        )

    return {"message": "Attachment removed successfully."}


class MemorySummarize(BaseModel):
    memory_id: int


@app.post("/api/ai/summarize")
def summarize_ai_memory(payload: MemorySummarize):
    memories = get_all_memories()
    memory = next((item for item in memories if item["id"] == payload.memory_id), None)

    if not memory:
        raise HTTPException(status_code=404, detail="Memory not found")

    return {
        "memory_id": memory["id"],
        "title": memory["title"],
        "summary": summarize_memory(memory["title"], memory["content"]),
    }


@app.post("/api/ai/reflect")
def reflect_ai():
    return {"reflection": reflect_on_memories(get_all_memories())}


@app.get("/api/ai/insights")
def ai_insights():
    memories = get_all_memories()
    documents = get_all_documents()
    return {
        "total_memories": len(memories),
        "total_documents": len(documents),
        "categories": category_insights(memories),
    }


@app.get("/api/ai/search")
def ai_search(query: str = ""):
    return {"results": search_relevance(query, get_all_memories())}


@app.post("/api/backups")
def create_backup():
    manifest = create_database_backup()
    return manifest


@app.get("/api/backups")
def backup_history():
    return {"backups": list_backup_history()}


@app.get("/api/backups/{filename}/download")
def download_backup(filename: str):
    backup_path = get_backup_path(filename)
    if not backup_path:
        raise HTTPException(status_code=404, detail="Backup not found")
    return FileResponse(
        path=backup_path,
        filename=filename,
        media_type="application/vnd.sqlite3",
    )


@app.get("/api/export/memories")
def export_memories():
    payload = export_memories_json(get_all_memories())
    return JSONResponse(
        content=payload,
        headers={
            "Content-Disposition": 'attachment; filename="time-machine-memories.json"',
        },
        media_type="application/json",
    )


@app.get("/api/export/documents")
def export_documents():
    payload = export_documents_json(get_all_documents())
    return JSONResponse(
        content=payload,
        headers={
            "Content-Disposition": 'attachment; filename="time-machine-documents.json"',
        },
        media_type="application/json",
    )


@app.post("/api/backups/restore")
async def restore_backup(confirm: bool = False, file: UploadFile = File(...)):
    if not confirm:
        raise HTTPException(
            status_code=409,
            detail="Restore requires explicit confirmation.",
        )

    content = await file.read()
    try:
        return restore_database(content)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))
    finally:
        await file.close()
