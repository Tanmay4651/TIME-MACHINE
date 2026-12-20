
import { useEffect, useState } from 'react';
import './App.css';

const API = '';

// ==========================================
// DOCUMENT ARCHIVE
// ==========================================

function DocumentArchive() {
  const [documents, setDocuments] = useState([]);
  const [search, setSearch] = useState('');
  const [file, setFile] = useState(null);
  const [loading, setLoading] = useState(false);

  async function loadDocuments() {
    try {
      const response = await fetch(`${API}/api/documents`);
      if (!response.ok) throw new Error('Could not load documents');
      setDocuments(await response.json());
    } catch (error) {
      console.error(error);
    }
  }

  useEffect(() => {
    async function loadDocuments() {
      try {
        const response = await fetch(`${API}/api/documents`);
        if (!response.ok) throw new Error('Could not load documents');
        setDocuments(await response.json());
      } catch (error) {
        console.error(error);
      }
    }

    loadDocuments();
  }, []);

  async function uploadDocument() {
    if (!file) {
      alert('Select a file first.');
      return;
    }

    const formData = new FormData();
    formData.append('file', file);
    setLoading(true);

    try {
      const response = await fetch(`${API}/api/documents`, {
        method: 'POST',
        body: formData
      });

      const result = await response.json();

      if (!response.ok) {
        throw new Error(result.detail || 'Upload failed');
      }

      setFile(null);
      await loadDocuments();
      alert('Document uploaded successfully!');
    } catch (error) {
      alert(error.message);
    } finally {
      setLoading(false);
    }
  }

  async function deleteDocument(id) {
    if (!confirm('Delete this document?')) return;

    try {
      const response = await fetch(`${API}/api/documents/${id}`, {
        method: 'DELETE'
      });

      if (!response.ok) throw new Error('Delete failed');

      await loadDocuments();
    } catch (error) {
      alert(error.message);
    }
  }

  const filtered = documents.filter(doc =>
    doc.original_name.toLowerCase().includes(search.toLowerCase())
  );

  return (
    <section className="document-archive">
      <h2>Document Archive</h2>
      <p>Keep your important files in one place.</p>

      <input
        type="text"
        placeholder="Search documents..."
        value={search}
        onChange={e => setSearch(e.target.value)}
      />

      <div className="upload-area">
        <input
          type="file"
          onChange={e => setFile(e.target.files[0] || null)}
        />

        <button onClick={uploadDocument} disabled={loading}>
          {loading ? 'Uploading...' : 'Upload Document'}
        </button>
      </div>

      {filtered.map(doc => (
        <div className="document-item" key={doc.id}>
          <div>
            <strong>{doc.original_name}</strong>
            <p>{doc.file_type} · {doc.file_size} bytes</p>
          </div>

          <div>
            <a
              href={`${API}/api/documents/${doc.id}/download`}
              target="_blank"
              rel="noreferrer"
            >
              Download
            </a>

            <button onClick={() => deleteDocument(doc.id)}>
              Delete
            </button>
          </div>
        </div>
      ))}

      {filtered.length === 0 && <p>No documents found.</p>}
    </section>
  );
}

// ==========================================
// TIMELINE
// ==========================================

