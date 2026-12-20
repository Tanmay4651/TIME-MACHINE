import crypto from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import express from 'express';
import type { Request, Response, NextFunction } from 'express';
import JSZip from 'jszip';
import multer from 'multer';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);

const PORT = Number(process.env.PORT) || 3000;
const HOST = '0.0.0.0';
const FRONTEND_DIR = path.resolve(__dirname, 'frontend');
const DIST_DIR = path.resolve(FRONTEND_DIR, 'dist');

const MAX_FILE_SIZE = 25 * 1024 * 1024;
const MAX_RESTORE_SIZE = 100 * 1024 * 1024;

const ALLOWED_EXTENSIONS = new Set([
  '.pdf', '.txt', '.docx', '.doc',
  '.xlsx', '.pptx', '.csv', '.md',
  '.png', '.jpg', '.jpeg',
]);

// ==========================================
// IN-MEMORY STORE (replaces local SQLite)
// ==========================================

interface Memory {
  id: number;
  title: string;
  content: string;
  category: string;
  created_at: string;
  updated_at: string;
}

interface DocumentRecord {
  id: number;
  original_name: string;
  stored_name: string;
  file_size: number;
  file_type: string;
  uploaded_at: string;
}

interface MemoryAttachment {
  id: number;
  memory_id: number;
  document_id: number;
  attached_at: string;
}

interface BackupEntry {
  filename: string;
  created_at: string;
  size_bytes: number;
  kind: 'bundle';
  buffer: Buffer;
}

interface BackupManifest {
  id: string;
  filename: string;
  created_at: string;
  kind: string;
  format: string;
  version: number;
  database: string;
  database_sha256: string;
  documents: Record<string, string>;
  size_bytes?: number;
}

let memories: Memory[] = [];
let documents: DocumentRecord[] = [];
let memoryAttachments: MemoryAttachment[] = [];
const documentFiles = new Map<string, Buffer>();
const backups = new Map<string, BackupEntry>();

let nextMemoryId = 1;
let nextDocumentId = 1;
let nextAttachmentId = 1;

function utcNow(): string {
  return new Date().toISOString();
}

function sha256(data: Buffer | string): string {
  return crypto.createHash('sha256').update(data).digest('hex');
}

function formatTimestampCompact(date: Date): string {
  return date.toISOString().replace(/[-:]/g, '').replace(/\.\d{3}Z$/, 'Z');
}

function getAllMemories(search = ''): Memory[] {
  const q = search.trim().toLowerCase();
  const list = q
    ? memories.filter(
        (m) =>
          m.title.toLowerCase().includes(q) ||
          m.content.toLowerCase().includes(q) ||
          m.category.toLowerCase().includes(q)
      )
    : memories;
  return [...list].sort(
    (a, b) => new Date(b.created_at).getTime() - new Date(a.created_at).getTime()
  );
}

function getAllDocuments(search = ''): DocumentRecord[] {
  const q = search.trim().toLowerCase();
  const list = q
    ? documents.filter((d) => d.original_name.toLowerCase().includes(q))
    : documents;
  return [...list].sort(
    (a, b) => new Date(b.uploaded_at).getTime() - new Date(a.uploaded_at).getTime()
  );
}

// ==========================================
// LOCAL AI ENGINE (ported from backend/ai_engine.py)
// ==========================================

function cleanText(text: string): string {
  return (text || '').replace(/\s+/g, ' ').trim();
}

function splitSentences(text: string): string[] {
  const cleaned = cleanText(text);
  if (!cleaned) return [];
  return cleaned
    .split(/(?<=[.!?])\s+/)
    .map((s) => s.trim())
    .filter(Boolean);
}

