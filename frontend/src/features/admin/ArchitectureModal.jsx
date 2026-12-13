import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  Activity, BarChart3, BookOpen, Bot, BrainCircuit, Building2, CheckCircle2, ChevronRight,
  CircleDollarSign, Clock3, Cpu, Database, FileSearch, FileText, Gauge, History, LogIn, LogOut,
  MessageSquarePlus, PanelRight, Paperclip, RefreshCw, Search, Send, ShieldAlert, ShieldCheck, Sparkles, Mic, MicOff, Headphones, VolumeX, Sun, Moon, Monitor,
  Table2, Trash2, TrendingUp, Upload, UserRound, Workflow, X, Zap, GitCompareArrows, FileDown, ClipboardCheck, Network, Calculator, Layers3
} from 'lucide-react';
import {
  Bar, BarChart, CartesianGrid, Cell, Line, LineChart, ResponsiveContainer, Tooltip,
  XAxis, YAxis
} from 'recharts';
import { getBoardCapabilities } from '../../services/api';


export function AgentRegistry() {
  const [caps,setCaps]=useState(null);
  useEffect(()=>{getBoardCapabilities().then(setCaps).catch(()=>setCaps({}))},[]);
  if(!caps?.agent_registry)return null;
  return <section className="admin-agents" aria-label="Agents and skills"><h3>{caps.agent_registry.length} agents · {caps.skills?.length||0} governed skills · Board engine {caps.engine}</h3>
    <div className="admin-table-wrap"><table className="admin-cost-table"><thead><tr><th>Agent</th><th>File</th><th>Tools</th><th>Skills</th><th>Model call</th><th>Wave</th></tr></thead>
    <tbody>{caps.agent_registry.map(a=><tr key={a.id}><td><strong>{a.name}</strong><br/><small>{a.role}</small></td><td><code>{a.file}</code></td><td>{a.tools.join(', ')||'—'}</td><td>{a.skills.join(', ')||'—'}</td><td>{a.model_call?'Yes':'No (fixed code)'}</td><td>{a.wave}</td></tr>)}</tbody></table></div>
    <p><small>Skills: {(caps.skills||[]).map(s=>s.id).join(' · ')}</small></p></section>;
}