function Timeline() {
  const [items, setItems] = useState([]);
  const [loading, setLoading] = useState(true);
  const [search, setSearch] = useState('');

  useEffect(() => {
    async function loadTimeline() {
      try {
        const response = await fetch(`${API}/api/timeline`);
        if (!response.ok) throw new Error('Timeline loading failed');

        setItems(await response.json());
      } catch (error) {
        console.error(error);
      } finally {
        setLoading(false);
      }
    }

    loadTimeline();
  }, []);

  const filteredItems = items.filter(item =>
    item.title.toLowerCase().includes(search.toLowerCase()) ||
    (item.description || '').toLowerCase().includes(search.toLowerCase())
  );

  return (
    <section className="timeline-section">
      <h2>My Timeline</h2>
      <p>Your memories and documents, together.</p>

      <input
        type="text"
        placeholder="Search your history..."
        value={search}
        onChange={e => setSearch(e.target.value)}
      />

      {loading ? (
        <p>Loading timeline...</p>
      ) : filteredItems.length === 0 ? (
        <p>No timeline entries found.</p>
      ) : (
        <div className="timeline-list">
          {filteredItems.map(item => (
            <div
              className="timeline-item"
              key={`${item.type}-${item.id}`}
            >
              <div className="timeline-dot"></div>

              <div className="timeline-card">
                <small>
                  {new Date(item.created_at).toLocaleString()}
                </small>

                <h3>
                  {item.type === 'memory' ? '🧠' : '📄'} {item.title}
                </h3>

                <p>{item.description}</p>
                <span>{item.category}</span>

                {item.type === 'document' && (
                  <p>
                    <a
                      href={`${API}${item.download_url}`}
                      target="_blank"
                      rel="noreferrer"
                    >
                      Download document
                    </a>
                  </p>
                )}
              </div>
            </div>
          ))}
        </div>
      )}
    </section>
  );
}

// ==========================================
// MEMORY CALENDAR
// ==========================================

function MemoryCalendar() {
  const [items, setItems] = useState([]);
  const [month, setMonth] = useState(new Date());
  const [selectedDate, setSelectedDate] = useState(null);

  useEffect(() => {
    fetch(`${API}/api/timeline`)
      .then(response => {
        if (!response.ok) throw new Error('Calendar loading failed');
        return response.json();
      })
      .then(data => setItems(data))
      .catch(error => console.error(error));
  }, []);

  const year = month.getFullYear();
  const monthIndex = month.getMonth();
  const firstDay = new Date(year, monthIndex, 1).getDay();
  const daysInMonth = new Date(year, monthIndex + 1, 0).getDate();

  const dates = [];

  for (let i = 0; i < firstDay; i++) {
    dates.push(null);
  }

  for (let day = 1; day <= daysInMonth; day++) {
    dates.push(day);
  }

  function getItemsForDay(day) {
    return items.filter(item => {
      const date = new Date(item.created_at);

      return (
        date.getFullYear() === year &&
        date.getMonth() === monthIndex &&
        date.getDate() === day
      );
    });
  }

  const selectedItems = selectedDate
    ? getItemsForDay(selectedDate)
    : [];

  return (
    <section className="calendar-section">
      <h2>Memory Calendar</h2>
      <p>Explore your memories by date.</p>

      <div className="calendar-header">
        <button
          onClick={() => {
            setMonth(new Date(year, monthIndex - 1, 1));
            setSelectedDate(null);
          }}
        >
          ←
        </button>

        <h3>
          {month.toLocaleDateString('en-US', {
            month: 'long',
            year: 'numeric'
          })}
        </h3>

        <button
          onClick={() => {
            setMonth(new Date(year, monthIndex + 1, 1));
            setSelectedDate(null);
          }}
        >
          →
        </button>
      </div>

      <div className="calendar-grid">
        {['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'].map(day => (
          <div className="calendar-weekday" key={day}>
            {day}
          </div>
        ))}

        {dates.map((day, index) => {
          const dayItems = day ? getItemsForDay(day) : [];

          return (
            <button
              key={index}
              className={`calendar-day ${
                dayItems.length ? 'has-items' : ''
              } ${
                selectedDate === day && day ? 'selected-day' : ''
              }`}
              disabled={!day}
              onClick={() => setSelectedDate(day)}
            >
              {day || ''}

              {dayItems.length > 0 && (
                <span>{dayItems.length}</span>
              )}
            </button>
          );
        })}
      </div>

      {selectedDate && (
        <div className="calendar-results">
          <h3>
            {selectedDate} {month.toLocaleDateString('en-US', {
              month: 'long',
              year: 'numeric'
            })}
          </h3>

          {selectedItems.length === 0 ? (
            <p>No entries on this date.</p>
          ) : (
            selectedItems.map(item => (
              <div key={`${item.type}-${item.id}`}>
                <strong>
                  {item.type === 'memory' ? '🧠 ' : '📄 '}
                  {item.title}
                </strong>
                <p>{item.description}</p>
              </div>
            ))
          )}
        </div>
      )}
    </section>
  );
}

