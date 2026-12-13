// Production builds must name the API (Vercel: VITE_API_BASE_URL = the Render URL); only the local dev
// server falls back to 127.0.0.1. A missing value in production uses the same origin, never localhost.
const API = String(import.meta.env.VITE_API_BASE_URL || (import.meta.env.DEV ? 'http://127.0.0.1:8000' : '')).replace(/\/+$/, '');
let tokenProvider = async () => null;

export function configureAuth(provider) {
  tokenProvider = provider || (async () => null);
}

async function headers(extra = {}) {
  const token = await tokenProvider().catch(() => null);
  return { ...(token ? { Authorization: `Bearer ${token}` } : {}), ...extra };
}

async function request(path, options = {}) {
  const response = await fetch(`${API}${path}`, { ...options, headers: await headers(options.headers || {}) });
  if (!response.ok) {
    let message = `Request failed (${response.status})`;
    try { const data = await response.json(); message = Array.isArray(data.detail) ? data.detail.map(item=>item.msg||'Invalid request').join('; ') : data.detail || message; } catch {}
    const error=new Error(message);error.status=response.status;throw error;
  }
  return response.json();
}

export const getHealth = () => request('/api/health');
export const getCapstoneStatus=()=>request('/api/capstone/status');
export const initializeCapstone=()=>request('/api/capstone/initialize',{method:'POST'});
export const queryCapstone=payload=>request('/api/capstone/query',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});
// Portfolio Review (release 9): the caller's own portfolios only.
export const listPortfolios=()=>request('/api/portfolio-review');
export const loadSamplePortfolios=()=>request('/api/portfolio-review/samples',{method:'POST'});
export const getPortfolioReview=id=>request(`/api/portfolio-review/${encodeURIComponent(id)}`);
export const uploadPortfolio=(file,name,riskCategory)=>{const body=new FormData();body.append('file',file);body.append('name',name||'My portfolio');body.append('risk_category',riskCategory||'Medium');return request('/api/portfolio-review/upload',{method:'POST',body});};
// Release 11: daily closes for answer charts (one cached request per listing).
export const getPriceHistory=(symbol,days=366)=>request(`/api/market/history?symbol=${encodeURIComponent(symbol)}&days=${days}`);
export const getFinancialSkills = () => request('/api/research/skills');
const analyticsRequest=(kind,payload)=>request(`/api/analytics/${kind}`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});
export const runPortfolioRisk=payload=>analyticsRequest('portfolio-risk',payload);
export const runStatementAnalysis=payload=>analyticsRequest('statements',payload);
export const getPublicFinancialResearch = (message, scopeMode = 'AUTO', researchProvider = 'auto') => request('/api/research/financial-intelligence', {
  method: 'POST', headers: {'Content-Type': 'application/json'},
  body: JSON.stringify({message, scope_mode: scopeMode, research_provider: researchProvider}),
});
export const getMe = () => request('/api/me');
export const getMcpStatus = () => request('/api/mcp/status');
export const getDashboard = (year = 2024, documentId = '') => request(`/api/dashboard?year=${year}${documentId ? `&document_id=${encodeURIComponent(documentId)}` : ''}`);
export const listDocuments = () => request('/api/documents');
export const deleteDocument = (id) => request(`/api/documents/${encodeURIComponent(id)}`, { method: 'DELETE' });
export const listConversations = () => request('/api/conversations');
export const getConversation = (id) => request(`/api/conversations/${id}`);
export const createConversation = () => request('/api/conversations', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({}) });
export const deleteConversation = (id) => request(`/api/conversations/${id}`, { method: 'DELETE' });
export const renameConversation = (id,title) => request(`/api/conversations/${id}`,{method:'PATCH',headers:{'Content-Type':'application/json'},body:JSON.stringify({title})});
export const getEvaluation = () => request('/api/evaluation/summary');

export async function startDocumentUpload(file) {
  const form = new FormData(); form.append('file', file);
  return request('/api/documents/upload', { method: 'POST', body: form });
}

// P3.3: a public PDF link is fetched server-side (SSRF-guarded) and ingested like an upload.
export const startDocumentFromUrl = url => request('/api/documents/from-url', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ url }) });

export const cancelIngestion = jobId => request(`/api/documents/ingestion/${encodeURIComponent(jobId)}/cancel`, { method: 'POST' });
export const getIngestionJob = jobId => request(`/api/documents/ingestion/${encodeURIComponent(jobId)}`);

