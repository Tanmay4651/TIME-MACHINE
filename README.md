# TIME MACHINE

A personal digital memory space: capture memories, upload documents, and explore everything on a timeline and calendar. Built with a FastAPI backend, SQLite database, and a React + Vite frontend.

## Project layout

```
TIME-MACHINE/
├── backend/              # FastAPI backend
│   ├── main.py           # API routes + app setup
│   ├── database.py       # SQLite memories CRUD
│   ├── file_manager.py   # Document storage + memory attachments
│   ├── ai_engine.py      # Local (stdlib-only) summarization & reflection
│   └── test_main.py      # Backend tests (unittest + TestClient)
├── frontend/             # React + Vite frontend
│   ├── src/App.jsx       # Dashboard, memories, documents, timeline, calendar
│   ├── src/App.css       # Styles
│   ├── src/main.jsx      # Entry point
│   └── vite.config.js
├── data/memories.db      # SQLite database
├── storage/documents/    # Uploaded files
└── README.md
```

## Backend

### Requirements
- Python 3.11+
- FastAPI, uvicorn

### Run
```bash
cd backend
pip install fastapi uvicorn
python -m uvicorn backend.main:app --reload --port 8000
```
The API listens on `http://127.0.0.1:8000`. CORS is configured for the Vite dev server at `http://localhost:5173`.

### Endpoints

| Method | Path | Description |
|--------|------|-------------|
| GET | `/` | Health check |
| GET | `/api/memories?search=` | List memories (optional search) |
| POST | `/api/memories` | Create a memory |
| PUT | `/api/memories/{id}` | Update a memory |
| DELETE | `/api/memories/{id}` | Delete a memory |
| GET | `/api/stats` | `total_memories` and `total_documents` |
| GET | `/api/documents?search=` | List documents |
| POST | `/api/documents` | Upload a document (multipart) |
| GET | `/api/documents/{id}/download` | Download a document |
| DELETE | `/api/documents/{id}` | Delete a document |
| GET | `/api/timeline` | Memories + documents, newest first |
| POST | `/api/memories/{id}/documents/{doc_id}` | Attach a document to a memory |
| GET | `/api/memories/{id}/documents` | List documents on a memory |
| DELETE | `/api/memories/{id}/documents/{doc_id}` | Detach a document from a memory |
| POST | `/api/ai/summarize` | Summarize a memory (`{"memory_id": n}`) |
| POST | `/api/ai/reflect` | Time-travel reflection across all memories |
| GET | `/api/ai/insights` | Memory/document counts + category breakdown |
| GET | `/api/ai/search?query=` | Keyword-ranked memory search |
| POST | `/api/backups` | Create a SQLite + uploaded-document backup bundle |
| GET | `/api/backups` | List backup history |
| GET | `/api/backups/{filename}/download` | Download a database backup |
| POST | `/api/backups/restore?confirm=true` | Restore a validated SQLite backup or backup bundle (explicit confirmation required) |
| GET | `/api/export/memories` | Export memories as JSON |
| GET | `/api/export/documents` | Export document metadata as JSON |

### AI Engine
`backend/ai_engine.py` is dependency-free (Python stdlib only) — no external API keys or paid services required. It provides:
- `summarize_memory(title, content)` — leading-sentence summary
- `reflect_on_memories(memories)` — time-travel reflection
- `category_insights(memories)` — category breakdown
- `search_relevance(query, memories)` — keyword-ranked results

### Tests
Backend tests use the stdlib `unittest` module plus FastAPI's `TestClient` (httpx), both already installed. They run against a temporary database so `data/memories.db` is never modified.

```bash
python -m unittest backend.test_main -v
```

## Frontend

### Requirements
- Node.js + npm

### Run
```bash
cd frontend
npm install
npm run dev      # dev server on http://localhost:5173
npm run build    # production build to dist/
npm run lint     # ESLint
npm run preview  # preview production build
```

### Features
- **Dashboard** — memory editor, recent memories, document archive, timeline, calendar
- **Memories** — create, edit, delete, view full details, search
- **Documents** — upload, download, delete, search
- **Attachments** — attach/detach documents to/from a memory (from the memory detail view)
- **Timeline** — combined memories + documents, newest first, searchable
- **Calendar** — month view with entries per day
- **AI** — summarization and reflection endpoints wired to the backend

## Notes
- `App_BACKUP.jsx` was removed (duplicate of `App.jsx`).
- Document uploads are capped at 25 MB; allowed types: pdf, txt, docx, doc, xlsx, pptx, csv, md, png, jpg, jpeg.
- The frontend calls `http://127.0.0.1:8000` — ensure the backend is running on port 8000.

### Database migration
`initialize_document_storage()` (called on backend startup) automatically migrates any pre-existing
`documents` table whose `uploaded_at` column is `NOT NULL` without a `DEFAULT CURRENT_TIMESTAMP`
(the legacy schema). The migration recreates the table with the default while preserving all existing
rows, so document uploads keep working on older databases. No manual migration is required.