function summarizeMemory(
  title: string,
  content: string,
  maxSentences = 3,
  maxChars = 300
): string {
  const cleanedContent = cleanText(content);
  if (!cleanedContent) return '';

  const cleanedTitle = cleanText(title);
  const lead = cleanedTitle ? `${cleanedTitle}. ` : '';

  const selected = splitSentences(cleanedContent).slice(0, maxSentences);
  if (selected.length === 0) {
    return (lead + cleanedContent.slice(0, maxChars)).trim();
  }

  let summary = lead + selected.join(' ');
  if (summary.length > maxChars) {
    const truncated = summary.slice(0, maxChars);
    const lastSpace = truncated.lastIndexOf(' ');
    summary = (lastSpace > 0 ? truncated.slice(0, lastSpace) : truncated) + '…';
  }
  return summary.trim();
}

function reflectOnMemories(items: Memory[]): string {
  if (items.length === 0) {
    return (
      'Your time machine is empty. Create your first memory to begin ' +
      'travelling through your own history.'
    );
  }

  const count = items.length;
  const counts = new Map<string, number>();
  for (const m of items) {
    const cat = m.category || 'General';
    counts.set(cat, (counts.get(cat) || 0) + 1);
  }
  let topCategory = 'General';
  let topCount = 0;
  for (const [cat, c] of counts.entries()) {
    if (c > topCount) {
      topCategory = cat;
      topCount = c;
    }
  }

  const totalWords = items.reduce((sum, m) => {
    const words = (m.content || '').trim().split(/\s+/).filter(Boolean);
    return sum + words.length;
  }, 0);
  const avgWords = Math.floor(totalWords / count);

  const dated = items
    .map((m) => new Date((m.created_at || '').replace(' ', 'T')))
    .filter((d) => !Number.isNaN(d.getTime()))
    .sort((a, b) => a.getTime() - b.getTime());

  let span = 'undated';
  if (dated.length > 0) {
    const fmt = (d: Date) =>
      d.toLocaleDateString('en-US', { month: 'long', year: 'numeric' });
    span = `from ${fmt(dated[0])} to ${fmt(dated[dated.length - 1])}`;
  }

  const lines = [
    `You have ${count} ${count === 1 ? 'memory' : 'memories'} recorded ${span}.`,
    `Most entries are in the '${topCategory}' category (${topCount}).`,
    `Roughly ${totalWords} words have been captured (about ${avgWords} words per memory).`,
  ];

  const recent = [...items]
    .sort((a, b) => (b.created_at || '').localeCompare(a.created_at || ''))
    .slice(0, 3);
  if (recent.length > 0) {
    const names = recent.map((m) => m.title || 'Untitled').join(', ');
    lines.push(`Recent stops: ${names}.`);
  }

  lines.push(
    'Keep adding entries and your time machine will grow richer with every visit.'
  );
  return lines.join(' ');
}

function categoryInsights(items: Memory[]): Array<{ category: string; count: number }> {
  const counts = new Map<string, number>();
  for (const m of items) {
    const cat = m.category || 'General';
    counts.set(cat, (counts.get(cat) || 0) + 1);
  }
  return [...counts.entries()]
    .map(([category, count]) => ({ category, count }))
    .sort((a, b) => b.count - a.count);
}

function searchRelevance(query: string, items: Memory[]): Memory[] {
  const cleaned = cleanText(query).toLowerCase();
  if (!cleaned) return items;

  const terms = cleaned.split(/\s+/).filter(Boolean);
  if (terms.length === 0) return items;

  const scored: Array<{ score: number; memory: Memory }> = [];
  for (const m of items) {
    const haystack = `${m.title || ''} ${m.content || ''} ${m.category || ''}`.toLowerCase();
    let score = 0;
    for (const term of terms) {
      let idx = 0;
      while ((idx = haystack.indexOf(term, idx)) !== -1) {
        score += 1;
        idx += term.length;
      }
    }
    if (score > 0) {
      scored.push({ score, memory: m });
    }
  }
  scored.sort((a, b) => b.score - a.score);
  return scored.map((pair) => pair.memory);
}

// ==========================================
// BACKUP & EXPORT HELPERS
// ==========================================