export async function waitForIngestionJob(jobId, onProgress, options = {}) {
  const pollMs = options.pollMs || 900;
  const timeoutMs = options.timeoutMs || 20 * 60 * 1000;
  const started = Date.now();
  let transientFailures = 0;
  while (Date.now() - started < timeoutMs) {
    try {
      const job = await getIngestionJob(jobId);
      transientFailures = 0;
      onProgress?.(job);
      if (job.status === 'completed') return job;
      if (job.status === 'failed') throw new Error(job.error || job.message || 'Document ingestion failed');
    } catch (err) {
      // A brief backend/network interruption should not lose a long-running LlamaParse job.
      if (String(err?.message || '').includes('Document ingestion failed')) throw err;
      transientFailures += 1;
      if (transientFailures >= 8) throw err;
    }
    await new Promise(resolve => setTimeout(resolve, pollMs));
  }
  throw new Error('Ingestion is still running after 20 minutes. The backend job was not cancelled; refresh FinDoc to resume monitoring it.');
}

export async function streamQuery(payload, onEvent) {
  // A busy server (503 "busy": every chat slot taken on the small plan) is retried a few times with a
  // visible status instead of failing the question.
  let response;
  for (let attempt = 0; ; attempt += 1) {
    response = await fetch(`${API}/api/query/stream`, {
      method: 'POST',
      headers: await headers({ 'Content-Type': 'application/json' }),
      body: JSON.stringify(payload)
    });
    if (response.status !== 503 || attempt >= 3) break;
    let wait = 3;
    try { const data = await response.clone().json(); if (data.code !== 'busy') break; wait = Number(data.retry_after_s) || 3; } catch { break; }
    onEvent({ type: 'status', stage: 'queued', message: 'FinDoc is busy with other questions — retrying in a moment…' });
    await new Promise(resolve => setTimeout(resolve, wait * 1000));
  }
  if (!response.ok) {
    // 429 (per-user request budget) and other API errors carry a readable detail.
    let message = `Analysis failed (${response.status})`;
    try { const data = await response.json(); if (typeof data.detail === 'string') message = data.detail; } catch {}
    throw new Error(message);
  }
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';
  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const frames = buffer.split('\n\n'); buffer = frames.pop() || '';
    for (const frame of frames) {
      const line = frame.split('\n').find(x => x.startsWith('data: '));
      if (!line) continue;
      let event;
      try { event = JSON.parse(line.slice(6)); } catch { continue; }
      onEvent(event);
      if (event.type === 'error') throw new Error(event.message || 'Analysis failed');
    }
  }
}

export async function openDocument(documentId, pageNumber = null) {
  // Reserve the tab during the actual click: browsers can block a tab opened after await.
  const tab=window.open('about:blank','_blank');
  if(!tab)throw new Error('Allow pop-ups for FinDoc to open the source PDF.');
  tab.opener=null;
  tab.document.title='Opening source report';
  tab.document.body.textContent='Loading the authorized source report...';
  try {
    const response = await fetch(`${API}/api/documents/${encodeURIComponent(documentId)}/file`, { headers: await headers() });
    if (!response.ok) throw new Error(`Could not open source document (${response.status})`);
    const blob=await response.blob(),base=URL.createObjectURL(blob);
    tab.location.replace(base+(pageNumber?`#page=${Math.max(1,Number(pageNumber)||1)}`:''));
    setTimeout(()=>URL.revokeObjectURL(base),60000);
  }catch(e){tab.close();throw e}
}

export const getOperations = () => request('/api/operations');
export const getHandoffs = () => request('/api/handoffs');
export const updateHandoff = (id,status,note) => request(`/api/handoffs/${encodeURIComponent(id)}`, {method:'PATCH',headers:{'Content-Type':'application/json'},body:JSON.stringify(note===undefined?{status}:{status,note})});
export const getHandoffStatus = id => request(`/api/handoffs/${encodeURIComponent(id)}/status`);
export const compareDocuments = (left,right,includeAi=true) => request(`/api/compare?left_document_id=${encodeURIComponent(left)}&right_document_id=${encodeURIComponent(right)}&include_ai=${includeAi ? 'true' : 'false'}`);
export const getFxDashboard = (quote='INR') => request(`/api/market/fx-dashboard?quote=${encodeURIComponent(quote)}`);
export const getDocumentQuality = id => request(`/api/documents/${id}/quality`);
export async function downloadAnalysisReport(conversationId) { const response=await fetch(`${API}/api/conversations/${conversationId}/report.pdf`,{headers:await headers()}); if(!response.ok) throw new Error('Could not generate report'); const blob=await response.blob(); const url=URL.createObjectURL(blob); const a=document.createElement('a'); a.href=url; a.download=`FinDoc_${conversationId}.pdf`; a.click(); setTimeout(()=>URL.revokeObjectURL(url),30000); }