// ==========================================
// MEMORY BACKUP AND RESTORE
// ==========================================

function BackupRestore() {
  const [backups, setBackups] = useState([]);
  const [restoreFile, setRestoreFile] = useState(null);
  const [loading, setLoading] = useState(false);
  const [restoreAcknowledged, setRestoreAcknowledged] = useState(false);

  async function loadBackups() {
    try {
      const response = await fetch(`${API}/api/backups`);
      if (!response.ok) throw new Error('Could not load backup history');
      const data = await response.json();
      setBackups(data.backups);
    } catch (error) {
      console.error(error);
    }
  }

  useEffect(() => {
    async function loadBackupHistory() {
      try {
        const response = await fetch(`${API}/api/backups`);
        if (!response.ok) throw new Error('Could not load backup history');
        const data = await response.json();
        setBackups(data.backups);
      } catch (error) {
        console.error(error);
      }
    }

    loadBackupHistory();
  }, []);

  async function createBackup() {
    setLoading(true);
    try {
      const response = await fetch(`${API}/api/backups`, { method: 'POST' });
      if (!response.ok) throw new Error('Backup failed');
      await response.json();
      await loadBackups();
      alert('Database backup created successfully.');
    } catch (error) {
      alert(error.message);
    } finally {
      setLoading(false);
    }
  }

  function exportJson(type) {
    const link = document.createElement('a');
    link.href = `${API}/api/export/${type}`;
    link.download = `time-machine-${type}.json`;
    document.body.appendChild(link);
    link.click();
    link.remove();
  }

  async function restoreBackup() {
    if (!restoreFile) {
      alert('Select a SQLite backup file first.');
      return;
    }

    if (!restoreAcknowledged) {
      alert('Confirm that you understand this restore will replace existing data.');
      return;
    }

    if (!confirm(
      'Restore this backup and replace all existing memories and document metadata? A safety backup will be created automatically.'
    )) {
      return;
    }

    const formData = new FormData();
    formData.append('file', restoreFile);
    setLoading(true);

    try {
      const response = await fetch(
        `${API}/api/backups/restore?confirm=true`,
        { method: 'POST', body: formData }
      );
      const result = await response.json();
      if (!response.ok) throw new Error(result.detail || 'Restore failed');

      setRestoreFile(null);
      setRestoreAcknowledged(false);
      await loadBackups();
      alert('Backup restored successfully.');
      window.location.reload();
    } catch (error) {
      alert(error.message);
    } finally {
      setLoading(false);
    }
  }

  return (
    <section className="backup-section">
      <h2>Memory Backup and Restore</h2>
      <p>Safely back up, export, or restore your TIME MACHINE data.</p>

      <div className="backup-actions">
        <button onClick={createBackup} disabled={loading}>
          {loading ? 'Working...' : 'Create SQLite Backup'}
        </button>
        <button onClick={() => exportJson('memories')}>
          Export Memories JSON
        </button>
        <button onClick={() => exportJson('documents')}>
          Export Documents Metadata
        </button>
      </div>

      <div className="restore-area">
        <h3>Restore a Backup</h3>
        <p className="restore-warning">
          Warning: restoring replaces the current database. Existing memories and
          document metadata are replaced, but a safety backup is created first.
        </p>
        <input
          type="file"
          accept=".db,.zip,application/vnd.sqlite3,application/zip"
          onChange={e => {
            setRestoreFile(e.target.files[0] || null);
            setRestoreAcknowledged(false);
          }}
        />
        <label className="restore-acknowledgement">
          <input
            type="checkbox"
            checked={restoreAcknowledged}
            onChange={e => setRestoreAcknowledged(e.target.checked)}
          />
          I understand that this restore will replace existing data.
        </label>
        <button
          className="restore-button"
          onClick={restoreBackup}
          disabled={loading || !restoreFile || !restoreAcknowledged}
        >
          Restore Selected Backup
        </button>
      </div>

      <h3>Backup History</h3>
      {backups.length === 0 ? (
        <p>No validated backups yet.</p>
      ) : (
        <div className="backup-history">
          {backups.map(backup => (
            <div className="backup-item" key={backup.filename}>
              <div>
                <strong>{backup.filename}</strong>
                <small>
                  {new Date(backup.created_at).toLocaleString()} · {backup.size_bytes} bytes
                </small>
              </div>
              <a
                href={`${API}/api/backups/${encodeURIComponent(backup.filename)}/download`}
                target="_blank"
                rel="noreferrer"
              >
                Download
              </a>
            </div>
          ))}
        </div>
      )}
    </section>
  );
}