function exportMemoriesPayload(items: Memory[]) {
  return {
    format: 'time-machine-memories',
    version: 1,
    exported_at: utcNow(),
    memories: items.map((m) => {
      const attached = memoryAttachments
        .filter((a) => a.memory_id === m.id)
        .sort((a, b) => a.attached_at.localeCompare(b.attached_at));
      return {
        ...m,
        attached_documents: attached.map((a) => ({
          document_id: a.document_id,
          attached_at: a.attached_at,
        })),
        attached_document_ids: attached.map((a) => a.document_id),
      };
    }),
  };
}

function exportDocumentsPayload(items: DocumentRecord[]) {
  return {
    format: 'time-machine-documents',
    version: 1,
    exported_at: utcNow(),
    documents: items.map((d) => {
      const attached = memoryAttachments
        .filter((a) => a.document_id === d.id)
        .sort((a, b) => a.attached_at.localeCompare(b.attached_at));
      return {
        ...d,
        attached_memory_ids: attached.map((a) => a.memory_id),
        attachments: attached.map((a) => ({
          memory_id: a.memory_id,
          attached_at: a.attached_at,
        })),
      };
    }),
  };
}

async function createBackupBundle(): Promise<BackupManifest> {
  const now = new Date();
  const timestamp = formatTimestampCompact(now);
  const id = crypto.randomBytes(16).toString('hex');
  const filename = `time-machine-${timestamp}-${id.slice(0, 8)}.zip`;

  const snapshot = {
    memories,
    documents,
    memory_attachments: memoryAttachments,
  };
  const databaseJson = Buffer.from(JSON.stringify(snapshot, null, 2), 'utf-8');

  const docHashes: Record<string, string> = {};
  const zip = new JSZip();

  for (const [name, buf] of [...documentFiles.entries()].sort(([a], [b]) =>
    a.localeCompare(b)
  )) {
    docHashes[name] = sha256(buf);
    zip.file(`documents/${name}`, buf);
  }

  const manifest: BackupManifest = {
    id,
    filename,
    created_at: now.toISOString(),
    kind: 'time-machine-bundle',
    format: 'time-machine-backup',
    version: 1,
    database: 'database/memories.json',
    database_sha256: sha256(databaseJson),
    documents: docHashes,
  };

  zip.file('manifest.json', JSON.stringify(manifest, null, 2));
  zip.file('database/memories.json', databaseJson);

  const buffer = await zip.generateAsync({ type: 'nodebuffer', compression: 'DEFLATE' });
  manifest.size_bytes = buffer.length;

  backups.set(filename, {
    filename,
    created_at: manifest.created_at,
    size_bytes: buffer.length,
    kind: 'bundle',
    buffer,
  });

  return manifest;
}

function isSafeFilename(name: string): boolean {
  return Boolean(name) && path.basename(name) === name && !name.includes('..');
}

// ==========================================
// EXPRESS APP
// ==========================================

const app = express();
app.use(express.json({ limit: '5mb' }));

const documentUpload = multer({
  storage: multer.memoryStorage(),
  limits: { fileSize: MAX_FILE_SIZE },
});

const restoreUpload = multer({
  storage: multer.memoryStorage(),
  limits: { fileSize: MAX_RESTORE_SIZE },
});

// Health endpoint
app.get('/api/health', (_req: Request, res: Response) => {
  res.json({ message: 'TIME MACHINE API is running' });
});

// Memories CRUD
app.get('/api/memories', (req: Request, res: Response) => {
  const search = typeof req.query.search === 'string' ? req.query.search : '';
  res.json(getAllMemories(search));
});