// P5.4: the Board v2 memo as a PDF (same memo as the screen).
export async function downloadBoardMemo(runId) { const response=await fetch(`${API}/api/board/runs/${encodeURIComponent(runId)}/memo.pdf`,{headers:await headers()}); if(!response.ok) throw new Error('Could not create the PDF'); const blob=await response.blob(); const url=URL.createObjectURL(blob); const a=document.createElement('a'); a.href=url; a.download=`FinDoc_Investment_Board_${runId.slice(0,8)}.pdf`; a.click(); setTimeout(()=>URL.revokeObjectURL(url),30000); }

export const getResearchWorkspace = id => request(`/api/research/${encodeURIComponent(id)}/workspace`);
export const getResearchStatements = id => request(`/api/research/${encodeURIComponent(id)}/statements`);
export const getResearchTrends = id => request(`/api/research/${encodeURIComponent(id)}/trends`);
export const getResearchRatios = id => request(`/api/research/${encodeURIComponent(id)}/ratios-cashflow`);
export const getWorkingCapital = id => request(`/api/research/${encodeURIComponent(id)}/working-capital`);
export const getEarningsQuality = id => request(`/api/research/${encodeURIComponent(id)}/earnings-quality`);
export const getRedFlags = id => request(`/api/research/${encodeURIComponent(id)}/red-flags`);
export const getAuditorIntelligence = id => request(`/api/research/${encodeURIComponent(id)}/auditor`);
export const getGuidance = id => request(`/api/research/${encodeURIComponent(id)}/guidance`);
export const getGeography = id => request(`/api/research/${encodeURIComponent(id)}/geography`);
export const getDebtLiquidity = id => request(`/api/research/${encodeURIComponent(id)}/debt-liquidity`);
export const getEvidenceGraph = id => request(`/api/research/${encodeURIComponent(id)}/evidence-graph`);
export const getSuggestedQuestions = id => request(`/api/research/${encodeURIComponent(id)}/questions`);
export const getChangeDetection = (left,right) => request(`/api/research/change-detection?left_document_id=${encodeURIComponent(left)}&right_document_id=${encodeURIComponent(right)}`);
export const getDocumentConsistency = (left,right) => request(`/api/research/consistency?left_document_id=${encodeURIComponent(left)}&right_document_id=${encodeURIComponent(right)}`);
export const getContradictions = ids => request(`/api/research/contradictions?document_ids=${encodeURIComponent(ids.join(','))}`);
export const getMultiCompare = ids => request(`/api/research/multi-compare?document_ids=${encodeURIComponent(ids.join(','))}`);
export const askTable = payload => request('/api/research/ask-table',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});
export const generateBrief = payload => request('/api/research/brief',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});
export const getWatchlist = () => request('/api/watchlist');
export const addWatchlist = (document_id,notes='') => request('/api/watchlist',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({document_id,notes})});
export const removeWatchlist = id => request(`/api/watchlist/${encodeURIComponent(id)}`,{method:'DELETE'});


export async function downloadResearchBrief(documentId, briefType='CFO', format='pdf') {
  const response = await fetch(`${API}/api/research/${encodeURIComponent(documentId)}/brief-export?brief_type=${encodeURIComponent(briefType)}&format=${encodeURIComponent(format)}`, {headers: await headers()});
  if (!response.ok) throw new Error(`Could not export ${briefType} brief (${response.status})`);
  const blob = await response.blob();
  const disposition = response.headers.get('content-disposition') || '';
  const match = disposition.match(/filename="?([^";]+)"?/i);
  const filename = match?.[1] || `FinDoc_${briefType}_Brief.${format}`;
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a'); a.href=url; a.download=filename; a.click();
  setTimeout(()=>URL.revokeObjectURL(url),30000);
}

export const getMarketTicker = () => request('/api/market/ticker');
export const getAdminSummary = () => request('/api/admin/summary');