// ==========================================
// MAIN DASHBOARD
// ==========================================

function App() {
  const [memories, setMemories] = useState([]);
  const [stats, setStats] = useState({});
  const [search, setSearch] = useState('');
  const [title, setTitle] = useState('');
  const [content, setContent] = useState('');
  const [category, setCategory] = useState('Personal');
  const [editingId, setEditingId] = useState(null);
  const [selectedMemory, setSelectedMemory] = useState(null);
  const [attachedDocuments, setAttachedDocuments] = useState([]);
const [availableDocuments, setAvailableDocuments] = useState([]);
const [selectedDocument, setSelectedDocument] = useState("");
const [attachmentLoading, setAttachmentLoading] = useState(false);  

  async function loadData() {
    try {
      const [memoryResponse, statsResponse] = await Promise.all([
        fetch(`${API}/api/memories`),
        fetch(`${API}/api/stats`)
      ]);

      if (!memoryResponse.ok || !statsResponse.ok) {
        throw new Error('Dashboard loading failed');
      }

      setMemories(await memoryResponse.json());
      setStats(await statsResponse.json());
    } catch (error) {
      console.error('Dashboard error:', error);
    }
  }

  useEffect(() => {
    async function loadDashboard() {
      try {
        const [memoryResponse, statsResponse] = await Promise.all([
          fetch(`${API}/api/memories`),
          fetch(`${API}/api/stats`)
        ]);

        if (!memoryResponse.ok || !statsResponse.ok) {
          throw new Error('Dashboard loading failed');
        }

        setMemories(await memoryResponse.json());
        setStats(await statsResponse.json());
      } catch (error) {
        console.error('Dashboard error:', error);
      }
    }

    loadDashboard();
  }, []);

  async function saveMemory(e) {
    e.preventDefault();

    if (!title.trim() || !content.trim()) {
      alert('Please enter a title and content.');
      return;
    }

    const payload = { title, content, category };

    try {
      const response = await fetch(
        editingId
          ? `${API}/api/memories/${editingId}`
          : `${API}/api/memories`,
        {
          method: editingId ? 'PUT' : 'POST',
          headers: {
            'Content-Type': 'application/json'
          },
          body: JSON.stringify(payload)
        }
      );

      if (!response.ok) throw new Error('Could not save memory');

      setTitle('');
      setContent('');
      setCategory('Personal');
      setEditingId(null);

      await loadData();
      alert('Memory saved successfully!');
    } catch (error) {
      alert(error.message);
    }
  }

  function editMemory(memory) {
    setEditingId(memory.id);
    setTitle(memory.title);
    setContent(memory.content);
    setCategory(memory.category);

    window.scrollTo({
      top: 0,
      behavior: 'smooth'
    });
  }

  async function deleteMemory(id) {
    if (!confirm('Delete this memory permanently?')) return;

    try {
      const response = await fetch(`${API}/api/memories/${id}`, {
        method: 'DELETE'
      });

      if (!response.ok) throw new Error('Delete failed');

      await loadData();
    } catch (error) {
      alert(error.message);
    }
  }

  async function loadAvailableDocuments() {
    try {
      const response = await fetch(`${API}/api/documents`);
      if (!response.ok) throw new Error('Could not load documents');
      setAvailableDocuments(await response.json());
    } catch (error) {
      console.error('Documents error:', error);
    }
  }

  async function loadAttachedDocuments(memoryId) {
    try {
      const response = await fetch(`${API}/api/memories/${memoryId}/documents`);
      if (!response.ok) throw new Error('Could not load attached documents');
      setAttachedDocuments(await response.json());
    } catch (error) {
      console.error('Attached documents error:', error);
    }
  }

  async function attachDocument() {
    if (!selectedMemory || !selectedDocument) return;
    setAttachmentLoading(true);
    try {
      const response = await fetch(
        `${API}/api/memories/${selectedMemory.id}/documents/${selectedDocument}`,
        { method: 'POST' }
      );
      if (!response.ok) throw new Error('Attach failed');
      setSelectedDocument('');
      await loadAttachedDocuments(selectedMemory.id);
      await loadAvailableDocuments();
    } catch (error) {
      alert(error.message);
    } finally {
      setAttachmentLoading(false);
    }
  }

  async function detachMemoryDocument(documentId) {
    if (!selectedMemory) return;
    if (!confirm('Detach this document from the memory?')) return;
    setAttachmentLoading(true);
    try {
      const response = await fetch(
        `${API}/api/memories/${selectedMemory.id}/documents/${documentId}`,
        { method: 'DELETE' }
      );
      if (!response.ok) throw new Error('Detach failed');
      await loadAttachedDocuments(selectedMemory.id);
      await loadAvailableDocuments();
    } catch (error) {
      alert(error.message);
    } finally {
      setAttachmentLoading(false);
    }
  }

  useEffect(() => {
    async function loadAvailableDocuments() {
      try {
        const response = await fetch(`${API}/api/documents`);
        if (!response.ok) throw new Error('Could not load documents');
        setAvailableDocuments(await response.json());
      } catch (error) {
        console.error('Documents error:', error);
      }
    }

    loadAvailableDocuments();
  }, []);

  useEffect(() => {
    async function loadAttachedDocumentsForMemory() {
      if (selectedMemory) {
        try {
          const response = await fetch(
            `${API}/api/memories/${selectedMemory.id}/documents`
          );
          if (!response.ok) throw new Error('Could not load attached documents');
          setAttachedDocuments(await response.json());
        } catch (error) {
          console.error('Attached documents error:', error);
        }
      } else {
        setAttachedDocuments([]);
        setSelectedDocument('');
      }
    }

    loadAttachedDocumentsForMemory();
  }, [selectedMemory]);

  const filteredMemories = memories.filter(memory =>
    memory.title.toLowerCase().includes(search.toLowerCase()) ||
    memory.content.toLowerCase().includes(search.toLowerCase())
  );

  return (
    <div className="app">

      {/* MEMORY DETAILS VIEW */}

      {selectedMemory && (
        <div className="memory-detail-overlay">
          <div className="memory-detail">

            <button
              className="detail-back"
              onClick={() => setSelectedMemory(null)}
            >
              ← Back
            </button>

            <span className="detail-category">
              {selectedMemory.category}
            </span>

            <h1>{selectedMemory.title}</h1>

            <div className="detail-content">
              {selectedMemory.content}
            </div>

            <div className="detail-actions">
              <button
                onClick={() => {
                  editMemory(selectedMemory);
                  setSelectedMemory(null);
                }}
              >
                Edit Memory
              </button>

              <button
                onClick={async () => {
                  await deleteMemory(selectedMemory.id);
                  setSelectedMemory(null);
                }}
              >
                Delete Memory
              </button>
            </div>

            {/* ATTACHED DOCUMENTS */}
            <div className="detail-attachments">
              <h3>Attached Documents</h3>
              {attachedDocuments.length === 0 ? (
                <p>No documents attached.</p>
              ) : (
                attachedDocuments.map((doc) => (
                  <div
                    className="detail-attachment-item"
                    key={doc.id}
                  >
                    <span>{doc.original_name}</span>
                    <button
                      onClick={() => detachMemoryDocument(doc.id)}
                    >
                      Detach
                    </button>
                  </div>
                ))
              )}

              <h3>Attach a Document</h3>
              <select
                value={selectedDocument}
                onChange={(e) => setSelectedDocument(e.target.value)}
                disabled={attachmentLoading}
              >
                <option value="">Select a document...</option>
                {availableDocuments
                  .filter((doc) => !attachedDocuments.some((a) => a.id === doc.id))
                  .map((doc) => (
                    <option key={doc.id} value={doc.id}>
                      {doc.original_name}
                    </option>
                  ))}
              </select>
              <button
                onClick={attachDocument}
                disabled={attachmentLoading || !selectedDocument}
              >
                {attachmentLoading ? 'Attaching...' : 'Attach'}
              </button>
            </div>

          </div>
        </div>
      )}

      {/* SIDEBAR */}

      <aside className="sidebar">
        <h2>TIME<span>MACHINE</span></h2>
        <p>Your Digital Memory</p>

        <nav>
          <a href="#dashboard">Dashboard</a>
          <a href="#memories">Memories</a>
          <a href="#documents">Documents</a>
          <a href="#timeline">Timeline</a>
          <a href="#calendar">Calendar</a>
          <a href="#backup">Backup &amp; Restore</a>
        </nav>
      </aside>

      {/* MAIN CONTENT */}

      <main className="main-content" id="dashboard">

        <header className="topbar">
          <div>
            <h1>Welcome Back</h1>
            <p>Your personal digital memory space.</p>
          </div>
        </header>

        {/* STATISTICS */}

        <div className="stats-grid">
          <div className="stat-card">
            <h3>Total Memories</h3>
            <strong>
              {stats.total_memories ?? memories.length}
            </strong>
          </div>

          <div className="stat-card">
            <h3>Documents</h3>
            <strong>
              {stats.total_documents ?? '—'}
            </strong>
          </div>
        </div>

        {/* MEMORY EDITOR */}

        <section className="memory-editor">
          <h2>
            {editingId ? 'Edit Memory' : 'Create a Memory'}
          </h2>

          <form onSubmit={saveMemory}>
            <input
              placeholder="Memory title"
              value={title}
              onChange={e => setTitle(e.target.value)}
            />

            <select
              value={category}
              onChange={e => setCategory(e.target.value)}
            >
              <option>Personal</option>
              <option>Education</option>
              <option>Work</option>
              <option>Ideas</option>
              <option>Other</option>
            </select>

            <textarea
              placeholder="Write your memory..."
              value={content}
              onChange={e => setContent(e.target.value)}
              rows="5"
            />

            <button type="submit">
              {editingId ? 'Update Memory' : 'Save Memory'}
            </button>

            {editingId && (
              <button
                type="button"
                onClick={() => {
                  setEditingId(null);
                  setTitle('');
                  setContent('');
                  setCategory('Personal');
                }}
              >
                Cancel Edit
              </button>
            )}
          </form>
        </section>

        {/* RECENT MEMORIES */}

        <section className="memories-section" id="memories">
          <h2>Recent Memories</h2>

          <input
            placeholder="Search memories..."
            value={search}
            onChange={e => setSearch(e.target.value)}
          />

          {filteredMemories.map(memory => (
            <div
              className="memory-card"
              key={memory.id}
              onClick={() => setSelectedMemory(memory)}
              style={{ cursor: 'pointer' }}
            >
              <div>
                <h3>{memory.title}</h3>
                <p>{memory.content}</p>
                <small>{memory.category}</small>
              </div>

              <div onClick={e => e.stopPropagation()}>
                <button onClick={() => editMemory(memory)}>
                  Edit
                </button>

                <button onClick={() => deleteMemory(memory.id)}>
                  Delete
                </button>
              </div>

              <small>Click to view full memory →</small>
            </div>
          ))}

          {filteredMemories.length === 0 && (
            <p>No memories found.</p>
          )}
        </section>

        {/* DOCUMENTS */}

        <div id="documents">
          <DocumentArchive />
        </div>

        {/* TIMELINE */}

        <div id="timeline">
          <Timeline />
        </div>

        {/* CALENDAR */}

        <div id="calendar">
          <MemoryCalendar />
        </div>

        {/* BACKUP AND RESTORE */}

        <div id="backup">
          <BackupRestore />
        </div>

      </main>
    </div>
  );
}

export default App;