app.post('/api/memories', (req: Request, res: Response) => {
  const title = typeof req.body?.title === 'string' ? req.body.title.trim() : '';
  const content = typeof req.body?.content === 'string' ? req.body.content.trim() : '';
  const category =
    typeof req.body?.category === 'string' && req.body.category.trim()
      ? req.body.category.trim().slice(0, 80)
      : 'General';

  if (!title || title.length > 200 || !content) {
    res.status(400).json({ detail: 'Valid title (1-200 chars) and content are required.' });
    return;
  }

  const now = utcNow();
  const memory: Memory = {
    id: nextMemoryId++,
    title,
    content,
    category,
    created_at: now,
    updated_at: now,
  };
  memories.push(memory);
  res.json(memory);
});

app.put('/api/memories/:memoryId', (req: Request, res: Response) => {
  const memoryId = Number(req.params.memoryId);
  const title = typeof req.body?.title === 'string' ? req.body.title.trim() : '';
  const content = typeof req.body?.content === 'string' ? req.body.content.trim() : '';
  const category =
    typeof req.body?.category === 'string' && req.body.category.trim()
      ? req.body.category.trim().slice(0, 80)
      : 'General';

  if (!title || title.length > 200 || !content) {
    res.status(400).json({ detail: 'Valid title (1-200 chars) and content are required.' });
    return;
  }

  const memory = memories.find((m) => m.id === memoryId);
  if (!memory) {
    res.status(404).json({ detail: 'Memory not found' });
    return;
  }

  memory.title = title;
  memory.content = content;
  memory.category = category;
  memory.updated_at = utcNow();
  res.json(memory);
});

app.delete('/api/memories/:memoryId', (req: Request, res: Response) => {
  const memoryId = Number(req.params.memoryId);
  const idx = memories.findIndex((m) => m.id === memoryId);
  if (idx === -1) {
    res.status(404).json({ detail: 'Memory not found' });
    return;
  }
  memories.splice(idx, 1);
  memoryAttachments = memoryAttachments.filter((a) => a.memory_id !== memoryId);
  res.json({ message: 'Memory deleted successfully' });
});

// Stats
app.get('/api/stats', (_req: Request, res: Response) => {
  res.json({
    total_memories: memories.length,
    total_documents: documents.length,
  });
});

// Documents
app.get('/api/documents', (req: Request, res: Response) => {
  const search = typeof req.query.search === 'string' ? req.query.search : '';
  res.json(getAllDocuments(search));
});

app.post('/api/documents', (req: Request, res: Response) => {
  documentUpload.single('file')(req, res, (err: unknown) => {
    if (err) {
      const msg =
        err instanceof multer.MulterError && err.code === 'LIMIT_FILE_SIZE'
          ? 'File exceeds the 25 MB limit.'
          : 'Invalid upload request.';
      res.status(400).json({ detail: msg });
      return;
    }

    const file = req.file;
    if (!file) {
      res.status(400).json({ detail: 'No file provided.' });
      return;
    }

    const originalName = path.basename(file.originalname || '');
    const extension = path.extname(originalName).toLowerCase();

    if (!ALLOWED_EXTENSIONS.has(extension)) {
      res.status(400).json({ detail: 'File type is not allowed.' });
      return;
    }

    if (!file.buffer || file.buffer.length === 0) {
      res.status(400).json({ detail: 'Empty files are not allowed.' });
      return;
    }

    if (file.buffer.length > MAX_FILE_SIZE) {
      res.status(400).json({ detail: 'File exceeds the 25 MB limit.' });
      return;
    }

    const storedName = `${crypto.randomBytes(16).toString('hex')}${extension}`;
    documentFiles.set(storedName, file.buffer);

    const record: DocumentRecord = {
      id: nextDocumentId++,
      original_name: originalName,
      stored_name: storedName,
      file_size: file.buffer.length,
      file_type: extension,
      uploaded_at: utcNow(),
    };
    documents.push(record);
    res.json(record);
  });
});