// Fin voice / ElevenLabs. Secrets never enter the browser: FastAPI issues only
// temporary transcription credentials or returns synthesized audio.
export const getVoiceStatus = (probe=false) => request(`/api/voice/status?probe=${probe ? 'true' : 'false'}`);
export const getScribeToken = () => request('/api/voice/scribe-token', {method:'POST'});
export const getVoiceSession = () => request('/api/voice/session', {method:'POST'});
export async function synthesizeSpeech(text) {
  const response = await fetch(`${API}/api/voice/speak`, {
    method: 'POST',
    headers: await headers({'Content-Type':'application/json'}),
    body: JSON.stringify({text})
  });
  if (!response.ok) {
    let message = `Voice synthesis failed (${response.status})`;
    try { const data = await response.json(); message = Array.isArray(data.detail) ? data.detail.map(item=>item.msg||'Invalid request').join('; ') : data.detail || message; } catch {}
    throw new Error(message);
  }
  return response.blob();
}

// Fin v6.5 typed, server-owned workspace artifacts. Auth and tenancy are checked by FastAPI.
export const getFinArtifacts = (pinned=false, conversationId='') => request(`/api/fin/artifacts?pinned=${pinned}${conversationId ? `&conversation_id=${encodeURIComponent(conversationId)}` : ''}`);
export const performFinAction = payload => request('/api/fin/actions',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});

export const retryIngestion = jobId => request(`/api/documents/ingestion/${encodeURIComponent(jobId)}/retry`,{method:'POST'});

// Investment Board shares the existing Auth0 token provider and API boundary.
export const getBoardCapabilities = () => request('/api/board/capabilities');
export const getBoardRuns = () => request('/api/board/runs');
export const getBoardRun = id => request(`/api/board/runs/${encodeURIComponent(id)}`);
export const classifyBoardIntent = payload => request('/api/board/intent',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});
export const startBoardRun = payload => request('/api/board/runs',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});
export const boardAction = (id,action) => request(`/api/board/runs/${encodeURIComponent(id)}/${action}`,{method:'POST'});

export const deleteBoardRun = id => request(`/api/board/runs/${encodeURIComponent(id)}`,{method:'DELETE'});

export const getIndianUniverse = () => request('/api/board/universe');
export const discoverIndianStocks = payload => request('/api/board/discover',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});
export const previewIndianMarket = payload => request('/api/board/market-preview',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});

export const getPublicBoardReports = () => request('/api/board/public-reports');
export const previewBoardFundamentals = preferences => request('/api/board/fundamentals-preview', {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(preferences)});

export const deleteInactiveBoardRuns = () => request('/api/board/runs',{method:'DELETE',headers:{'Content-Type':'application/json'},body:JSON.stringify({confirm:true})});

export const checkBoardEvidence = payload => request('/api/board/evidence-check', {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});

// MASTER RUN 2 pages: Markets today (cached), Compare companies and Portfolio check-up (background jobs the page polls).
const jsonPost = (path, payload) => request(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) });
export const getMarketsToday = () => request('/api/markets/today');
export const startCompareCompanies = (a, b) => jsonPost('/api/compare/companies', { a, b });
export const startPortfolioCheckup = (holdings, risk, extraInr = null) => jsonPost('/api/portfolio/checkup', { holdings, risk, extra_inr: extraInr });
export const getPageJob = id => request(`/api/pages/jobs/${encodeURIComponent(id)}`);
export const stopPageJob = id => request(`/api/pages/jobs/${encodeURIComponent(id)}/stop`, { method: 'POST' });
export const getPortfolioSample = (name = null) => request(`/api/portfolio/checkup/sample${name ? `?name=${encodeURIComponent(name)}` : ''}`);
export const savePortfolioCheckup = (name, risk, holdings) => jsonPost('/api/portfolio/checkup/save', { name, risk, holdings });
export const parseHoldingsFile = file => { const body = new FormData(); body.append('file', file); return request('/api/portfolio/checkup/parse', { method: 'POST', body }); };
export async function downloadPortfolioTemplate() {
  const response = await fetch(`${API}/api/portfolio/checkup/template.csv`, { headers: await headers() });
  if (!response.ok) throw new Error('Could not download the template');
  const url = URL.createObjectURL(await response.blob());
  const a = document.createElement('a'); a.href = url; a.download = 'findoc-portfolio-template.csv'; a.click();
  setTimeout(() => URL.revokeObjectURL(url), 30000);
}
// MASTER RUN 3 task 2: history for Portfolio check-up and Compare companies (owner-only).
export const listPageHistory = page => request(`/api/history/${encodeURIComponent(page)}`);
export const getPageHistoryItem = id => request(`/api/history/item/${encodeURIComponent(id)}`);
export const namePageHistoryItem = (id, name) => request(`/api/history/item/${encodeURIComponent(id)}`, { method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ name }) });
export const deletePageHistoryItem = id => request(`/api/history/item/${encodeURIComponent(id)}`, { method: 'DELETE' });
export const deleteSavedPortfolio = name => request(`/api/history/portfolio?name=${encodeURIComponent(name)}`, { method: 'DELETE' });
export const startPortfolioCheckupNamed = (holdings, risk, extraInr = null, name = null) => request('/api/portfolio/checkup', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ holdings, risk, extra_inr: extraInr, name }) });

