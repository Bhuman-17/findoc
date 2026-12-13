// Turns model text into what a customer reads: no audit headings, no "Sources" dump,
// and citation tags become small chips (rendered by RichAnswer via #cite- links).
const GROUP = /\[((?:[A-Z]{1,2}\d{1,3})(?:\s*,\s*[A-Z]{1,2}\d{1,3})*)\]/g;
// "Sources:" on its own line, or inline ("Sources: [M2] [M1] [C1]", live run 2026-11-11).
const SOURCES_TAIL = /\n[ \t]*(?:#{1,4}[ \t]*)?\**[ \t]*(?:Sources|References|Evidence used)[ \t]*\**[ \t]*(?::|\n)[\s\S]*$/i;
const AUDIT_HEADING = /^(?:#{1,4}\s*)?\**\s*(?:Direct answer|Short answer|Key numbers|Key facts|Key items|(?:\d\s*[–-]\s*\d\s+)?(?:concise |high[‑-]value |evidence[‑-]backed )?insights|Short insights|Calculation[ \t]*\/[ \t]*Details[^\n:]*|What(?:['’]s| is) missing(?:[ \t]*\/[ \t]*limit(?:s|ations))?|Limits|Limitations|Caveats)(?:[ \t]*\([^)\n]{0,80}\))?[ \t]*\**[ \t]*(?::|—|$)[ \t]*\**[ \t]*/gim;

export function cleanAnswer(text) {
  let out = '\n' + String(text || '');
  out = out.replace(SOURCES_TAIL, '').replace(/^\n/, '');
  out = out.replace(AUDIT_HEADING, '').replace(/[ \t]*\(period n\/a\)/g, '');
  return out.replace(/\n{3,}/g, '\n\n').trim();
}

export function citationMarkdown(text) {
  const linked = String(text || '').replace(GROUP, (_m, ids) =>
    [...new Set(ids.split(/\s*,\s*/))].map(id => `[${id}](#cite-${id})`).join(''));
  // "[M1](#cite-M1), [M1](#cite-M1)" -> one chip
  return linked.replace(/(\[([A-Z]{1,2}\d{1,3})\]\(#cite-\2\))(?:\s*,?\s*\1)+/g, '$1');
}

export function sourceTitles(payload) {
  const map = {};
  for (const c of payload?.citations || []) if (c?.citation_id) map[c.citation_id] = String(c.title || c.source_type || '');
  return map;
}

export function friendlyStatus(payload) {
  if (!payload) return null;
  const audit = payload.audit || {};
  const kind = audit.agent?.answer_kind;
  if (payload.route === 'GUARDRAIL') return { tone: 'neutral', label: "Outside FinDoc's scope" };
  if (kind === 'conversation') return null;
  if (kind === 'general-knowledge') return { tone: 'neutral', label: 'General explanation' };
  const cites = payload.citations || [];
  const n = cites.length;
  const types = new Set(cites.map(c => c.source_type));
  const plural = n === 1 ? '' : 's';
  if (types.has('CALCULATION') && n === 1) return { tone: 'calc', label: 'Exact calculation' };
  if (types.has('DOCUMENT') && !types.has('WEB') && !types.has('MCP')) return { tone: 'docs', label: `From your documents · ${n} source${plural}` };
  if (types.has('WEB') || types.has('MCP')) return { tone: 'live', label: `Live data · ${n} source${plural}` };
  if (payload.route === 'CHAT') return null;
  return n ? { tone: 'neutral', label: `${n} source${plural}` } : null;
}

export const DISCLAIMER = 'AI-generated. It can make mistakes, so check important figures. Not investment advice.';

// Text for the clipboard: clean layout and no citation tags.
export function copyText(text) {
  return cleanAnswer(text).replace(/(?:\s*,?\s*\[(?:[A-Z]{1,2}\d{1,3})(?:\s*,\s*[A-Z]{1,2}\d{1,3})*\])+/g, '').replace(/[ \t]+\n/g, '\n').trim();
}

// Source chips under an answer: label + readable title, in citation order, deduplicated.
export function sourceChips(payload) {
  const seen = new Set();
  const out = [];
  for (const c of payload?.citations || []) {
    const id = c?.citation_id;
    if (!id || seen.has(id)) continue;
    seen.add(id);
    const raw = String(c.title || '').replace(/\s+/g, ' ').replace(/\s*\([^()]*\)\s*$/, '').trim();
    const title = c.source_type === 'CALCULATION' ? 'FinDoc calculator' : (raw || c.source_type || 'Source');
    out.push({ id, title: title.length > 60 ? `${title.slice(0, 57)}…` : title, url: /^https?:\/\//.test(String(c.source_ref || c.url || '')) ? String(c.source_ref || c.url) : null });
  }
  return out.slice(0, 8);
}

// Mobile v3: ONE source card under an answer ("file · page N"). Sources are deduplicated by file + page, so
// S1 and S3 from the same page of the same report count once; the card says how many others there are.
export function sourceCard(payload) {
  const seen = new Map();
  for (const c of payload?.citations || []) {
    if (!c) continue;
    const raw = String(c.title || c.filename || '').replace(/\s+/g, ' ').replace(/\s*\([^()]*\)\s*$/, '').trim();
    const title = c.source_type === 'CALCULATION' ? 'FinDoc calculator' : (raw || c.source_type || 'Source');
    const page = c.page ?? c.page_number ?? c.page_start ?? null;
    const key = `${title.toLowerCase()}|${page ?? ''}`;
    if (seen.has(key)) continue;
    const url = /^https?:\/\//.test(String(c.source_ref || c.url || '')) ? String(c.source_ref || c.url) : null;
    seen.set(key, { title, page: page != null && page !== '' ? Number(page) || page : null, url });
  }
  const list = [...seen.values()];
  return list.length ? { ...list[0], total: list.length, more: list.length - 1 } : null;
}