app.get('/api/documents/:documentId/download', (req: Request, res: Response) => {
  const documentId = Number(req.params.documentId);
  const doc = documents.find((d) => d.id === documentId);
  if (!doc) {
    res.status(404).json({ detail: 'Document not found' });
    return;
  }

  const buffer = documentFiles.get(doc.stored_name);
  if (!buffer) {
    res.status(404).json({ detail: 'File missing from storage' });
    return;
  }

  res.setHeader(
    'Content-Disposition',
    `attachment; filename="${doc.original_name.replace(/"/g, '')}"`
  );
  res.setHeader('Content-Type', 'application/octet-stream');
  res.send(buffer);
});

app.delete('/api/documents/:documentId', (req: Request, res: Response) => {
  const documentId = Number(req.params.documentId);
  const idx = documents.findIndex((d) => d.id === documentId);
  if (idx === -1) {
    res.status(404).json({ detail: 'Document not found' });
    return;
  }

  const [removed] = documents.splice(idx, 1);
  documentFiles.delete(removed.stored_name);
  memoryAttachments = memoryAttachments.filter((a) => a.document_id !== documentId);
  res.json({ message: 'Document deleted successfully' });
});

// Timeline
app.get('/api/timeline', (_req: Request, res: Response) => {
  const items = [
    ...memories.map((m) => ({
      id: m.id,
      type: 'memory',
      title: m.title,
      description: m.content,
      category: m.category,
      created_at: new Date(m.created_at.replace(' ', 'T')).toISOString(),
    })),
    ...documents.map((d) => ({
      id: d.id,
      type: 'document',
      title: d.original_name,
      description: `${d.file_type} · ${d.file_size} bytes`,
      category: 'Document',
      created_at: new Date(d.uploaded_at).toISOString(),
      download_url: `/api/documents/${d.id}/download`,
    })),
  ];

  items.sort(
    (a, b) => new Date(b.created_at).getTime() - new Date(a.created_at).getTime()
  );
  res.json(items);
});

// Attachments
app.post(
  '/api/memories/:memoryId/documents/:documentId',
  (req: Request, res: Response) => {
    const memoryId = Number(req.params.memoryId);
    const documentId = Number(req.params.documentId);

    const memory = memories.find((m) => m.id === memoryId);
    if (!memory) {
      res.status(404).json({ detail: 'Memory not found.' });
      return;
    }

    const doc = documents.find((d) => d.id === documentId);
    if (!doc) {
      res.status(404).json({ detail: 'Document not found.' });
      return;
    }

    const exists = memoryAttachments.some(
      (a) => a.memory_id === memoryId && a.document_id === documentId
    );
    if (exists) {
      res.status(404).json({ detail: 'This document is already attached to this memory.' });
      return;
    }

    memoryAttachments.push({
      id: nextAttachmentId++,
      memory_id: memoryId,
      document_id: documentId,
      attached_at: utcNow(),
    });
    res.json({ message: 'Document attached successfully.' });
  }
);

app.get('/api/memories/:memoryId/documents', (req: Request, res: Response) => {
  const memoryId = Number(req.params.memoryId);
  const attached = memoryAttachments
    .filter((a) => a.memory_id === memoryId)
    .sort((a, b) => b.attached_at.localeCompare(a.attached_at))
    .map((a) => {
      const doc = documents.find((d) => d.id === a.document_id);
      return doc ? { ...doc, attached_at: a.attached_at } : null;
    })
    .filter(Boolean);
  res.json(attached);
});

app.delete(
  '/api/memories/:memoryId/documents/:documentId',
  (req: Request, res: Response) => {
    const memoryId = Number(req.params.memoryId);
    const documentId = Number(req.params.documentId);
    const before = memoryAttachments.length;
    memoryAttachments = memoryAttachments.filter(
      (a) => !(a.memory_id === memoryId && a.document_id === documentId)
    );
    if (memoryAttachments.length === before) {
      res.status(404).json({ detail: 'Attachment not found.' });
      return;
    }
    res.json({ message: 'Attachment removed successfully.' });
  }
);