// MASTER RUN 4, v1 history panel: one paged list per page (ask | board | portfolio | compare); own rows only.
export const listHistoryV1=(source,{limit=20,cursor=null,q=''}={})=>request(`/api/v1/history/${source}?limit=${limit}${cursor?`&cursor=${encodeURIComponent(cursor)}`:''}${q?`&q=${encodeURIComponent(q)}`:''}`);
export const updateHistoryV1=(source,id,patch)=>request(`/api/v1/history/${source}/${encodeURIComponent(id)}`,{method:'PATCH',headers:{'Content-Type':'application/json'},body:JSON.stringify(patch)});
export const deleteHistoryV1=(source,id)=>request(`/api/v1/history/${source}/${encodeURIComponent(id)}`,{method:'DELETE'});
export async function downloadHistoryPdfV1(source,id,title='FinDoc'){const response=await fetch(`${API}/api/v1/history/${source}/${encodeURIComponent(id)}/pdf`,{headers:await headers()});if(!response.ok)throw new Error('Could not create the PDF');const url=URL.createObjectURL(await response.blob());const a=document.createElement('a');a.href=url;a.download=`${String(title).replace(/[^\w\- ]+/g,'').slice(0,60)||'FinDoc'}.pdf`;a.click();setTimeout(()=>URL.revokeObjectURL(url),30000);}
// MASTER RUN 4, Admin console: the SLO scorecard (only source of SLO numbers) and its PDF; the heavy-job queue state.
export const getAdminSlo=()=>request('/api/admin/slo');
// B-22: follow-up questions about a Compare / Portfolio result (the server loads the user's own result).
export const askAboutResult=payload=>request('/api/pages/ask',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});
export const getAdminCheckpoints=()=>request('/api/admin/checkpoints');
export const previewSloTargets=targets=>request('/api/admin/slo/preview',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(targets)});
export const getAdminProviderHealth=()=>request('/api/admin/provider-health');
export const getUserMemory=()=>request('/api/me/memory');
export const deleteUserMemory=id=>request(`/api/me/memory/${encodeURIComponent(id)}`,{method:'DELETE'});
export const clearUserMemory=()=>request('/api/me/memory',{method:'DELETE'});
export async function downloadAdminSloPdf(){const response=await fetch(`${API}/api/admin/slo.pdf`,{headers:await headers()});if(!response.ok)throw new Error('Could not create the PDF');const url=URL.createObjectURL(await response.blob());const a=document.createElement('a');a.href=url;a.download='FinDoc_SLO_scorecard.pdf';a.click();setTimeout(()=>URL.revokeObjectURL(url),30000);}
export const getQueueState=()=>request('/api/queue');
// MASTER RUN 4, 3.1: charts pinned to a report's dashboard (own pins only).
// MASTER RUN 4, 3.2: key numbers found / not in the document / chosen by the user, and questions from its tables.
export const getKeyNumbers=documentId=>request(`/api/documents/${encodeURIComponent(documentId)}/key-numbers`);
export const saveMetricChoices=metrics=>request('/api/key-numbers/choices',{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({metrics})});
export const listPinnedCharts=documentId=>request(`/api/documents/${encodeURIComponent(documentId)}/charts`);
export const getDocumentMetrics=documentId=>request(`/api/documents/${encodeURIComponent(documentId)}/metrics`);
export const pinChart=(documentId,spec)=>request(`/api/documents/${encodeURIComponent(documentId)}/charts`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({spec})});
export const unpinChart=(documentId,id)=>request(`/api/documents/${encodeURIComponent(documentId)}/charts/${id}`,{method:'DELETE'});
