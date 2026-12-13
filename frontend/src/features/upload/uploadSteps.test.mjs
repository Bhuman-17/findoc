import assert from 'node:assert/strict';
import { checkFile, docMeta, estimateMinutes, estimateText, plainStatus, percentOf, plainError, stepOf, STEPS } from './uploadSteps.mjs';

let n = 0;
const ok = (a, b) => { assert.deepEqual(a, b); n += 1; };

// Progress states: Uploading -> Reading pages -> Finding tables -> Ready (or failed).
ok(STEPS, ['Uploading', 'Reading pages', 'Finding tables', 'Ready']);
ok(stepOf({ status: 'queued', stage: 'uploaded' }), 0);
ok(stepOf({ status: 'running', stage: 'llamaparse' }), 1);
ok(stepOf({ status: 'running', stage: 'extraction' }), 1);
for (const stage of ['chunking', 'persisting', 'vector', 'structured', 'quality']) ok(stepOf({ status: 'running', stage }), 2);
ok(stepOf({ status: 'completed', stage: 'complete' }), 3);
ok(stepOf({ status: 'failed', stage: 'failed' }), -1);
ok(stepOf({ status: 'failed', stage: 'storage_unavailable' }), -1);
ok(percentOf({ status: 'running', stage: 'chunking', progress: 55 }), 55);
ok(percentOf({ status: 'completed', stage: 'complete', progress: 100 }), 100);
ok(percentOf({ status: 'queued', stage: 'uploaded' }), 3);

// Error mapping: plain words, never technical text.
ok(plainError('PDF is encrypted / password required'), 'Password-protected file. Remove the password and upload it again.');
ok(plainError('File is larger than the 100 MB FinDoc limit'), 'This file is larger than 25 MB. FinDoc reads PDF reports up to 150 pages (max 25 MB).');
ok(plainError('This report has 384 pages. FinDoc reads PDF reports up to 150 pages (max 25 MB). Upload the financial statements section or the quarterly results PDF instead, and FinDoc will read it in a few minutes.'),
   'This report has 384 pages. FinDoc reads PDF reports up to 150 pages (max 25 MB). Upload the financial statements section or the quarterly results PDF instead, and FinDoc will read it in a few minutes.');
ok(plainError('Supported files: PDF, XLS, XLSX, CSV, TXT, MD, DOCX'), "This file type isn't supported. Use PDF, Word, Excel, CSV, PNG or JPG.");
ok(plainError('File content does not match its extension'), "This file looks damaged or isn't the type its name says.");
ok(plainError('Document is empty'), 'This file is empty.');
ok(plainError('Private storage is temporarily unavailable; upload was not queued.'), 'Storage is busy right now. Try again in a minute.');
ok(plainError('Traceback (most recent call last): psycopg.OperationalError'), "We couldn't read this file. Try again, or upload a different copy.");

// File checks before upload.
ok(checkFile({ name: 'a.pdf', size: 10 }), null);
ok(checkFile({ name: 'a.exe', size: 10 }), "This file type isn't supported. Use PDF, Word, Excel, CSV, PNG or JPG.");
ok(checkFile({ name: 'a.pdf', size: 31 * 1024 * 1024 }), 'This file is 31 MB. FinDoc reads PDF reports up to 150 pages (max 25 MB).');
ok(checkFile({ name: 'a.pdf', size: 24 * 1024 * 1024 }), null);

// Reading-time estimate on the upload card.
ok(estimateMinutes(200 * 1024), 1);
ok(estimateMinutes(7 * 1024 * 1024), 4);
ok(estimateMinutes(0, 150), 4);
ok(estimateText({ size: 7 * 1024 * 1024 }, { status: 'running', message: 'Reading page 12 of 80' }), 'Usually ready in about 2 minutes.');
ok(estimateText({ size: 1 }, { status: 'completed' }), '');
ok(plainStatus({ status: 'running', stage: 'chunking', message: 'Table-aware hierarchical chunking page 12 of 80.' }), 'Reading your report (page 12 of 80)…');
ok(plainStatus({ status: 'running', stage: 'vector', message: 'Generating Azure embeddings and indexing pgvector.' }), 'Making it searchable…');
ok(plainStatus({ status: 'completed', stage: 'complete' }), '');

// Plain document labels.
ok(docMeta({ filename: 'Northwind_Annual_Report_2025.pdf', page_count: 184, status: 'processed', chunk_count: 7 }), '184 pages · Annual report · Ready');
ok(docMeta({ filename: 'RIL-Media-Release-Q2-FY2024-25.pdf', page_count: 1, status: 'processed' }), '1 page · Quarterly results · Ready');
ok(docMeta({ filename: 'minutes.docx', status: 'failed' }), "Document · Couldn't read");
ok(/chunk|pgvector|vector/i.test(docMeta({ filename: 'x.pdf', chunk_count: 7, vector_indexed: true })), false);
ok(plainStatus({ status: 'queued', stage: 'queued', queue: { text: "You're 2nd in line, about 2 min." } }), "You're 2nd in line, about 2 min.");
ok(plainError('Cancelled by the user.'), 'Cancelled before it started. Add it again when you are ready.');
console.log(`Add a document: ${n} assertions passed`);
