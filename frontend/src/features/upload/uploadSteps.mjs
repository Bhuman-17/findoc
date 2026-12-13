// "Add a document" (Part 0.2/0.3): plain-language steps, errors and document labels.
// Pure functions so the progress states and the error mapping are unit-tested in Node.

export const STEPS = ['Uploading', 'Reading pages', 'Finding tables', 'Ready'];
// B-23 (v1.1): what each stage does, in plain words (shown under the progress steps).
export const STEP_HELP = 'Reading pages: the file is parsed page by page (scanned pages and chart images are read too). Finding tables: tables become rows FinDoc can calculate with, and the text is indexed for search with page numbers. Ready: ask questions; every answer cites its page. Live prices elsewhere in FinDoc come from public market data (delayed), never from your documents.';
export const MAX_MB = 25;      // same limits as POST /api/documents/upload (settings.max_upload_mb / max_ingest_pages)
export const MAX_PAGES = 150;
export const LIMIT_NOTE = `PDF reports up to ${MAX_PAGES} pages (max ${MAX_MB} MB). For a longer annual report, upload its financial statements section or the quarterly results PDF.`;
const ACCEPT = ['pdf', 'docx', 'xlsx', 'xls', 'csv', 'txt', 'md', 'png', 'jpg', 'jpeg', 'webp'];
export const ACCEPT_ATTR = ACCEPT.map(e => `.${e}`).join(',');

// Ingestion job (status, stage) -> step index 0..3, or -1 when it failed.
export function stepOf(job) {
  if (!job) return 0;
  if (job.status === 'completed' || job.stage === 'complete') return 3;
  if (job.status === 'failed' || job.stage === 'failed' || job.stage === 'storage_unavailable') return -1;
  if (['llamaparse', 'extraction'].includes(job.stage)) return 1;
  if (['chunking', 'persisting', 'vector', 'structured', 'quality'].includes(job.stage)) return 2;
  return 0;
}

// Overall percent for the progress bar (the job's own progress when it has one).
export function percentOf(job) {
  const step = stepOf(job);
  if (step === 3) return 100;
  const p = Number(job?.progress);
  return Number.isFinite(p) && p > 0 ? Math.min(99, Math.max(2, Math.round(p))) : [3, 30, 70][Math.max(0, step)];
}

// Any backend / browser error -> one plain sentence (no stack traces or service names).
export function plainError(message) {
  const m = String(message || '').toLowerCase();
  // The server's size/page refusal is already plain and carries the real page count: show it as written.
  if (/^this (report has \d+ pages|file is \d+ mb)\./.test(m)) return String(message).trim();
  if (/cancel/.test(m)) return 'Cancelled before it started. Add it again when you are ready.';
  if (/password|encrypt/.test(m)) return 'Password-protected file. Remove the password and upload it again.';
  if (/larger than|oversized|413|too large/.test(m)) return `This file is larger than ${MAX_MB} MB. FinDoc reads PDF reports up to ${MAX_PAGES} pages (max ${MAX_MB} MB).`;
  if (/supported files|unsupported|not supported/.test(m)) return "This file type isn't supported. Use PDF, Word, Excel, CSV, PNG or JPG.";
  if (/does not match its extension|corrupt|damaged/.test(m)) return "This file looks damaged or isn't the type its name says.";
  if (/empty/.test(m)) return 'This file is empty.';
  if (/storage .*unavailable|temporarily unavailable|503/.test(m)) return 'Storage is busy right now. Try again in a minute.';
  if (/no text|scanned|could not extract|no pages/.test(m)) return "We couldn't find any readable text in this file.";
  if (/network|failed to fetch|timeout|timed out/.test(m)) return 'The connection dropped while uploading. Try again.';
  return "We couldn't read this file. Try again, or upload a different copy.";
}

// Check files before upload: type and size, in plain words.
export function checkFile(file) {
  const ext = String(file?.name || '').split('.').pop().toLowerCase();
  if (!ACCEPT.includes(ext)) return "This file type isn't supported. Use PDF, Word, Excel, CSV, PNG or JPG.";
  if (Number(file?.size) > MAX_MB * 1024 * 1024) return `This file is ${Math.round(Number(file.size) / 2 ** 20)} MB. FinDoc reads PDF reports up to ${MAX_PAGES} pages (max ${MAX_MB} MB).`;
  if (Number(file?.size) === 0) return 'This file is empty.';
  return null;
}

// Rough reading time shown on the upload card before the job reports progress. Annual-report PDFs run about
// 25-60 KB a page; reading + indexing takes roughly 1 minute per 40 pages on the 512 MB server.
export function estimateMinutes(bytes, pages = null) {
  const p = Number(pages) > 0 ? Number(pages) : Math.max(1, Math.round(Number(bytes || 0) / (45 * 1024)));
  return Math.min(10, Math.max(1, Math.ceil(p / 40)));
}

export function estimateText(file, job) {
  if (job && (job.status === 'completed' || job.status === 'failed')) return '';
  const pages = Number(String(job?.message || '').match(/page \d+ of (\d+)/i)?.[1]) || null;
  const min = estimateMinutes(file?.size, pages);
  return `Usually ready in about ${min} minute${min === 1 ? '' : 's'}.`;
}

// The job's technical progress message -> one plain status line for the upload card.
export function plainStatus(job) {
  if (!job || job.status === 'completed' || job.status === 'failed') return '';
  const page = String(job.message || '').match(/page (\d+) of (\d+)/i);
  if (page) return `Reading your report (page ${page[1]} of ${page[2]})…`;
  if (job.stage === 'queued' || job.status === 'queued' && job.queue) return job.queue?.text || (/^You're/.test(job.message || '') ? job.message : 'Waiting for another job to finish…');
  if (['llamaparse', 'extraction'].includes(job.stage)) return 'Reading pages, tables and charts…';
  if (job.stage === 'chunking') return 'Reading your report…';
  if (job.stage === 'persisting') return 'Saving your report…';
  if (job.stage === 'vector') return 'Making it searchable…';
  if (['structured', 'quality'].includes(job.stage)) return 'Finding the key numbers…';
  return 'Uploading…';
}

// Plain document type from its name (never "chunks", "pgvector" or similar).
export function docType(doc) {
  const n = `${doc?.filename || ''} ${doc?.company_name || ''}`.toLowerCase();
  if (/annual[ _-]?report|\bar[ _-]?20\d\d/.test(n)) return 'Annual report';
  if (/result|quarter|\bq[1-4]\b|earnings|media[ _-]?release/.test(n)) return 'Quarterly results';
  if (/statement|balance|cash[ _-]?flow|p&l|profit/.test(n)) return 'Financial statement';
  if (/polic/.test(n)) return 'Policy';
  return 'Document';
}

export function docStatus(doc) {
  const s = String(doc?.status || 'processed').toLowerCase();
  if (s === 'processed' || s === 'ready' || s === 'completed') return 'Ready';
  if (s === 'failed' || s === 'error') return "Couldn't read";
  return 'Reading';
}

// "184 pages · Annual report · Ready"
export function docMeta(doc) {
  const pages = Number(doc?.page_count);
  return [Number.isFinite(pages) && pages > 0 ? `${pages} page${pages === 1 ? '' : 's'}` : null, docType(doc), docStatus(doc)].filter(Boolean).join(' · ');
}