// AI endpoints (stdlib-equivalent local heuristics, no external API keys)
app.post('/api/ai/summarize', (req: Request, res: Response) => {
  const memoryId = Number(req.body?.memory_id);
  const memory = memories.find((m) => m.id === memoryId);
  if (!memory) {
    res.status(404).json({ detail: 'Memory not found' });
    return;
  }
  res.json({
    memory_id: memory.id,
    title: memory.title,
    summary: summarizeMemory(memory.title, memory.content),
  });
});

app.post('/api/ai/reflect', (_req: Request, res: Response) => {
  res.json({ reflection: reflectOnMemories(memories) });
});

app.get('/api/ai/insights', (_req: Request, res: Response) => {
  res.json({
    total_memories: memories.length,
    total_documents: documents.length,
    categories: categoryInsights(memories),
  });
});

app.get('/api/ai/search', (req: Request, res: Response) => {
  const query = typeof req.query.query === 'string' ? req.query.query : '';
  res.json({ results: searchRelevance(query, memories) });
});

// Backups & Exports
app.post('/api/backups', async (_req: Request, res: Response) => {
  try {
    const manifest = await createBackupBundle();
    res.json(manifest);
  } catch (err) {
    const detail = err instanceof Error ? err.message : 'Backup failed';
    res.status(500).json({ detail });
  }
});

app.get('/api/backups', (_req: Request, res: Response) => {
  const history = [...backups.values()]
    .map(({ filename, created_at, size_bytes, kind }) => ({
      filename,
      created_at,
      size_bytes,
      kind,
    }))
    .sort((a, b) => new Date(b.created_at).getTime() - new Date(a.created_at).getTime());
  res.json({ backups: history });
});

app.get('/api/backups/:filename/download', (req: Request, res: Response) => {
  const filename = String(req.params.filename || '');
  if (!isSafeFilename(filename)) {
    res.status(404).json({ detail: 'Backup not found' });
    return;
  }
  const entry = backups.get(filename);
  if (!entry) {
    res.status(404).json({ detail: 'Backup not found' });
    return;
  }
  res.setHeader('Content-Disposition', `attachment; filename="${filename}"`);
  res.setHeader('Content-Type', 'application/zip');
  res.send(entry.buffer);
});

app.get('/api/export/memories', (_req: Request, res: Response) => {
  res.setHeader(
    'Content-Disposition',
    'attachment; filename="time-machine-memories.json"'
  );
  res.json(exportMemoriesPayload(getAllMemories()));
});

app.get('/api/export/documents', (_req: Request, res: Response) => {
  res.setHeader(
    'Content-Disposition',
    'attachment; filename="time-machine-documents.json"'
  );
  res.json(exportDocumentsPayload(getAllDocuments()));
});

