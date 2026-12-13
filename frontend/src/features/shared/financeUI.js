import { Bot, Database, FileSearch, Workflow, Zap, UserRound, ShieldAlert } from 'lucide-react';
export const quickPrompts = [
  'What was the revenue growth from 2023 to 2024?',
  'Explain the key financial risks in the annual report.',
  'Why did profitability improve in 2024?',
  'Compare gross margin with the industry benchmark.',
  'What is the current USD/INR exchange rate?',
  'Summarize management outlook for FY2025.'
];

export const ingestionStages = [
  { id: 'uploaded', label: 'Document received securely' },
  { id: 'llamaparse', label: 'Reading document pages' },
  { id: 'extraction', label: 'Checking tables, charts and notes' },
  { id: 'chunking', label: 'Organizing financial evidence' },
  { id: 'persisting', label: 'Saving extracted evidence' },
  { id: 'vector', label: 'Making your report searchable' },
  { id: 'structured', label: 'Extracting financial metrics' },
  { id: 'quality', label: 'Checking data quality' },
  { id: 'complete', label: 'Report ready' },
];

export function ingestionStageIndex(stage) {
  const idx = ingestionStages.findIndex(x => x.id === stage);
  return idx < 0 ? 0 : idx;
}

export function formatMoney(v, unit = 'USD', sourceDisplay = null) {
  if (v == null) return '—';
  if (sourceDisplay) return sourceDisplay;
  const u = String(unit || '').toUpperCase();
  const n = Number(v);
  if (u === 'INR') {
    if (Math.abs(n) >= 1e7) return `₹${(n / 1e7).toLocaleString(undefined,{maximumFractionDigits:2})} Cr`;
    if (Math.abs(n) >= 1e5) return `₹${(n / 1e5).toLocaleString(undefined,{maximumFractionDigits:2})} Lakh`;
    return `₹${n.toLocaleString()}`;
  }
  const symbol = {USD:'$',EUR:'€',GBP:'£',JPY:'¥',SGD:'S$'}[u] || (u ? `${u} ` : '');
  if (Math.abs(n) >= 1e12) return `${symbol}${(n / 1e12).toFixed(2)}T`;
  if (Math.abs(n) >= 1e9) return `${symbol}${(n / 1e9).toFixed(2)}B`;
  if (Math.abs(n) >= 1e6) return `${symbol}${(n / 1e6).toFixed(1)}M`;
  return `${symbol}${n.toLocaleString()}`;
}

export function formatMetricValue(metric, value, unit, sourceDisplay = null) {
  if (value == null) return '—';
  const u = String(unit || '').toUpperCase();
  const name = String(metric || '');
  if (u === '%' || /Margin|Growth|Intensity|Conversion|\bROE\b|\bROA\b|Return on Sales/i.test(name)) return `${Number(value).toFixed(2).replace(/\.00$/, '')}%`;
  if (u === 'RATIO' || /Ratio|Debt \/ Equity|Net Debt \/ EBITDA|Asset Turnover|Equity Multiplier/i.test(name)) return `${Number(value).toFixed(2)}x`;
  if (u === 'COUNT') return Number(value).toLocaleString();
  return formatMoney(value, unit, sourceDisplay);
}

export function routeMeta(route) {
  const map = {
    CHAT: { label: 'Conversation', icon: Bot },
    ACTION: { label: 'Financial artifact', icon: Database },
    SQL: { label: 'SQL Verified', icon: Database },
    RAG: { label: 'Document RAG', icon: FileSearch },
    HYBRID: { label: 'Hybrid Intelligence', icon: Workflow },
    MCP: { label: 'External MCP', icon: Zap },
    HANDOFF: { label: 'Expert Review', icon: UserRound },
    GUARDRAIL: { label: 'Safety Guardrail', icon: ShieldAlert }
  };
  return map[route] || map.RAG;
}

