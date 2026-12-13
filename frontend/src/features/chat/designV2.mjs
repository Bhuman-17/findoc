// Design v2 (12 Nov 2026) answer and sidebar logic, kept pure so it is unit-tested in Node.
// Shared by every answer type: status pill, "Answered in X s", bold first sentence, boxed
// off-topic / safety replies, and the Recent list grouped Today / Yesterday / Last 7 days.

const CITE = /\[(?:[A-Z]{1,2}\d{1,3})(?:\s*,\s*[A-Z]{1,2}\d{1,3})*\]/;

// First sentence (with its citation tags) becomes the bold headline; the rest is the body.
// Only for prose that starts the answer: a list, table, heading or very long sentence stays as is.
export function splitHeadline(text) {
  const clean = String(text || '').trim();
  // A lone opening bullet is the direct answer written as a list item (report answers): it is the headline.
  const lone = clean.match(/^[-*•]\s+([^\n]+)(?:\n\s*\n|$)/);
  if (lone && lone[1].length >= 24 && lone[1].length <= 320) return { headline: lone[1].trim(), rest: clean.slice(lone[0].length).trim() };
  if (!clean || /^(?:[-*•]\s|\d+[.)]\s|#|\||>)/.test(clean)) return { headline: '', rest: clean };
  const firstPara = clean.split(/\n\s*\n/)[0];
  if (firstPara.includes('\n')) return { headline: '', rest: clean };
  // Sentence end: . ! ? (optionally followed by citation tags) then space/end, not inside a number like 1.94.
  const re = new RegExp(String.raw`[.!?](?:\s*${CITE.source})*(?:\s*[.!?])?(?=\s|$)`, 'g');
  let match;
  let end = -1;
  while ((match = re.exec(firstPara))) {
    const before = firstPara.slice(0, match.index);
    if (/\d$/.test(before) && /^\.\d/.test(firstPara.slice(match.index))) continue;
    if (/\b(?:Rs|vs|approx|e\.g|i\.e|Ltd|Inc|Co|No|p\.a|p)$/i.test(before)) continue;
    // A sentence goes on when the next word starts in lower case ("8.5% p.a. over 20 years").
    if (/^\s+[a-z]/.test(firstPara.slice(match.index + match[0].length))) continue;
    end = match.index + match[0].length;
    break;
  }
  if (end < 0) end = firstPara.length;
  const headline = firstPara.slice(0, end).trim();
  if (headline.length < 12 || headline.length > 320) return { headline: '', rest: clean };
  const rest = (firstPara.slice(end) + clean.slice(firstPara.length)).trim();
  return { headline, rest };
}

const seconds = ms => Math.round(ms / 100) / 10;   // design: 'Answered in 9.8 s'

export function answeredIn(payload) {
  const ms = Number(payload?.audit?.latency_ms);
  if (!Number.isFinite(ms) || ms <= 0 || payload?.route === 'CHAT') return '';
  return `Answered in ${seconds(ms)} s`;
}

// Off-topic and safety replies render as a bordered card with their own label (design p15).
export function boxedKind(payload) {
  if (payload?.route !== 'GUARDRAIL') return null;
  const reason = String(payload?.audit?.guardrail?.reason || '');
  return /^SECURITY_POLICY_OVERRIDE/i.test(reason) ? 'safety' : 'outside';
}

// Status pill text and tone (design: "Live prices · 3 sources", "Exact calculation",
// "Your document · 6 passages", "Explanation · no live data used", "Outside FinDoc").
export function statusPill(payload) {
  if (!payload) return null;
  const boxed = boxedKind(payload);
  if (boxed === 'safety') return { tone: 'danger', label: 'Blocked for safety' };
  if (boxed === 'outside') return { tone: 'neutral', label: 'Outside FinDoc' };
  const audit = payload.audit || {};
  const kind = audit.agent?.answer_kind;
  if (kind === 'conversation' || payload.route === 'CHAT') return null;
  const cards = Array.isArray(payload.cards) ? payload.cards : [];
  const cites = payload.citations || [];
  const n = cites.length;
  const s = n === 1 ? '' : 's';
  const types = new Set(cites.map(c => c.source_type));
  if (cards.some(c => c.type === 'portfolio')) return { tone: 'docs', label: 'Portfolio review' };
  if (kind === 'general-knowledge' || (!n && !cards.length)) return { tone: 'neutral', label: 'Explanation · no live data used' };
  if (types.size === 1 && types.has('CALCULATION')) return { tone: 'calc', label: 'Exact calculation' };
  if (types.has('DOCUMENT') && !types.has('WEB') && !types.has('MCP')) {
    const docs = new Set(cites.map(c => c.document_id || c.title).filter(Boolean)).size;
    return { tone: 'docs', label: docs > 1 ? `${docs} documents · ${n} passage${s}` : `Your document · ${n} passage${s}` };
  }
  // Figures extracted from the user's reports (SQL lane, calculations on them) are not live data (B-15).
  const REPORT_TYPES = new Set(['SQL', 'CALCULATOR', 'CALCULATION', 'DOCUMENT']);
  if (types.has('SQL') && [...types].every(t => REPORT_TYPES.has(t))) return { tone: 'docs', label: `From your reports · ${n} source${s}` };
  // The pill matches what was used: never "Live data · 0 sources" (live bug 2026-11-12).
  if (cards.some(c => c.type === 'series')) return { tone: 'live', label: n ? `Price history · ${n} source${s}` : 'Price history' };
  if (!n) return { tone: 'live', label: cards.some(c => c.type === 'history') ? 'Price history' : 'Market data' };
  const quotes = cards.filter(c => c.type === 'quote' || c.type === 'comparison').length;
  if (cards.some(c => c.type === 'news') && !quotes) return { tone: 'live', label: `News · ${n} source${s}` };
  if (quotes) return { tone: 'live', label: `${cards.some(c => c.type === 'comparison') ? 'Live prices' : 'Live price'} · ${n} source${s}` };
  if (cards.some(c => c.type === 'fund')) return { tone: 'live', label: `Fund data · ${n} source${s}` };
  return { tone: 'live', label: `Live data · ${n} source${s}` };
}

// Recent chats grouped like the design: Today, Yesterday, Last 7 days, Older (newest first).
export function groupConversations(conversations, now = new Date()) {
  const startOfDay = d => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
  const today = startOfDay(now);
  const day = 24 * 3600 * 1000;
  const groups = [['Today', []], ['Yesterday', []], ['Last 7 days', []], ['Older', []]];
  const sorted = [...(conversations || [])].sort((a, b) => String(b.updated_at || '').localeCompare(String(a.updated_at || '')));
  for (const c of sorted) {
    const t = Date.parse(c.updated_at || '');
    const d = Number.isFinite(t) ? startOfDay(new Date(t)) : -Infinity;
    const index = d >= today ? 0 : d >= today - day ? 1 : d >= today - 6 * day ? 2 : 3;
    groups[index][1].push(c);
  }
  return groups.filter(([, items]) => items.length).map(([label, items]) => ({ label, items }));
}

// Avatar initial for the compact profile card.
export function initial(nameOrEmail) {
  const m = String(nameOrEmail || '').trim().match(/[A-Za-z0-9]/);
  return m ? m[0].toUpperCase() : '?';
}

// Quoted page panel for answers from the user's documents (design p10): one entry per cited page,
// in citation order, with a short excerpt. Only documents the answer actually cited.
export function documentQuotes(payload) {
  const seen = new Set();
  const out = [];
  for (const c of payload?.citations || []) {
    if (c?.source_type !== 'DOCUMENT' || !c.excerpt) continue;
    const key = `${c.document_id || c.title}:${c.page_number ?? ''}`;
    if (seen.has(key)) continue;
    seen.add(key);
    const text = String(c.excerpt).replace(/\s+/g, ' ').trim();
    out.push({ id: c.citation_id, title: String(c.title || 'Your document'), page: c.page_number ?? null,
      documentId: c.document_id || null, excerpt: text.length > 360 ? `${text.slice(0, 357)}…` : text });
  }
  return out;
}

// B-20 (v1.1): an evidence excerpt that contains a markdown table ("|Segment|FY2025|…|-|-|") is shown as a small table.
// Returns [{type:'text', text}] | [{type:'table', rows:[[cell,...],...]}] blocks in order; separator rows are dropped.
export function excerptBlocks(text) {
  const lines = String(text || '').split(/\r?\n/);
  const blocks = [];
  let buf = [], table = [];
  const flushText = () => { const t = buf.join('\n').trim(); if (t) blocks.push({ type: 'text', text: t }); buf = []; };
  const flushTable = () => { if (table.length) blocks.push({ type: 'table', rows: table }); table = []; };
  for (const line of lines) {
    const s = line.trim();
    const isRow = /^\|.*\|$/.test(s) && s.split('|').length >= 4;
    if (isRow) {
      flushText();
      if (/^\|[\s:|-]+\|$/.test(s)) continue;                       // |---|:-:| separator
      table.push(s.slice(1, -1).split('|').map(c => c.trim()));
    } else {
      if (table.length) flushTable();
      buf.push(line);
    }
  }
  flushTable(); flushText();
  return blocks;
}