app.post('/api/backups/restore', (req: Request, res: Response) => {
  const confirmed = req.query.confirm === 'true';
  if (!confirmed) {
    res.status(409).json({ detail: 'Restore requires explicit confirmation.' });
    return;
  }

  restoreUpload.single('file')(req, res, async (err: unknown) => {
    if (err) {
      const msg =
        err instanceof multer.MulterError && err.code === 'LIMIT_FILE_SIZE'
          ? 'Restore file exceeds the 100 MB limit.'
          : 'Invalid restore upload.';
      res.status(400).json({ detail: msg });
      return;
    }

    const file = req.file;
    if (!file || !file.buffer || file.buffer.length === 0) {
      res.status(400).json({ detail: 'Restore file is empty.' });
      return;
    }

    try {
      const zip = await JSZip.loadAsync(file.buffer);
      const entryNames = Object.keys(zip.files);
      for (const name of entryNames) {
        if (path.isAbsolute(name) || name.split('/').includes('..')) {
          throw new Error('Backup archive contains an unsafe path.');
        }
      }

      const manifestEntry = zip.file('manifest.json');
      if (!manifestEntry) {
        throw new Error('Backup archive is missing manifest.json.');
      }

      const manifest = JSON.parse(await manifestEntry.async('string')) as BackupManifest;
      if (manifest.format !== 'time-machine-backup' || manifest.version !== 1) {
        throw new Error('Unsupported backup archive format.');
      }

      if (manifest.database !== 'database/memories.json') {
        throw new Error(
          'Legacy SQLite (.db) backups cannot be restored in the in-memory Node.js runtime. Please restore a .zip bundle created by this app.'
        );
      }

      const dbEntry = zip.file('database/memories.json');
      if (!dbEntry) {
        throw new Error('Backup archive is missing database/memories.json.');
      }

      const dbBuffer = await dbEntry.async('nodebuffer');
      if (manifest.database_sha256 && sha256(dbBuffer) !== manifest.database_sha256) {
        throw new Error('Backup database checksum does not match.');
      }

      const parsed = JSON.parse(dbBuffer.toString('utf-8')) as {
        memories?: Memory[];
        documents?: DocumentRecord[];
        memory_attachments?: MemoryAttachment[];
      };

      if (
        !Array.isArray(parsed.memories) ||
        !Array.isArray(parsed.documents) ||
        !Array.isArray(parsed.memory_attachments)
      ) {
        throw new Error('Backup data is missing required collections.');
      }

      const restoredFiles = new Map<string, Buffer>();
      const docHashes = manifest.documents || {};
      for (const [docName, expectedHash] of Object.entries(docHashes)) {
        if (!isSafeFilename(docName)) {
          throw new Error('Backup archive has an unsafe document name.');
        }
        const docFile = zip.file(`documents/${docName}`);
        if (!docFile) {
          throw new Error('Backup archive is missing a documented file.');
        }
        const buf = await docFile.async('nodebuffer');
        if (sha256(buf) !== expectedHash) {
          throw new Error('Backup document checksum does not match.');
        }
        restoredFiles.set(docName, buf);
      }

      const safetyBackup = await createBackupBundle();

      memories = parsed.memories;
      documents = parsed.documents;
      memoryAttachments = parsed.memory_attachments;

      for (const [docName, buf] of restoredFiles.entries()) {
        documentFiles.set(docName, buf);
      }

      nextMemoryId = memories.reduce((max, m) => Math.max(max, m.id), 0) + 1;
      nextDocumentId = documents.reduce((max, d) => Math.max(max, d.id), 0) + 1;
      nextAttachmentId = memoryAttachments.reduce((max, a) => Math.max(max, a.id), 0) + 1;

      res.json({
        message: 'Database restored successfully.',
        safety_backup: safetyBackup,
      });
    } catch (restoreErr) {
      const detail =
        restoreErr instanceof Error ? restoreErr.message : 'Invalid backup archive.';
      res.status(400).json({ detail });
    }
  });
});

// ==========================================
// VITE DEV MIDDLEWARE / STATIC PROD SERVING
// ==========================================

async function startServer() {
  const isProd = process.env.NODE_ENV === 'production' && fs.existsSync(DIST_DIR);

  if (!isProd) {
    const { createServer: createViteServer } = await import('vite');
    const vite = await createViteServer({
      root: FRONTEND_DIR,
      configFile: path.resolve(FRONTEND_DIR, 'vite.config.js'),
      server: {
        middlewareMode: true,
        hmr: false,
      },
      appType: 'spa',
    });
    app.use(vite.middlewares);
  } else {
    app.use(express.static(DIST_DIR));
    app.use((req: Request, res: Response, next: NextFunction) => {
      if (req.method !== 'GET' || req.path.startsWith('/api/')) {
        next();
        return;
      }
      res.sendFile(path.resolve(DIST_DIR, 'index.html'));
    });
  }

  app.listen(PORT, HOST, () => {
    console.log(`TIME MACHINE server running on http://${HOST}:${PORT}`);
  });
}

startServer().catch((err) => {
  console.error('Failed to start server:', err);
  process.exit(1);
});