export function ArchitectureModal({ onClose, health, mcpStatus, auth, operations, evalData, adminSummary, handoffs }) {
  const statusRows = [
    ['Authentication', health?.auth0_active ? 'Auth0 active' : auth?.isLocal ? 'Local development' : 'Auth0 pending', Boolean(health?.auth0_active || auth?.isLocal)],
    ['PostgreSQL', health?.database ? 'Connected' : 'Unavailable', Boolean(health?.database)],
    ['pgvector', health?.pgvector ? (health?.vector_rows ? `${health.vector_rows} vectors indexed` : 'Extension ready · no index yet') : 'Unavailable', Boolean(health?.pgvector)],
    ['LlamaParse', health?.llamaparse ? 'Agentic parser active' : health?.llamaparse_configured ? 'Configured · awaiting indexed report' : 'Not configured', Boolean(health?.llamaparse_configured)],
    ['Financial MCP', health?.mcp_fx_live ? 'Gateway + live FX' : health?.mcp_gateway ? 'Gateway online' : 'Offline', Boolean(health?.mcp_gateway)],
    ['Langfuse', health?.langfuse ? 'Linked' : 'Not configured', Boolean(health?.langfuse)],
    ['ElevenLabs Voice', health?.elevenlabs_tts ? 'STT + TTS ready' : health?.elevenlabs ? 'Configured · voice ID required' : 'Not configured', Boolean(health?.elevenlabs_tts)],
  ];
  const routeRows = Object.entries(operations?.routes || {});
  return <div className="modal-backdrop"><div className="quality-modal wide admin-console"><button className="modal-close" onClick={onClose}><X size={18}/></button><div className="quality-title"><Network size={22}/><div><span>ADMIN ONLY</span><h2>FinDoc Admin Console</h2><p>Operations, routing, evaluation, authentication and system linkage. Hidden from normal analyst users.</p></div></div><div className="ops-strip"><div><small>Queries</small><strong>{operations?.queries ?? 0}</strong></div><div><small>LLM tokens</small><strong>{Number(operations?.total_tokens||0).toLocaleString()}</strong></div><div><small>P95 latency</small><strong>{operations?.p95_latency_ms ?? 0} ms</strong></div><div><small>Open reviews</small><strong>{(handoffs||[]).filter(x=>x.status!=='resolved').length}</strong></div><div><small>Handoff threshold</small><strong>{adminSummary?.handoff_threshold ?? '—'}</strong></div></div>{operations?.cost&&<section className="admin-cost" aria-label="Model cost"><div className="ops-strip"><div><small>Model cost · today</small><strong>{(v=>v==null?'—':'₹'+Number(v).toLocaleString('en-IN',{maximumFractionDigits:2}))(operations.cost.today.inr)}</strong><span>{Number(operations.cost.today.tokens||0).toLocaleString()} tokens · ${operations.cost.today.usd}</span></div><div><small>Model cost · last {operations.cost.requests} answers</small><strong>{(v=>v==null?'—':'₹'+Number(v).toLocaleString('en-IN',{maximumFractionDigits:2}))(operations.cost.inr)}</strong><span>${operations.cost.usd} · {Number(operations.cost.tokens||0).toLocaleString()} tokens</span></div><div><small>Daily budget per user</small><strong>{operations.cost.daily_token_budget?Number(operations.cost.daily_token_budget).toLocaleString()+" tokens":"Off"}</strong><span>USD→INR {operations.cost.usd_inr??"unknown"}</span></div></div>{operations.cost.per_user?.length>0&&<table className="admin-cost-table"><caption>Cost per user (pseudonymous; no question text is stored)</caption><thead><tr><th>User</th><th>Answers</th><th>Tokens</th><th>Tokens today</th><th>Cost</th></tr></thead><tbody>{operations.cost.per_user.map(r=><tr key={r.user}><td>{r.user}</td><td>{r.requests}</td><td>{Number(r.tokens).toLocaleString()}</td><td>{Number(r.tokens_today).toLocaleString()}</td><td>{(v=>v==null?'—':'₹'+Number(v).toLocaleString('en-IN',{maximumFractionDigits:2}))(r.inr)} · ${r.usd}</td></tr>)}</tbody></table>}<small>{operations.cost.basis} Prices: ${operations.cost.prices_usd_per_1m.input} in / ${operations.cost.prices_usd_per_1m.output} out per 1M tokens.</small></section>}<div className="admin-console-grid"><section><h3>Routing distribution</h3>{routeRows.length?routeRows.map(([k,v])=><div className="admin-row" key={k}><span>{k}</span><strong>{v}</strong></div>):<p>No route telemetry yet.</p>}</section><section><h3>Evaluation</h3><div className="admin-row"><span>Routing</span><strong>{evalData?.routing?.value!=null?`${Math.round(evalData.routing.value*100)}%`:'—'}</strong></div><div className="admin-row"><span>Langfuse</span><strong>{health?.langfuse?'Linked':'Check'}</strong></div><div className="admin-row"><span>Auth0</span><strong>{health?.auth0_active?'Active':auth?.isLocal?'Local dev':'Check'}</strong></div></section></div><div className="research-summary-grid architecture-status-grid">{statusRows.map(([name,value,ok])=><div key={name}><small>{name}</small><strong>{value}</strong><span>{ok?'Linked':'Check required'}</span></div>)}</div><AgentRegistry/><div className="architecture-flow"><div>React + {health?.auth0_active ? 'Auth0 RBAC' : 'Auth layer'}</div><b>↓</b><div>FastAPI Orchestrator</div><b>↓</b><section><span>CHAT</span><span>RAG<br/><small>LlamaParse + BM25 + pgvector + RRF</small></span><span>SQL<br/><small>Read-only guarded NL2SQL</small></span><span>HYBRID</span><span>MCP<br/><small>FX · Gold · Markets · SEC · Macro · News</small></span></section><b>↓</b><div>Deterministic Calculator + Guardrails + Evidence Ledger</div><b>↓</b><div>Langfuse PM / Tracing / Evaluation</div><b>↓</b><div>Evidence Crew + Human Review + Exports</div></div></div></div>;
}



export default ArchitectureModal;
