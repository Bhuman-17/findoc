import useApiAuth from './useApiAuth';
import {visiblePoll} from '../services/visiblePoll.mjs';
import FinancialEvidenceChoice from '../features/investment/FinancialEvidenceChoice';
import PublicSkillPanel from '../features/research/PublicSkillPanel.jsx';
import PortfolioReview from '../features/portfolio/PortfolioReview.jsx';
import MarketsToday from '../features/pages/MarketsToday.jsx';
import CompareCompanies from '../features/pages/CompareCompanies.jsx';
import PortfolioCheckup from '../features/pages/PortfolioCheckup.jsx';
import { FEATURES, NAV, REPORT_EXAMPLES, docName, reportQuestion } from '../features/pages/pageData.mjs';
import { roleInfo } from './roleInfo.mjs';
import { initial } from '../features/chat/designV2.mjs';
import { docMeta } from '../features/upload/uploadSteps.mjs';
import AddDocumentDialog from '../features/upload/AddDocumentDialog.jsx';
import PolicySummaryCard from '../features/documents/PolicySummaryCard.jsx';
import { BrandMark, Wordmark } from './BrandMark';
import { AskHome, ComposerTools, HeaderActions, MobileHeader, MobileMore, MobileSheet, MobileTabBar, useChartExpand } from './MobileChrome';
import { STARTERS, greetingLine } from './welcome.mjs';
import PublicNewsPanel from '../features/research/PublicNewsPanel';
import HistoryPanel from '../features/v1/HistoryPanel.jsx';
import ReportsPage from '../features/v1/ReportsPage.jsx';
import AdminConsole from '../features/v1/AdminConsole.jsx';
import { SplitLayout, StageProgress } from '../features/v1/V1Parts.jsx';
import WorkspaceNavigation from './WorkspaceNavigation';
import InvestmentBoardWorkspace from '../features/investment/InvestmentBoardWorkspace';
import useInvestmentBoard from '../features/investment/useInvestmentBoard';
import createChatSubmission from '../features/chat/createChatSubmission';
import useChatScroll from '../features/chat/useChatScroll';
import { useCallback, useEffect, useMemo, useRef, useState, lazy, Suspense } from 'react';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import {
  Activity, BarChart3, BookOpen, Bot, BrainCircuit, Building2, CheckCircle2, ChevronRight,
  CircleDollarSign, Clock3, Cpu, Database, FileSearch, FileText, Gauge, History, LogIn, LogOut,
  MessageSquarePlus, PanelRight, Paperclip, RefreshCw, Search, Send, ShieldAlert, ShieldCheck, Sparkles, Mic, MicOff, Headphones, VolumeX, Sun, Moon, Monitor,
  Table2, Trash2, TrendingUp, Upload, UserRound, Workflow, X, Zap, GitCompareArrows, FileDown, ClipboardCheck, Network, Calculator, Layers3, MoreHorizontal
} from 'lucide-react';
import {
  Bar, BarChart, CartesianGrid, Cell, Line, LineChart, ResponsiveContainer, Tooltip,
  XAxis, YAxis
} from 'recharts';

import {
  createConversation, deleteConversation, deleteDocument, getConversation, getDashboard,
  getEvaluation, getHealth, getMe, getMcpStatus, listConversations, listDocuments, openDocument, streamQuery, startDocumentUpload, getIngestionJob, waitForIngestionJob, getOperations, getHandoffs, updateHandoff, getHandoffStatus, compareDocuments, downloadAnalysisReport, getFxDashboard,
  getFinArtifacts, performFinAction, retryIngestion, getResearchWorkspace, getResearchStatements, getResearchTrends, getResearchRatios, getWorkingCapital, getEarningsQuality, getRedFlags, getAuditorIntelligence, getGuidance, getGeography, getDebtLiquidity, getEvidenceGraph, getSuggestedQuestions, getChangeDetection, getDocumentConsistency, getMultiCompare, getContradictions, askTable, generateBrief, getWatchlist, addWatchlist, removeWatchlist, downloadResearchBrief, getMarketTicker, getAdminSummary, getVoiceStatus
} from '../services/api';
import FinDock from '../fin/FinDock';
import { useFin } from '../fin/FinProvider';
import { quickPrompts, ingestionStages, ingestionStageIndex, formatMoney, formatMetricValue } from '../features/shared/financeUI';
import LoginScreen from './LoginScreen';
import { SourceCard, EvidenceCard, AuditPanel, RichAnswer, Message } from '../features/chat/ChatComponents';
import UserMemoryPanel from '../features/chat/UserMemoryPanel';
import { QualityLab, ReviewCenter, ReviewStatusBox } from '../features/admin/AdminPanels';
import ComparisonLab from '../features/compare/ComparisonLab';
import { ResearchWorkspace } from '../features/research/ResearchWorkspace';
import { PortfolioWorkspace } from '../features/portfolio/PortfolioWorkspace';
import ArchitectureModal from '../features/admin/ArchitectureModal';
import MarketRibbon from '../features/market/MarketRibbon';

import FinArtifact from '../fin/FinArtifact';
import {resultOutcome} from '../fin/finState';
import {createDashboardLoader,dashboardSourceKey,dashboardForSource} from '../features/shared/dashboardSource';
import { moodForStage, moodForResult } from '../mascot/finMood';

import LatestFinancialSummary from '../features/research/LatestFinancialSummary';
const FinancialAnalytics = lazy(()=>import('../features/research/FinancialAnalytics'));

export default function App({ auth }) {
  useApiAuth(auth);
  const [health, setHealth] = useState(null);
  const [profile, setProfile] = useState(null);
  const [mcpStatus, setMcpStatus] = useState(null);
  const [marketTicker, setMarketTicker] = useState(null);
  const [adminSummary, setAdminSummary] = useState(null);
  const { finMood, beginFinOperation, updateFinOperation, finishFinOperation, voiceMode, setVoiceMode, voiceAvailable, setVoiceAvailable,
    voiceStatusText, setVoiceStatusText, finMinimized, setFinMinimized, selectedFinMetric,
    setSelectedFinMetric, voice, sendRef, setInputRef, voiceSubmitTimer, talkModeRef,
    publishContext, workspaceContext } = useFin();
  // Phones open in the light design (mobile v2) unless the user chose a theme; desktop default stays dark.
  const [themePreference, setThemePreference] = useState(() => window.localStorage.getItem('findoc.theme') || (window.matchMedia?.('(max-width: 767px)').matches ? 'light' : 'dark'));
  const [showQuickAsk,setShowQuickAsk]=useState(false);
  const [dashboardSnapshot, setDashboardSnapshot] = useState(null);
  const [documents, setDocuments] = useState([]);
  const [conversations, setConversations] = useState([]);
  const [conversationId, setConversationId] = useState(null);
  const [messages, setMessages] = useState([]);
  const [finArtifacts, setFinArtifacts] = useState([]);
  const [input, setInput] = useState('');
  const [loading, setLoading] = useState(false);
  const [statusText, setStatusText] = useState('');
  const [stageLog, setStageLog] = useState([]);
  const stageRun = useRef(false);
  const [inspect, setInspect] = useState(null);
  // Evidence panel opens on demand (release 10), so the chat gets the full width by default.
  const [inspectorOpen, setInspectorOpen] = useState(false);
  const [tab, setTab] = useState('sources');
  const [year, setYear] = useState(2024);
  const [showUpload, setShowUpload] = useState(false);
  const [showQuality, setShowQuality] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [lastUpload, setLastUpload] = useState(null);
  const [uploadJob, setUploadJob] = useState(null);
  const [uploadError, setUploadError] = useState('');
  const [uploadStartedAt, setUploadStartedAt] = useState(null);
  const [evalData, setEvalData] = useState(null);
  const [selectedDocumentId, setSelectedDocumentId] = useState('');
  const [routeMode, setRouteMode] = useState('AUTO');
  const [showReviews, setShowReviews] = useState(false);
  const [showCompare, setShowCompare] = useState(false);
  const [showArchitecture, setShowArchitecture] = useState(false);
  const [profileMenu, setProfileMenu] = useState(false);
  const [addDoc, setAddDoc] = useState(null);
  const [comparePrefill, setComparePrefill] = useState(null);
  const [boardSeed, setBoardSeed] = useState(null);           // My reports → Send to Investment Board
  const [reportAsk, setReportAsk] = useState(null);           // My reports → Ask: { documentId, from } (messages shown inline)   // My reports → "Compare them" (two document ids)
  const [sampleData, setSampleData] = useState(false);   // My reports: demo company only on request   // null = closed; { files, attach } = open
  const openReportChat = (id) => { setAddDoc(null); newConversation(); setSelectedDocumentId(id); setQuestionScope('AUTO'); setWorkspaceView('assistant'); };
  // The account menu closes on any click outside it, on Escape, and when the view changes.
  useEffect(() => {
    if (!profileMenu) return undefined;
    const outside = e => { if (!e.target.closest?.('.profile-menu-wrap')) setProfileMenu(false); };
    const escape = e => { if (e.key === 'Escape') setProfileMenu(false); };
    document.addEventListener('mousedown', outside);
    document.addEventListener('keydown', escape);
    return () => { document.removeEventListener('mousedown', outside); document.removeEventListener('keydown', escape); };
  }, [profileMenu]);
  const [handoffs, setHandoffs] = useState([]);
  const [operations, setOperations] = useState(null);
  const [comparison, setComparison] = useState(null);
  const [comparisonLoading, setComparisonLoading] = useState(false);
  const [fxBoard, setFxBoard] = useState(null);
  const [deleteTarget, setDeleteTarget] = useState(null);
  const [deletingDocument, setDeletingDocument] = useState(false);
  const [deleteError, setDeleteError] = useState('');
  const [workspaceView, setWorkspaceViewState] = useState('assistant');
  const [analyticsMounted, setAnalyticsMounted] = useState(false);
  const setWorkspaceView = useCallback(view=>{setWorkspaceViewState(view);if(['research','compare','portfolio'].includes(view)&&FEATURES.legacyPortfolioTools)setAnalyticsMounted(true);},[]);
  const [latestAnalytics, setLatestAnalytics] = useState(null);
  const [conversationLoading, setConversationLoading] = useState(false);
  const [conversationLoadError, setConversationLoadError] = useState('');
  const [mobileNavigation, setMobileNavigation] = useState(false);
  const [mobileEvidence, setMobileEvidence] = useState(false);
  const [questionScope, setQuestionScope] = useState(() => window.localStorage.getItem('findoc.sourceMode') || 'AUTO');
  useEffect(() => { window.localStorage.setItem('findoc.sourceMode',questionScope); },[questionScope]);
  // Escape closes the ingest dialog like its Close button (ingestion keeps running in the background).
  useEffect(() => {
    if (!showUpload) return undefined;
    const onKey = event => { if (event.key === 'Escape') setShowUpload(false); };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [showUpload]);
  const [compareLeftId, setCompareLeftId] = useState('');
  const [compareRightId, setCompareRightId] = useState('');
  const [researchModule, setResearchModule] = useState('workspace');
  const [researchData, setResearchData] = useState(null);
  const [researchLoading, setResearchLoading] = useState(false);
  const [researchBrief, setResearchBrief] = useState(null);
  const [tableQuestion, setTableQuestion] = useState('');
  const [tableAnswer, setTableAnswer] = useState(null);
  const [watchlist, setWatchlist] = useState([]);
  const [multiSelected, setMultiSelected] = useState([]);
  const [multiData, setMultiData] = useState(null);
  const [changeLeft, setChangeLeft] = useState('');
  const [changeRight, setChangeRight] = useState('');
  const [changeData, setChangeData] = useState(null);
  const [consistencyData, setConsistencyData] = useState(null);
  const [platformLoading, setPlatformLoading] = useState(false);
  const fileRef = useRef(null);
  const refreshInFlight = useRef(false);

  const dashboardSource={account:auth.isAuthenticated?(auth.user?.sub || profile?.sub || 'authenticated'):'anonymous',documentId:selectedDocumentId,year};
  const dashboardKey=dashboardSourceKey(dashboardSource);
  const dashboardSourceRef=useRef(dashboardSource);
  dashboardSourceRef.current=dashboardSource;
  const dashboard=dashboardForSource(dashboardSnapshot,dashboardSource);
  const dashboardLoader=useMemo(()=>createDashboardLoader(
    source=>getDashboard(source.year,source.documentId),setDashboardSnapshot,
    key=>key===dashboardSourceKey(dashboardSourceRef.current)),[]);
  const dashboardAuthenticated=auth.isAuthenticated && profile?.sub && (!auth.user?.sub || auth.user.sub===profile.sub);
  const board=useInvestmentBoard(dashboardAuthenticated?profile.sub:null);
  useEffect(() => {
    if (!loading) { stageRun.current = false; return; }
    if (!stageRun.current) { stageRun.current = true; setStageLog(statusText ? [statusText] : []); return; }
    if (statusText) setStageLog(l => (l.includes(statusText) ? l : [...l, statusText]));
  }, [loading, statusText]);
  const chatScroll = useChatScroll({messages, progress:statusText, contextKey:conversationId, visible:workspaceView==='assistant', pending:board.pendingEvidence});
  const quickChatScroll = useChatScroll({messages, progress:statusText, contextKey:conversationId, visible:showQuickAsk, pending:board.pendingEvidence});
  useEffect(()=>{
    if(board.pendingEvidence&&!['assistant','board'].includes(workspaceView)){
      setWorkspaceView('assistant');setShowQuickAsk(false);
    }
  },[board.pendingEvidence?.request.objective]);

  useEffect(()=>{
    const r=board.run;
    if(!r?.summary||!['completed','limited','needs_review','failed'].includes(r.status))return;
    const summary=r.summary;
    const estimates=(summary.estimates||[]).map(s=>`${s.name}: historical illustration ${s.return_pct.toFixed(2)}% over ${s.horizon_months} months${s.end_value_inr!=null?`; estimated end value INR ${s.end_value_inr.toLocaleString(undefined,{maximumFractionDigits:2})}`:''}.`);
    const content=[summary.question,summary.answer,summary.evidence_note,...estimates,summary.estimate_note,summary.next_step].filter(Boolean).join('\n\n');
    setMessages(rows=>rows.map(m=>m.payload?.board_run===r.run_id?{...m,content}:m));
  },[board.run]);

  const evidenceStarted=r=>{setConversationId(r.request.conversation_id);setMessages(rows=>[...rows,{role:'assistant',content:'Investment Board started with your original company, amount, period and holdings. Its checked summary and sources will appear here.',payload:{route:'CHAT',board_run:r.run_id}}]);setShowQuickAsk(false);setWorkspaceView('board');refresh().catch(()=>{});};
  // Compare / Portfolio hand-offs: the text goes through the chat's Board intent check and starts a Board v2 run.
  const toBoard=text=>{if(!text)return;setWorkspaceView('assistant');send(text,{forceBoard:true});};
  const openBoard=id=>{setShowQuickAsk(false);setWorkspaceView('board');board.open(id).catch(e=>board.setError(e.message));};
  const loadDashboard=useCallback(()=>dashboardAuthenticated?dashboardLoader(dashboardSourceRef.current):Promise.resolve(null),[dashboardAuthenticated,dashboardLoader]);
  useEffect(()=>{loadDashboard().catch(()=>{});},[dashboardKey,loadDashboard]);

  // Voice and mood are owned by the persistent FinProvider, not page state.
  setInputRef.current = setInput;

  // Structured, versioned context fabric: references, not copies of entire PDFs.
  const finContext = useMemo(() => ({
    version: 1, updatedAt: Date.now(), page: workspaceView,
    focus: { documentId: selectedDocumentId || null, fiscalYear: year, company: dashboard?.company || null },
    workspace: { documents: documents.map(d => ({ id: d.document_id, company: d.company_name, filename: d.filename })) },
    selection: { financialCalculation: latestAnalytics ? {skills:latestAnalytics.financial_report.skill_results.map(s=>({id:s.skill_id,calculationId:s.calculation_id,traceId:s.trace_id})),conclusion:latestAnalytics.financial_report.conclusion} : null, comparison: [compareLeftId, compareRightId].filter(Boolean), researchModule, ...(selectedFinMetric || {}) },
    sourceMode: questionScope === 'CURRENT' ? 'selected_only' : 'smart',
    conversationId, task: loading ? 'answering' : uploading ? 'ingesting' : 'idle',
  }), [workspaceView, selectedDocumentId, year, dashboard?.company, documents, compareLeftId, compareRightId, researchModule, questionScope, conversationId, loading, uploading, selectedFinMetric, latestAnalytics]);
  useEffect(() => { publishContext(finContext); }, [finContext, publishContext]);
  const reloadFinArtifacts = useCallback(async () => {
    try { const result=await getFinArtifacts(); setFinArtifacts(result.artifacts||[]); }
    catch { /* Backend unavailable: historical widgets remain in conversations */ }
  },[]);
  // Wait for the authenticated profile: this effect used to run before configureAuth,
  // issuing an unauthenticated artifact request once and losing saved charts on refresh.
  useEffect(() => {
    setFinArtifacts([]);
    if (auth.isAuthenticated && profile?.sub && (!auth.user?.sub || profile.sub === auth.user.sub)) reloadFinArtifacts();
  },[auth.isAuthenticated, auth.user?.sub, profile?.sub, reloadFinArtifacts]);
  const pinFinArtifact = async artifact => {
    try {
      await performFinAction({action_type:artifact.pinned?'unpin_dashboard_widget':'pin_dashboard_widget',artifact_id:artifact.artifactId});
      await reloadFinArtifacts();
      setMessages(prev=>prev.map(m=>m.payload?.artifact?.artifactId===artifact.artifactId
        ? {...m,payload:{...m.payload,artifact:{...m.payload.artifact,pinned:!artifact.pinned}}}:m));
    } catch(e) { alert(e.message); }
  };
  const deleteFinArtifact = async artifact => {
    try { await performFinAction({action_type:'delete_widget',artifact_id:artifact.artifactId}); await reloadFinArtifacts(); }
    catch(e){ alert(e.message); }
  };
  // Ingestion monitoring survives navigation and restores its actual job stage.
  const ingestionOperation=useRef(null);
  useEffect(()=>{
    if(uploading) {
      if(!ingestionOperation.current) ingestionOperation.current=beginFinOperation('ingestion','reading');
      const stage=uploadJob?.stage==='complete'?'verifying':uploadJob?.stage || 'reading';
      updateFinOperation('ingestion',ingestionOperation.current,stage,uploadJob?.message || 'Processing the document');
    } else if(ingestionOperation.current || lastUpload || uploadError) {
      const id=ingestionOperation.current || beginFinOperation('ingestion','reading');
      const notes=lastUpload?.ingestion_warnings?.length;
      finishFinOperation('ingestion',id,uploadError?{mood:'error',label:'Ingestion failed',caption:'Open the upload panel to retry.'}:notes?{mood:'cautious',label:'Ready with quality notes',caption:'Review the document quality notes.'}:{mood:'happy',label:'Report ready',caption:'Document processing completed.'});
      ingestionOperation.current=null;
    }
  },[uploading,uploadJob?.stage,uploadJob?.message,lastUpload,uploadError,beginFinOperation,updateFinOperation,finishFinOperation]);

  const active = auth.isAuthenticated;
  // Boot animation (index.html): a signed-in user opening a new tab skips it; LoginScreen clears the marker.
  useEffect(() => { if (active) { try { window.localStorage.setItem('findoc.signedIn', '1'); } catch { /* storage blocked */ } } }, [active]);
  useEffect(()=>{if(active){const id=beginFinOperation('greeting','greeting');finishFinOperation('greeting',id,{mood:'greeting',label:'Welcome back',caption:'Ready when you are.'},{settleMs:3500});}},[active,beginFinOperation,finishFinOperation]);
  const permissions = new Set(profile?.permissions || []);
  const isAdmin = Boolean(profile?.is_admin || String(profile?.role || '').toLowerCase() === 'admin');
  const isReviewer = isAdmin || permissions.has('review:write') || String(profile?.role || '').toLowerCase() === 'reviewer';
  useEffect(() => { if (['research', 'admin'].includes(workspaceView) && profile && !isAdmin) setWorkspaceView(workspaceView === 'admin' ? 'assistant' : 'dashboard'); }, [workspaceView, profile, isAdmin]);

  useEffect(() => {
    talkModeRef.current = voiceMode;
    window.localStorage.setItem('findoc.theme', themePreference);
    const media = window.matchMedia?.('(prefers-color-scheme: dark)');
    const apply = () => {
      const resolved = themePreference === 'system' ? (media?.matches ? 'dark' : 'light') : themePreference;
      document.documentElement.dataset.theme = resolved;
      document.documentElement.dataset.themePreference = themePreference;
    };
    apply();
    media?.addEventListener?.('change', apply);
    return () => media?.removeEventListener?.('change', apply);
  }, [themePreference, voiceMode]);

  useEffect(() => {
    if (!active || (!auth.isLocal && !profile?.sub)) { setVoiceAvailable(false); setVoiceStatusText('Sign in to use voice'); return undefined; }
    let alive = true;
    const check = () => getVoiceStatus(false).then(x => {
      if (!alive) return;
      const canListen = Boolean(x?.stt_configured ?? x?.configured);
      setVoiceAvailable(canListen);
      setVoiceStatusText(canListen ? 'Voice ready' : 'Configure ElevenLabs in server settings');
    }).catch(() => {
      if (alive) { setVoiceAvailable(false); setVoiceStatusText('Backend starting or unavailable; retrying automatically'); }
      throw new Error('Voice status unavailable');
    });
    if(!voiceMode){check().catch(()=>{});return()=>{alive=false;};}
    const stop=visiblePoll(check,{interval:15000});
    return()=>{alive=false;stop();};
  }, [active,auth.isLocal,profile?.sub,voiceMode]);

  useEffect(() => {
    if (!voiceMode || loading || voice.isSpeaking || voice.isListening || !voiceAvailable) return undefined;
    const timer = setTimeout(() => voice.startListening().catch(()=>{}), 550);
    return () => clearTimeout(timer);
  }, [voiceMode, loading, voice.isSpeaking, voice.isListening, voiceAvailable]);

  useEffect(() => () => clearTimeout(voiceSubmitTimer.current), []);

  const cycleTheme = () => setThemePreference(current => current === 'system' ? 'dark' : current === 'dark' ? 'light' : 'system');
  const ThemeIcon = themePreference === 'dark' ? Moon : themePreference === 'light' ? Sun : Monitor;

  const refresh = useCallback(async () => {
    if (!active || refreshInFlight.current) return;
    refreshInFlight.current = true;
    try {
      // Avoid a startup request stampede.  The previous build launched 11 DB-backed
      // requests at once (twice under React StrictMode), which exhausted SQLAlchemy's
      // connection pool and made otherwise healthy integrations look disconnected.
      const core = await Promise.allSettled([getHealth(), getMe(), getMcpStatus()]);
      if (core[0].status === 'fulfilled') setHealth(core[0].value);
      if (core[1].status === 'fulfilled') setProfile(core[1].value);
      if (core[2].status === 'fulfilled') setMcpStatus(core[2].value);

      const data = await Promise.allSettled([listDocuments(), loadDashboard(), listConversations()]);
      if (data[0].status === 'fulfilled') setDocuments(data[0].value);
      if (data[2].status === 'fulfilled') setConversations(data[2].value);

      const secondary = await Promise.allSettled([getFxDashboard('INR'), getWatchlist(), getMarketTicker()]);
      if (secondary[0].status === 'fulfilled') setFxBoard(secondary[0].value);
      if (secondary[1].status === 'fulfilled') setWatchlist(secondary[1].value);
      if (secondary[2].status === 'fulfilled') setMarketTicker(secondary[2].value);
      if (core[1].status === 'fulfilled' && (core[1].value?.is_admin || String(core[1].value?.role||'').toLowerCase()==='reviewer')) {
        const adminCalls = [getEvaluation(), getHandoffs()];
        if (core[1].value?.is_admin) adminCalls.push(getOperations(), getAdminSummary());
        const adminData = await Promise.allSettled(adminCalls);
        if (adminData[0]?.status === 'fulfilled') setEvalData(adminData[0].value);
        if (adminData[1]?.status === 'fulfilled') setHandoffs(adminData[1].value);
        if (core[1].value?.is_admin) {
          if (adminData[2]?.status === 'fulfilled') setOperations(adminData[2].value);
          if (adminData[3]?.status === 'fulfilled') setAdminSummary(adminData[3].value);
        }
      }
    } finally {
      refreshInFlight.current = false;
    }
  }, [active, loadDashboard]);

  useEffect(() => { refresh(); }, [refresh]);
  // The desktop launcher can open Vite a moment before FastAPI/PostgreSQL finish
  // starting. Retry automatically so the UI links itself as soon as the backend is
  // available; the user should never have to reload the page to wake up FinDoc.
  useEffect(() => {
    if (!active) return undefined;
    const intervalMs = health?.ready ? 30000 : 2500;
    const timer = window.setInterval(() => { refresh(); }, intervalMs);
    return () => window.clearInterval(timer);
  }, [active, health?.ready, refresh]);
  useEffect(() => { setSelectedFinMetric(null); setResearchData(null); setResearchBrief(null); setTableAnswer(null); const d=documents.find(x=>x.document_id===selectedDocumentId); if (d?.fiscal_year) setYear(Number(d.fiscal_year)); }, [selectedDocumentId]); // Focus change is not a conversation reset; source control still governs retrieval
  useEffect(() => {
    if (!compareLeftId && documents[0]) setCompareLeftId(documents[0].document_id);
    if (!compareRightId && documents[1]) setCompareRightId(documents[1].document_id);
  }, [documents, compareLeftId, compareRightId]);
  useEffect(() => {
    if (!active) return undefined;
    const savedJobId = window.localStorage.getItem('findoc.activeIngestionJob');
    if (!savedJobId) return undefined;
    let cancelled = false;
    (async () => {
      try {
        const initial = await getIngestionJob(savedJobId);
        if (cancelled) return;
        if (initial.status === 'completed') {
          setUploadJob(initial); setLastUpload(initial.result); setUploading(false); setShowUpload(true);
          window.localStorage.removeItem('findoc.activeIngestionJob');
          return;
        }
        if (initial.status === 'failed') {
          setUploadJob(initial); setUploadError(initial.error || initial.message || 'Ingestion failed'); setUploading(false); setShowUpload(true);
          window.localStorage.removeItem('findoc.activeIngestionJob');
          return;
        }
        setShowUpload(true); setUploading(true); setUploadJob(initial); setUploadError(''); setUploadStartedAt(Date.now());
        const done = await waitForIngestionJob(savedJobId, job => { if (!cancelled) setUploadJob(job); });
        if (cancelled) return;
        setLastUpload(done.result); setUploading(false);
        if (done.result?.document_uid || done.result?.document_id) {
          setSelectedDocumentId(done.result.document_uid || done.result.document_id); setQuestionScope('AUTO'); setWorkspaceView('dashboard');
        }
        window.localStorage.removeItem('findoc.activeIngestionJob');
        await refresh();
      } catch (err) {
        if (!cancelled) { setUploadError(err.message || 'Could not resume ingestion'); setUploading(false); }
      }
    })();
    return () => { cancelled = true; };
  }, [active]);

  const conversationLoad = useRef(0);
  const loadConversation = async (id) => {
    const request=++conversationLoad.current;
    setConversationLoading(true); setConversationLoadError('');
    setMobileNavigation(false); setWorkspaceView('assistant'); setConversationId(id); setInspect(null); setMessages([]);
    try {
      const data = await getConversation(id);
      if(request!==conversationLoad.current)return;
      setMessages(data.messages || []);
      const lastPayload = [...(data.messages || [])].reverse().find(x => x.payload)?.payload;
      if (lastPayload) setInspect(lastPayload);
    } catch {if(request===conversationLoad.current)setConversationLoadError('Could not load this saved analysis. Retry when the service is available.');}
    finally {if(request===conversationLoad.current)setConversationLoading(false);}
  };

  // Ownership is checked by getConversation on every reload. Cache only an opaque ID.
  useEffect(() => {
    const followSavedChat = () => {
      const id = new URLSearchParams(window.location.hash.slice(1)).get('conversation');
      if (id && id.length <= 64 && !/[\x00-\x1f]/.test(id)) loadConversation(id);
    };
    window.addEventListener('hashchange', followSavedChat);
    return () => window.removeEventListener('hashchange', followSavedChat);
  }, []);
  const sessionOwner = profile?.sub || auth.user?.sub || 'local-demo';
  useEffect(() => {
    if (!active || !profile?.sub) return;
    const requestedId=new URLSearchParams(window.location.hash.slice(1)).get('conversation');
    const lastId=requestedId&&requestedId.length<=64&&!/[\x00-\x1f]/.test(requestedId)?requestedId:window.localStorage.getItem(`findoc.lastConversation.${profile.sub}`);
    if (!lastId) return;
    let cancelled=false;
    const request=++conversationLoad.current;
    getConversation(lastId).then(data=>{
      if(cancelled || request!==conversationLoad.current) return;
      setConversationId(lastId); setMessages(data.messages||[]); setWorkspaceView('assistant');
      setInspect([...(data.messages||[])].reverse().find(x=>x.payload)?.payload||null);
    }).catch(()=>{if(!requestedId && !cancelled && request===conversationLoad.current)window.localStorage.removeItem(`findoc.lastConversation.${profile.sub}`)});
    return ()=>{cancelled=true};
  },[active,profile?.sub]);
  useEffect(()=>{
    if(active && profile?.sub && conversationId)
      window.localStorage.setItem(`findoc.lastConversation.${profile.sub}`,conversationId);
  },[active,profile?.sub,conversationId]);

  const newConversation = async () => {
    const request=++conversationLoad.current;
    setMobileNavigation(false);setConversationLoading(true);setConversationLoadError('');
    setWorkspaceView('assistant');
    try {
      const data = await createConversation();
      if(request!==conversationLoad.current)return;
      setConversationId(data.conversation_id); setMessages([]); setInspect(null); setInput('');
      await refresh();
    } catch { if(request===conversationLoad.current){setConversationId(null); setMessages([]);} }
    finally {if(request===conversationLoad.current)setConversationLoading(false);}
  };

  const removeConversation = async (e, id) => {
    e.stopPropagation(); await deleteConversation(id).catch(()=>{});
    if (conversationId === id) { setConversationId(null); setMessages([]); setInspect(null); }
    await refresh();
  };

  const removeDocument = async () => {
    if (!deleteTarget || deletingDocument) return;
    setDeletingDocument(true); setDeleteError('');
    const deletingId = deleteTarget.document_id;
    try {
      await deleteDocument(deletingId);
      if (selectedDocumentId === deletingId) {
        setSelectedDocumentId(''); setQuestionScope('AUTO'); setWorkspaceView('dashboard');
        setConversationId(null); setMessages([]); setInspect(null);
      }
      if (compareLeftId === deletingId) setCompareLeftId('');
      if (compareRightId === deletingId) setCompareRightId('');
      if (comparison?.left?.document_id === deletingId || comparison?.right?.document_id === deletingId) setComparison(null);
      setDeleteTarget(null);
      await refresh();
    } catch (err) {
      setDeleteError(err.message || 'Knowledge-base deletion failed');
    } finally { setDeletingDocument(false); }
  };

  const send = createChatSubmission({
    input, loading:loading||conversationLoading, voiceSubmitTimer, voice, setInput, setLoading, setStatusText, beginFinOperation, updateFinOperation, finishFinOperation, setMessages, board, documents, questionScope, selectedDocumentId, setConversationId, conversationId, setWorkspaceView, setShowQuickAsk, messages, selectedFinMetric, workspaceContext, reloadFinArtifacts, refresh, compareLeftId, compareRightId, dashboard, year, routeMode, finContext, setInspect, setTab, voiceMode, voiceAvailable
  });

  sendRef.current = send;

  const toggleDictation = async () => {
    if (!voiceAvailable) return alert(voiceStatusText);
    if (voice.isListening) return voice.stopListening();
    await voice.startListening().catch(err => alert(err.message));
  };

  const toggleTalkMode = async () => {
    const next = !voiceMode;
    setVoiceMode(next); talkModeRef.current = next;
    if (!next) { await voice.stopListening().catch(()=>{}); voice.stopSpeaking(); return; }
    if (!voiceAvailable) { setVoiceMode(false); talkModeRef.current=false; return alert(voiceStatusText); }
    await voice.startListening().catch(err => { setVoiceMode(false); talkModeRef.current=false; alert(err.message); });
  };

  const runComparison = async (left = compareLeftId, right = compareRightId) => {
    if (!left || !right || left === right || comparisonLoading) return;
    setComparisonLoading(true);
    const operationId=beginFinOperation('comparison','comparing','Comparing the selected reports');
    try {
      const data = await compareDocuments(left, right, true);
      setComparison(data);
      finishFinOperation('comparison',operationId,{mood:'neutral',label:'Comparison ready',caption:'Review the reported periods and source evidence.'});
      setCompareLeftId(left); setCompareRightId(right);
      setQuestionScope('COMPARE');
      setWorkspaceView('compare');
      setShowCompare(false);
    } catch (err) {
      finishFinOperation('comparison',operationId,{mood:'error',label:'Comparison failed',caption:err.message});
      alert(err.message || 'Comparison failed');
    } finally {
      setComparisonLoading(false);
    }
  };

  const handleComparisonUpload = async (file, onProgress) => {
    if (!file) throw new Error('Choose a financial document first.');
    const job = await startDocumentUpload(file);
    window.localStorage.setItem('findoc.activeIngestionJob', job.job_id);
    const done = await waitForIngestionJob(job.job_id, progress => onProgress?.(progress));
    window.localStorage.removeItem('findoc.activeIngestionJob');
    const uploaded = done.result || {};
    const documentId = uploaded.document_uid || uploaded.document_id;
    if (!documentId) throw new Error('Ingestion completed but no document ID was returned.');
    await refresh();
    return documentId;
  };

  const handleUpload = async (file) => {
    if (!file || uploading) return;
    setUploading(true); setLastUpload(null); setUploadError(''); setUploadStartedAt(Date.now());
    setUploadJob({ status: 'starting', stage: 'uploaded', progress: 2, message: 'Uploading file securely to FinDoc…' });
    try {
      const job = await startDocumentUpload(file);
      setUploadJob(job);
      window.localStorage.setItem('findoc.activeIngestionJob', job.job_id);
      const done = await waitForIngestionJob(job.job_id, progress => setUploadJob(progress));
      const uploaded = done.result || {};
      setLastUpload(uploaded);
      setUploadJob(done);
      setSelectedDocumentId(uploaded.document_uid || uploaded.document_id || '');
      setQuestionScope('AUTO'); setWorkspaceView('dashboard');
      window.localStorage.removeItem('findoc.activeIngestionJob');
      await refresh();
    } catch (err) {
      setUploadError(err.message || 'Document ingestion failed');
      window.localStorage.removeItem('findoc.activeIngestionJob');
    } finally {
      setUploading(false);
    }
  };

  const loadResearch = async (module = researchModule) => {
    if (!selectedDocumentId) return;
    setResearchLoading(true); setResearchModule(module); setResearchData(null);
    try {
      const loaders = {
        workspace:getResearchWorkspace, statements:getResearchStatements, trends:getResearchTrends,
        ratios:getResearchRatios, workingcapital:getWorkingCapital, earnings:getEarningsQuality, redflags:getRedFlags,
        auditor:getAuditorIntelligence, guidance:getGuidance, geography:getGeography,
        debt:getDebtLiquidity, evidence:getEvidenceGraph, questions:getSuggestedQuestions
      };
      const fn = loaders[module] || getResearchWorkspace;
      setResearchData(await fn(selectedDocumentId));
    } catch (err) { setResearchData({error:err.message || 'Research module failed'}); }
    finally { setResearchLoading(false); }
  };

  const openResearchModule = async module => { setWorkspaceView('dashboard'); await loadResearch(module); };

  const runResearchBrief = async briefType => {
    if (!selectedDocumentId) return;
    setPlatformLoading(true);
    try { setResearchBrief(await generateBrief({document_id:selectedDocumentId,brief_type:briefType})); }
    catch (err) { alert(err.message || 'Brief generation failed'); }
    finally { setPlatformLoading(false); }
  };

  const exportResearchBrief = async (briefType, format) => {
    if (!selectedDocumentId) return;
    setPlatformLoading(true);
    try { await downloadResearchBrief(selectedDocumentId, briefType, format); }
    catch (err) { alert(err.message || 'Brief export failed'); }
    finally { setPlatformLoading(false); }
  };

  const runAskTable = async () => {
    if (!selectedDocumentId || !tableQuestion.trim()) return;
    setPlatformLoading(true);
    try { setTableAnswer(await askTable({document_id:selectedDocumentId,question:tableQuestion,page_number:null})); }
    catch (err) { alert(err.message || 'Table analysis failed'); }
    finally { setPlatformLoading(false); }
  };

  const addCurrentToWatchlist = async id => { try { await addWatchlist(id); await refresh(); } catch (err) { alert(err.message); } };
  const removeFromWatchlist = async id => { try { await removeWatchlist(id); await refresh(); } catch (err) { alert(err.message); } };
  const runMultiBenchmark = async () => { setPlatformLoading(true); try { setMultiData(await getMultiCompare(multiSelected)); } catch (err) { alert(err.message); } finally { setPlatformLoading(false); } };
  const runChangeDetection = async () => { setPlatformLoading(true); try { setChangeData(await getChangeDetection(changeLeft,changeRight)); } catch (err) { alert(err.message); } finally { setPlatformLoading(false); } };
  const runConsistencyCheck = async () => { setPlatformLoading(true); try { setConsistencyData(await getDocumentConsistency(changeLeft,changeRight)); } catch (err) { alert(err.message); } finally { setPlatformLoading(false); } };

  const kpis = dashboard?.kpis || {};
  const kpiMeta = dashboard?.kpi_meta || {};
  const yearOptions = dashboard?.available_years?.length ? [...dashboard.available_years].sort((a,b)=>b-a) : [year];
  const routingAccuracy = evalData?.routing?.value;
  const selectedDocument = documents.find(d => d.document_id === selectedDocumentId);
  const sessionTokenUsage = useMemo(() => messages.reduce((acc, message) => {
    const usage = message?.payload?.audit?.token_usage;
    if (!usage) return acc;
    acc.input += Number(usage.input_tokens || 0);
    acc.output += Number(usage.output_tokens || 0);
    acc.total += Number(usage.total_tokens || 0);
    acc.calls += Number(usage.llm_calls || 0);
    return acc;
  }, { input: 0, output: 0, total: 0, calls: 0 }), [messages]);
  const comparisonRateData = useMemo(() => (comparison?.metrics || [])
    .filter(m => m.comparable && m.left != null && m.right != null && ['%','RATIO'].includes(String(m.left_unit || '').toUpperCase()))
    .slice(0,8)
    .map(m => ({ metric:m.metric, left:Number(m.left), right:Number(m.right), unit:m.left_unit })), [comparison]);
  const comparisonMoneyData = useMemo(() => {
    const rows=(comparison?.metrics || []).filter(m => m.comparable && m.left != null && m.right != null && !['%','RATIO','COUNT'].includes(String(m.left_unit || '').toUpperCase())).slice(0,6);
    const unit=rows[0]?.left_unit || '';
    const scale=String(unit).toUpperCase()==='INR' ? 1e7 : 1e6;
    return {unit,scaleLabel:String(unit).toUpperCase()==='INR'?'crore':'million',rows:rows.map(m=>({metric:m.metric,left:Number(m.left)/scale,right:Number(m.right)/scale}))};
  }, [comparison]);

  const chartClose = useChartExpand();
  const [mv3Sheet, setMv3Sheet] = useState(null);   // Mobile v3 bottom sheets: 'menu' | 'scope' | 'memory'
  if (auth.isLoading) return <div className="login-shell"><div className="login-card auth-loading"><div className="brand-mark"><BrandMark size={48} title="FinDoc"/></div><div className="eyebrow">AUTHENTICATING</div><h1>Opening FinDoc</h1><p>Validating your Auth0 session and financial workspace…</p></div></div>;
  if (!active) return <LoginScreen auth={auth} />;

  // Question scope controls: shown in the desktop Ask header and, on phones, in the "All documents" sheet.
  const scopeControls = <>
    {questionScope === 'CURRENT' && selectedDocumentId
      ? <span className="v1-using-chip"><span>Using: {docName(selectedDocument)}</span>
          <button type="button" aria-label={`Stop using ${docName(selectedDocument)}`} onClick={() => setQuestionScope('AUTO')}><X size={14} aria-hidden="true"/></button></span>
      : <label className="v1-scope-select"><span className="sr-only">Question scope</span>
          <select value={questionScope} onChange={e => setQuestionScope(e.target.value)}>
            <option value="AUTO">Smart Context · entire workspace</option>
            <option value="CURRENT">Selected Only · strict evidence boundary</option>
            <option value="COMPARE">Compare two reports</option>
            <option value="ALL">All uploaded reports</option>
          </select></label>}
    {questionScope === 'CURRENT' && !selectedDocumentId && <label className="v1-scope-select"><span className="sr-only">Report</span>
      <select value={selectedDocumentId} onChange={e => setSelectedDocumentId(e.target.value)}><option value="">Choose a report</option>{documents.map(d => <option key={d.document_id} value={d.document_id}>{docName(d)}</option>)}</select></label>}
    {questionScope === 'COMPARE' && <>
      <label className="v1-scope-select"><span className="sr-only">First report</span><select value={compareLeftId} onChange={e=>setCompareLeftId(e.target.value)}>{documents.map(d=><option key={d.document_id} value={d.document_id}>{docName(d)}</option>)}</select></label>
      <span className="scope-vs">vs</span>
      <label className="v1-scope-select"><span className="sr-only">Second report</span><select value={compareRightId} onChange={e=>setCompareRightId(e.target.value)}>{documents.map(d=><option key={d.document_id} value={d.document_id}>{docName(d)}</option>)}</select></label>
    </>}
  </>;
  // Mobile v3 labels and header context.
  const scopeLabel = questionScope === 'CURRENT' ? (selectedDocument ? docName(selectedDocument) : 'Choose a report')
    : questionScope === 'COMPARE' ? 'Compare two reports' : questionScope === 'ALL' ? 'All uploaded reports' : 'All documents';
  const myInitial = initial(profile?.email || auth.user?.email || profile?.name || auth.user?.name);
  const firstName = (() => { const n = String(profile?.name || auth.user?.name || '').trim(); return n && !n.includes('@') ? n.split(/\s+/)[0] : ''; })();
  const inChat = workspaceView === 'assistant' && messages.length > 0;
  const chatTitle = inChat ? (conversations.find(c => c.conversation_id === conversationId)?.title || messages.find(m => m.role === 'user')?.content || 'Ask FinDoc') : null;
  const chatRow = c => {
    const when = c.updated_at || c.created_at;
    const d = when ? new Date(when) : null;
    const day = d && !Number.isNaN(d.getTime()) ? (new Date().toDateString() === d.toDateString() ? 'Today'
      : new Date(Date.now() - 864e5).toDateString() === d.toDateString() ? 'Yesterday' : d.toLocaleDateString('en-IN', { day: 'numeric', month: 'short' })) : '';
    const count = c.message_count ?? c.messages_count;
    return { id: c.conversation_id, title: c.title || 'Untitled chat', when: [day, count ? `${count} messages` : ''].filter(Boolean).join(' · ') };
  };
  const recentChats = conversations.filter(x => x.conversation_id && x.conversation_id !== conversationId).slice(0, 3).map(chatRow);
  const lastChat = recentChats[0] || null;
  const isPhone = () => Boolean(window.matchMedia?.('(max-width: 768px)').matches);

  return (
    <div className={`app-shell fd-r10 mv2 view-${workspaceView} ${inspectorOpen || mobileEvidence ? 'inspector-open' : ''} ${mobileNavigation ? 'mobile-navigation-open' : ''} ${mobileEvidence ? 'mobile-evidence-open' : ''}`}>
      <MobileHeader view={workspaceView} onBack={v => setWorkspaceView(v)} onMenu={() => setMobileNavigation(v => !v)}
        title={chatTitle} onTitleBack={inChat ? newConversation : null}
        actions={<HeaderActions view={workspaceView} conversationId={conversationId} hasAnswers={messages.length > 0} evidenceOpen={mobileEvidence}
          onNewChat={newConversation} onEvidence={() => setMobileEvidence(v => !v)} onUpload={() => setAddDoc({ files: [], attach: false })} onQuickAsk={() => setShowQuickAsk(true)}
          onDownload={() => downloadAnalysisReport(conversationId).catch(e => alert(e.message))}/>}/>
      <aside className="sidebar sidebar-v2" aria-label="Main navigation">
        <button className="mobile-navigation-close" onClick={()=>setMobileNavigation(false)}>Close navigation</button>
        <div className="brand-v2"><BrandMark size={32}/><h1><Wordmark/></h1></div>
        <WorkspaceNavigation vertical view={workspaceView} onChange={setWorkspaceView}/>
        {(isReviewer || isAdmin) && <nav className="side-nav role-nav" aria-label="Review and administration">
          {isReviewer && <button onClick={() => setShowReviews(true)}><ClipboardCheck size={17}/> Review queue{handoffs.filter(x=>x.status!=='resolved').length > 0 && <span className="nav-count">{handoffs.filter(x=>x.status!=='resolved').length}</span>}</button>}
          {isAdmin && <button aria-label="Admin console" title="Admin console" className={workspaceView === 'admin' ? 'active' : ''} aria-current={workspaceView === 'admin' ? 'page' : undefined} onClick={() => setWorkspaceView('admin')}><Network size={17}/> Admin console</button>}
        </nav>}
        <div className="sidebar-divider" role="separator"/>
        <div className="user-card profile-v2">
          <div className="profile-avatar" aria-hidden="true">{initial(profile?.email || auth.user?.email || profile?.name || auth.user?.name)}</div>
          <div className="profile-copy"><strong title={profile?.email || auth.user?.email || 'Local session'}>{profile?.email || auth.user?.email || 'Local session'}</strong><b className={`role-badge role-${roleInfo(profile).tone}`} title={roleInfo(profile).note}>{roleInfo(profile).label}</b></div>
          <div className="profile-menu-wrap">
            <button className="profile-more" aria-label="Account menu" aria-haspopup="menu" aria-expanded={profileMenu} onClick={()=>setProfileMenu(v=>!v)}><MoreHorizontal size={16}/></button>
            {profileMenu && <div className="profile-menu" role="menu" onKeyDown={e=>{if(e.key==='Escape')setProfileMenu(false);}}>
              <p className="profile-menu-note">{roleInfo(profile).note}</p>
              <button role="menuitem" onClick={cycleTheme}><ThemeIcon size={15}/> Theme: {themePreference === 'system' ? 'Match device' : themePreference === 'light' ? 'Light' : 'Dark'}</button>
              {isReviewer && <button role="menuitem" onClick={()=>{setProfileMenu(false);setShowQuality(true);}}><Activity size={15}/> Evaluation Lab</button>}
              <button role="menuitem" onClick={()=>{setProfileMenu(false);setAddDoc({ files: [], attach: false });}}><Upload size={15}/> Add a document</button>
              {!auth.isLocal && <button role="menuitem" onClick={() => auth.logout({ logoutParams: { returnTo: window.location.origin } })}><LogOut size={15}/> Sign out</button>}
            </div>}
          </div>
        </div>
      </aside>

      <main className="workspace" onDragOver={e=>{if(workspaceView==='assistant'&&e.dataTransfer?.types?.includes('Files'))e.preventDefault();}} onDrop={e=>{if(workspaceView!=='assistant'||!e.dataTransfer?.files?.length)return;e.preventDefault();setAddDoc({ files: [...e.dataTransfer.files], attach: true });}}>
        <header className="topbar">
          <div className="mobile-workspace-controls"><button aria-expanded={mobileNavigation} onClick={()=>setMobileNavigation(v=>!v)}>Menu</button>{workspaceView==='assistant' && <button aria-expanded={mobileEvidence} onClick={()=>setMobileEvidence(v=>!v)}>Evidence</button>}</div>
          <div className="company-title">
            <div className="company-icon">{workspaceView === 'dashboard' ? <BarChart3 size={20}/> : workspaceView === 'compare' ? <GitCompareArrows size={20}/> : workspaceView === 'research' ? <BookOpen size={20}/> : workspaceView === 'portfolio' ? <Layers3 size={20}/> : <Sparkles size={20}/>}</div>
            <div>
              <span>{(NAV.find(([k]) => k === workspaceView) || NAV[0])[1]}</span>
              <strong>{workspaceView === 'dashboard'
                ? (selectedDocumentId ? docName(documents.find(d => d.document_id === selectedDocumentId)) : (sampleData ? 'Sample company · TechVision (demo data)' : 'Your documents'))
                : workspaceView === 'compare'
                  ? 'Two companies, one clear comparison'
                  : workspaceView === 'markets'
                    ? "Today's market at a glance"
                    : workspaceView === 'portfolio'
                        ? 'Is my portfolio healthy?'
                        : 'Ask, compare and audit financial evidence'}</strong>
            </div>
          </div>

          <WorkspaceNavigation view={workspaceView} onChange={setWorkspaceView}/>

          <div className="top-controls compact">
            {workspaceView === 'dashboard-legacy' && (sampleData ? <>
              <select value={selectedDocumentId} onChange={e => { setSelectedDocumentId(e.target.value); setQuestionScope('AUTO'); }} title="Dashboard report"><option value="">Sample company (demo data)</option>{documents.map(d => <option key={d.document_id} value={d.document_id}>{docName(d)}</option>)}</select>
              <select value={year} onChange={e => setYear(Number(e.target.value))}>{yearOptions.map(y => <option key={y} value={y}>FY {y}</option>)}</select>
              <button className="link-btn" onClick={() => { setSampleData(false); setSelectedDocumentId(''); }}>Hide sample data</button>
            </> : <button className="link-btn" onClick={() => setSampleData(true)}>Try with sample data</button>)}
            {workspaceView === 'compare-legacy' && <>
              <select value={compareLeftId} onChange={e=>setCompareLeftId(e.target.value)} title="Company A">{documents.map(d=><option key={d.document_id} value={d.document_id}>{docName(d)}</option>)}</select>
              <span className="scope-vs">VS</span>
              <select value={compareRightId} onChange={e=>setCompareRightId(e.target.value)} title="Company B">{documents.map(d=><option key={d.document_id} value={d.document_id}>{docName(d)}</option>)}</select>
              <button className="compare-top-btn" disabled={comparisonLoading||!compareLeftId||!compareRightId||compareLeftId===compareRightId} onClick={()=>runComparison()}>{comparisonLoading?'Comparing…':'Run comparison'}</button>
            </>}
            {isAdmin && <div className="top-token-usage" title={`Current analysis · ${sessionTokenUsage.input.toLocaleString()} input + ${sessionTokenUsage.output.toLocaleString()} output · ${sessionTokenUsage.calls} LLM call(s)`}><Cpu size={15}/><div><span>Token usage</span><strong>{sessionTokenUsage.total.toLocaleString()}</strong></div></div>}
            <button className="text-button" onClick={refresh}><RefreshCw size={15}/> Refresh</button>
            {conversationId && <button className="text-button" title="Download this analysis as a PDF" onClick={()=>downloadAnalysisReport(conversationId).catch(e=>alert(e.message))}><FileDown size={15}/> Download report</button>}
          </div>
        </header>

        {workspaceView === 'more' && <MobileMore profileEmail={profile?.email || auth.user?.email || 'Local session'}
          initial={initial(profile?.email || auth.user?.email || profile?.name || auth.user?.name)} role={roleInfo(profile).label} roleNote={roleInfo(profile).note}
          isLocal={auth.isLocal} isAdmin={isAdmin} isReviewer={isReviewer} documentsCount={documents.length}
          openReviews={handoffs.filter(x => x.status !== 'resolved').length} themePreference={themePreference}
          tokenUsage={isAdmin ? { total: sessionTokenUsage.total.toLocaleString(), title: `Current analysis · ${sessionTokenUsage.input.toLocaleString()} input + ${sessionTokenUsage.output.toLocaleString()} output · ${sessionTokenUsage.calls} LLM call(s)` } : null}
          onNavigate={v => setWorkspaceView(v)} onReviews={() => setShowReviews(true)} onEvaluation={() => setShowQuality(true)} onTheme={cycleTheme}
          onAddDocument={() => setAddDoc({ files: [], attach: false })} onRefresh={() => refresh()} onQuickAsk={() => setShowQuickAsk(true)}
          onSignOut={() => auth.logout({ logoutParams: { returnTo: window.location.origin } })}/>}
        {workspaceView === 'dashboard-legacy' && dashboard?.empty && <p role="status">No data for this year yet</p>}
        {workspaceView === 'dashboard' && <ReportsPage documents={documents} selectedId={selectedDocumentId} isAdmin={isAdmin} uploadJob={uploading ? uploadJob : null}
          onSelect={id => { setSelectedDocumentId(id); setReportAsk(null); }}
          onUpload={() => setAddDoc({ files: [], attach: false })} onPasteLink={() => setAddDoc({ files: [], attach: false })}
          onCompare={ids => { setComparePrefill({ a: ids[0], b: ids[1] || null, t: Date.now() }); setWorkspaceView('compare'); }}
          onBoard={doc => { setBoardSeed({ text: `I've uploaded this report (${docName(doc)}). `, attach: [doc.document_id], t: Date.now() }); setWorkspaceView('board'); }}
          onAsk={(q, doc) => {
            if (!doc) { setWorkspaceView('assistant'); send(q); return; }
            setSelectedDocumentId(doc.document_id); setQuestionScope('CURRENT');
            setReportAsk(r => (r?.documentId === doc.document_id ? r : { documentId: doc.document_id, from: messages.length }));
            send(q, { scopeMode: 'CURRENT', documentId: doc.document_id });
          }}
          renderAsk={doc => <div className="v1-report-ask">
            {reportAsk?.documentId === doc.document_id && messages.slice(reportAsk.from).map((m, i) => <Message onRetry={send} onBoardChoice={send} onOpenBoard={openBoard}
              onPinArtifact={pinFinArtifact} key={i} message={m} isAdmin={isAdmin} onInspect={p => { setInspect(p); setTab('sources'); }}/>)}
            {loading && reportAsk?.documentId === doc.document_id && <StageProgress events={stageLog} planned={['Checking']} label="FinDoc is working"/>}
            <form className="v1-report-ask-box" onSubmit={e => { e.preventDefault(); const q = e.currentTarget.elements.q.value.trim(); if (!q) return; e.currentTarget.reset();
              setSelectedDocumentId(doc.document_id); setQuestionScope('CURRENT');
              setReportAsk(r => (r?.documentId === doc.document_id ? r : { documentId: doc.document_id, from: messages.length }));
              send(q, { scopeMode: 'CURRENT', documentId: doc.document_id }); }}>
              <label className="sr-only" htmlFor="v1-report-q">Ask about this report</label>
              <input id="v1-report-q" name="q" placeholder="Ask about this report, rank anything, or ask for a chart" disabled={loading}/>
              <button type="submit" className="v1-btn v1-primary" disabled={loading}>Ask</button>
            </form>
          </div>}
          onAdminModules={doc => { setSelectedDocumentId(doc.document_id); setWorkspaceView('research'); }}
          onDelete={doc => setDeleteTarget(doc)} onSelectMetric={m => setSelectedFinMetric({ ...m, selectedAt:Date.now() })}/>}
        {workspaceView === 'admin' && isAdmin && <AdminConsole health={health} auth={auth} adminSummary={adminSummary} operations={operations} handoffs={handoffs} documents={documents}/>}
        {workspaceView === 'markets' && <MarketsToday onAsk={q=>{setWorkspaceView('assistant');send(q);}}/>}
        {workspaceView === 'compare' && <CompareCompanies prefill={comparePrefill} onUpload={()=>setAddDoc({ files: [], attach: false })} documents={documents} onAsk={q=>{setWorkspaceView('assistant');send(q);}} onBoard={toBoard} onOpenSource={(id,page)=>openDocument(id,page).catch(e=>alert(e.message))}/>}
        {workspaceView === 'portfolio' && <PortfolioCheckup onBoard={toBoard} onOpenPolicy={(id,page)=>openDocument(id,page).catch(e=>alert(e.message))}/>}
        {workspaceView === 'compare-legacy' && <div className="comparison-view">
          {!comparison ? <section className="compare-empty">
            <GitCompareArrows size={42}/><span>PEER / COMPANY COMPARISON</span><h2>Compare any two financial reports</h2><p>FinDoc aligns periods, native currencies, metric definitions, reported/derived status, source pages, risks and segments before generating insights.</p>
            <div className="compare-inline-controls"><select value={compareLeftId} onChange={e=>setCompareLeftId(e.target.value)}>{documents.map(d=><option key={d.document_id} value={d.document_id}>{docName(d)}</option>)}</select><b>VS</b><select value={compareRightId} onChange={e=>setCompareRightId(e.target.value)}>{documents.map(d=><option key={d.document_id} value={d.document_id}>{docName(d)}</option>)}</select><button disabled={comparisonLoading||!compareLeftId||!compareRightId||compareLeftId===compareRightId} onClick={()=>runComparison()}>{comparisonLoading?'Generating insights…':'Auto Compare'}</button></div>
          </section> : <>
            <section className="compare-hero">
              <div><span>AUTOMATIC PEER INTELLIGENCE</span><h2>{comparison.left.company} <em>vs</em> {comparison.right.company}</h2><p>{comparison.executive_summary || 'Source-isolated financial comparison with deterministic calculations and evidence-quality controls.'}</p></div>
              <div className="compare-periods"><div><small>{comparison.left.company}</small><strong>{comparison.left.period || `FY${comparison.left.year}`}</strong><span>{comparison.left.currency || 'Native currency'}</span></div><div><small>{comparison.right.company}</small><strong>{comparison.right.period || `FY${comparison.right.year}`}</strong><span>{comparison.right.currency || 'Native currency'}</span></div></div>
            </section>

            <section className="compare-quality-strip">
              <div><span>Comparable metrics</span><strong>{comparison.quality?.comparable_metrics ?? 0}</strong></div>
              <div><span>Definition / unit mismatches</span><strong>{comparison.quality?.not_directly_comparable ?? 0}</strong></div>
              <div><span>Missing · {comparison.left.company}</span><strong>{comparison.quality?.missing_left ?? 0}</strong></div>
              <div><span>Missing · {comparison.right.company}</span><strong>{comparison.quality?.missing_right ?? 0}</strong></div>
            </section>

            <section className="compare-insights-card">
              <div className="card-head"><div><span>AI + deterministic analysis</span><strong>Automatic insights</strong></div><div className="mini-badge">Evidence constrained</div></div>
              {comparison.executive_summary && <p className="compare-executive-summary">{comparison.executive_summary}</p>}
              <div className="insight-grid">{(comparison.insights || []).length ? comparison.insights.map((x,i)=><div className="insight-item" key={`${x.title}-${i}`}><small>{String(x.category||'insight').replaceAll('_',' ')}</small><strong>{x.title}</strong><p>{x.text}</p></div>) : <div className="empty-panel">No comparable insight could be generated without forcing incompatible metrics.</div>}</div>
            </section>

            <section className="comparison-charts">
              <div className="chart-card"><div className="card-head"><div><span>Comparable rates</span><strong>Margins, growth & efficiency</strong></div><div className="mini-badge">Same period only</div></div>{comparisonRateData.length ? <ResponsiveContainer width="100%" height={250}><BarChart data={comparisonRateData} margin={{top:10,right:10,left:-5,bottom:30}}><CartesianGrid strokeDasharray="3 3" vertical={false} stroke="rgba(135,154,164,.12)"/><XAxis dataKey="metric" angle={-18} textAnchor="end" interval={0} tick={{fill:'#8da0b9',fontSize:9}} axisLine={false} tickLine={false}/><YAxis tick={{fill:'#8da0b9',fontSize:10}} axisLine={false} tickLine={false}/><Tooltip contentStyle={{background:'#0b1628',border:'1px solid #294b70',borderRadius:12,color:'#f2f6fc'}}/><Bar dataKey="left" name={comparison.left.company} fill="#5b8cff" radius={[5,5,0,0]}/><Bar dataKey="right" name={comparison.right.company} fill="#38bdf8" radius={[5,5,0,0]}/></BarChart></ResponsiveContainer> : <div className="empty-panel">No same-period percentage/ratio metrics are available yet.</div>}</div>
              <div className="chart-card"><div className="card-head"><div><span>Comparable monetary metrics</span><strong>Native-unit scorecard</strong></div><div className="mini-badge">{comparisonMoneyData.unit || 'Native'} · {comparisonMoneyData.scaleLabel}</div></div>{comparisonMoneyData.rows.length ? <ResponsiveContainer width="100%" height={250}><BarChart data={comparisonMoneyData.rows} margin={{top:10,right:10,left:-5,bottom:30}}><CartesianGrid strokeDasharray="3 3" vertical={false} stroke="rgba(135,154,164,.12)"/><XAxis dataKey="metric" angle={-18} textAnchor="end" interval={0} tick={{fill:'#8da0b9',fontSize:9}} axisLine={false} tickLine={false}/><YAxis tick={{fill:'#8da0b9',fontSize:10}} axisLine={false} tickLine={false}/><Tooltip contentStyle={{background:'#0b1628',border:'1px solid #294b70',borderRadius:12,color:'#f2f6fc'}}/><Bar dataKey="left" name={comparison.left.company} fill="#5b8cff" radius={[5,5,0,0]}/><Bar dataKey="right" name={comparison.right.company} fill="#38bdf8" radius={[5,5,0,0]}/></BarChart></ResponsiveContainer> : <div className="empty-panel">Absolute values are not charted when native currencies or periods differ.</div>}</div>
            </section>

            <section className="comparison-table-card">
              <div className="card-head"><div><span>Normalized financial scorecard</span><strong>Reported · Derived · Not disclosed · Not comparable</strong></div><div className="mini-badge">Source pages retained</div></div>
              <div className="comparison-table"><div className="comparison-row header"><span>Metric</span><span>{comparison.left.company}</span><span>{comparison.right.company}</span><span>Evidence quality</span></div>{(comparison.metrics || []).map(m=><div className="comparison-row" key={`${m.group}-${m.metric}`}><span><b>{m.metric}</b><small>{String(m.group||'').replaceAll('_',' ')}</small></span><span><strong>{formatMetricValue(m.metric,m.left,m.left_unit,m.left_source_display)}</strong><small>{m.left_period || '—'} · {m.left_status}{m.left_page?` · p.${m.left_page}`:''}</small>{m.left_page&&<button onClick={()=>openDocument(comparison.left.document_id,m.left_page)}><FileSearch size={11}/> Source</button>}</span><span><strong>{formatMetricValue(m.metric,m.right,m.right_unit,m.right_source_display)}</strong><small>{m.right_period || '—'} · {m.right_status}{m.right_page?` · p.${m.right_page}`:''}</small>{m.right_page&&<button onClick={()=>openDocument(comparison.right.document_id,m.right_page)}><FileSearch size={11}/> Source</button>}</span><span><i className={m.comparable?'compare-ok':'compare-warn'}>{m.comparable?'Comparable':(m.comparability_note || 'Review')}</i><small>{m.difference_pct_vs_left != null ? `${m.difference_pct_vs_left>=0?'+':''}${m.difference_pct_vs_left.toFixed(1)}% vs left` : 'No forced arithmetic'}</small></span></div>)}</div>
            </section>

            <section className="comparison-bottom-grid">
              <div className="compare-side-card"><div className="card-head"><div><span>Business mix</span><strong>{comparison.left.company}</strong></div></div>{(comparison.segments?.left||[]).slice(0,5).map(x=><div className="mini-list-row" key={x.name}><span>{x.name}</span><strong>{formatMoney(x.revenue,x.unit)}</strong><small>{x.growth_pct!=null?`${x.growth_pct.toFixed(1)}% growth`:x.period||''}</small></div>)}</div>
              <div className="compare-side-card"><div className="card-head"><div><span>Business mix</span><strong>{comparison.right.company}</strong></div></div>{(comparison.segments?.right||[]).slice(0,5).map(x=><div className="mini-list-row" key={x.name}><span>{x.name}</span><strong>{formatMoney(x.revenue,x.unit)}</strong><small>{x.growth_pct!=null?`${x.growth_pct.toFixed(1)}% growth`:x.period||''}</small></div>)}</div>
              <div className="compare-side-card risk"><div className="card-head"><div><span>Risk evidence</span><strong>Top disclosures</strong></div></div>{[...(comparison.risks?.left||[]).slice(0,3).map(x=>({...x,company:comparison.left.company})),...(comparison.risks?.right||[]).slice(0,3).map(x=>({...x,company:comparison.right.company}))].map((x,i)=><div className="risk-row" key={`${x.company}-${x.title}-${i}`}><small>{x.company} · {x.severity}</small><strong>{x.title}</strong><span>{x.category}{x.page?` · p.${x.page}`:''}</span></div>)}</div>
            </section>

            {(comparison.segment_metrics?.left?.length > 0 || comparison.segment_metrics?.right?.length > 0) && <section className="segment-kpi-section">
              <div className="card-head"><div><span>Segment intelligence</span><strong>Reported segment KPIs · no forced segment equivalence</strong></div><div className="mini-badge">Source-traceable</div></div>
              <div className="segment-kpi-grid">
                {[['left', comparison.left], ['right', comparison.right]].map(([side, company])=><div className="segment-kpi-company" key={side}><h3>{company.company}</h3>{(comparison.segment_metrics?.[side]||[]).slice(0,5).map(seg=><div className="segment-kpi-block" key={seg.segment}><strong>{seg.segment}</strong><div>{(seg.metrics||[]).slice(0,6).map(m=><span key={m.metric}><small>{m.metric}</small><b>{formatMetricValue(m.metric,m.value,m.unit,m.source_display)}</b><em>{m.status}{m.page?` · p.${m.page}`:''}</em></span>)}</div></div>)}</div>)}
              </div>
            </section>}

            <section className="suggested-compare"><div><Sparkles size={16}/><strong>Continue the comparison in Ask FinDoc</strong></div><div>{(comparison.suggested_questions||[]).slice(0,5).map(q=><button key={q} onClick={()=>{setWorkspaceView('assistant');setQuestionScope('COMPARE');setInput(q)}}>{q}<ChevronRight size={13}/></button>)}</div></section>
          </>}
        </div>}

        {analyticsMounted&&<Suspense fallback={<p role="status">Loading financial calculations?</p>}><FinancialAnalytics onSmartContext={()=>setQuestionScope('AUTO')} view={workspaceView} scopeMode={questionScope} documents={documents} selectedDocumentId={selectedDocumentId} comparisonDocumentIds={comparison?[comparison.left.document_id,comparison.right.document_id]:[]} onResult={r=>{setLatestAnalytics(r)}} onSaved={id=>{loadConversation(id);refresh().catch(()=>{})}} onSource={e=>openDocument(e.documentId,e.page)}/></Suspense>}
        {workspaceView==='dashboard'&&latestAnalytics&&<LatestFinancialSummary report={latestAnalytics.financial_report} onOpen={()=>setWorkspaceView(latestAnalytics.financial_report.portfolio_risk?.symbols?'portfolio':'dashboard')}/>}
        <PublicSkillPanel visible={isAdmin && workspaceView === 'board'} scopeMode={questionScope} onAsk={q=>{setWorkspaceView('assistant');setInput(q)}}/>
        <PublicNewsPanel visible={workspaceView === 'research-legacy'} scopeMode={questionScope} onAsk={q=>{setWorkspaceView('assistant');setInput(q)}}/>

        {workspaceView === 'research-legacy' && <div className="markets-fx">
          <section className="fx-board fx-tiles">
            <div className="fx-board-head"><div><span>Exchange rates</span><strong>Reference exchange rates</strong></div><small>{fxBoard?.as_of ? `As of ${fxBoard.as_of}` : (fxBoard?.available ? 'Latest available' : 'Provider check required')}</small></div>
            <div className="fx-pairs">{(fxBoard?.pairs || [{base:'USD',quote:'INR'},{base:'EUR',quote:'INR'},{base:'SGD',quote:'INR'}]).map(pair=><div className={`fx-card ${pair.available===false?'offline':''}`} key={`${pair.base}-${pair.quote}`}><span>1 {pair.base} → {pair.quote}</span><strong>{pair.rate != null ? Number(pair.rate).toLocaleString(undefined,{maximumFractionDigits:4}) : '—'}</strong><small>{pair.provider || 'Reference rates'}</small></div>)}</div>
          </section>
        </div>}
        {workspaceView === 'research' && isAdmin && selectedDocumentId && dashboard?.mode !== 'policy' && <ResearchWorkspace
          documents={documents}
          selectedDocumentId={selectedDocumentId}
          onSelectDocument={id=>{setSelectedDocumentId(id);setResearchData(null)}}
          module={researchModule}
          onModule={m=>loadResearch(m)}
          data={researchData}
          loading={researchLoading}
          onLoad={loadResearch}
          onAsk={q=>{setWorkspaceView('assistant');setQuestionScope('AUTO');setInput(q)}}
          onOpenSource={openDocument}
          onBrief={runResearchBrief}
          onExportBrief={exportResearchBrief}
          brief={researchBrief}
          tableQuestion={tableQuestion}
          setTableQuestion={setTableQuestion}
          onAskTable={runAskTable}
          tableAnswer={tableAnswer}
        />}

        {FEATURES.legacyPortfolioTools && workspaceView === 'portfolio' && <PortfolioReview onAsk={q=>{setWorkspaceView('assistant');send(q);}}/>}
        {FEATURES.legacyPortfolioTools && workspaceView === 'portfolio' && <PortfolioWorkspace
          documents={documents}
          watchlist={watchlist}
          selectedDocumentId={selectedDocumentId}
          onSelectDocument={id=>{setSelectedDocumentId(id);setWorkspaceView('dashboard')}}
          onAdd={addCurrentToWatchlist}
          onRemove={removeFromWatchlist}
          multiSelected={multiSelected}
          setMultiSelected={setMultiSelected}
          multiData={multiData}
          onMultiCompare={runMultiBenchmark}
          changeLeft={changeLeft}
          setChangeLeft={setChangeLeft}
          changeRight={changeRight}
          setChangeRight={setChangeRight}
          changeData={changeData}
          onChangeDetect={runChangeDetection}
          consistencyData={consistencyData}
          onConsistencyCheck={runConsistencyCheck}
          loading={platformLoading}
        />}

        {workspaceView === 'board' && <InvestmentBoardWorkspace seed={boardSeed} onPasteLink={()=>setAddDoc({ files: [], attach: false })} board={board} documents={documents} scopeMode={questionScope} selectedDocumentId={selectedDocumentId} conversationId={conversationId} onConversation={setConversationId} onDeletePlan={id=>setMessages(rows=>rows.map(m=>m.payload?.board_run===id?{...m,content:'Investment strategy deleted.',payload:{route:'CHAT',board_deleted:true}}:m))}/>}

        {workspaceView === 'assistant' && <div className="assistant-view v1-page v1-ask">
          <SplitLayout className="v1-side-left" label="Ask FinDoc" side={<HistoryPanel source="ask" title="Conversations" newLabel="+ New chat"
            onNew={newConversation} activeId={conversationId} onOpen={item => loadConversation(item.id)}
            onDeleted={item => { if (item.id === conversationId) { setConversationId(null); setMessages([]); setInspect(null); } refresh(); }}
            refreshKey={conversations.map(c => `${c.conversation_id}:${c.title}`).join('|')} emptyText="Your conversations appear here."
            footer={<div className="v1h-profile"><span className="mv2-avatar" aria-hidden="true">{initial(profile?.email || auth.user?.email || profile?.name || auth.user?.name)}</span><span><strong>{profile?.email || auth.user?.email || 'Local session'}</strong><small>{roleInfo(profile).label}</small></span></div>}/>}>
          <header className="v1-ask-head">
            <h1>Ask FinDoc</h1>
            <div className="v1-row v1-ask-scope">
              {scopeControls}
              {isAdmin ? <select value={routeMode} onChange={e=>setRouteMode(e.target.value)} title="Analysis engine"><option value="AUTO">Auto route</option><option value="RAG">Document RAG</option><option value="SQL">SQL Only</option><option value="HYBRID">Hybrid</option><option value="MCP">External MCP</option></select> : null}
            </div>
          </header>
          <section className="chat-card focused-chat">
            <div className="chat-head">
              <div><Sparkles size={17}/><div><strong>Financial Intelligence Assistant</strong><span>Ask one report, compare reports, or use live market data</span></div></div>
              <div className="trust-strip"><span><Database size={13}/> Numbers checked</span><span><FileSearch size={13}/> Source citations</span><span><ShieldCheck size={13}/> Guardrails</span></div>
            </div>
            <UserMemoryPanel key={profile?.sub || auth.user?.sub || 'local-demo'}/>
            <div className="chat-body" ref={chatScroll.ref} onScroll={chatScroll.onScroll}>
              {conversationLoading&&<p role="status">Loading saved analysis?</p>}
              {conversationLoadError&&<p role="alert">{conversationLoadError} <button onClick={()=>loadConversation(conversationId)}>Retry loading</button></p>}
              {messages.length === 0 && !conversationLoading ? (
                <div className="welcome welcome-r10">
                  <AskHome greeting={greetingLine()} name={firstName} starters={STARTERS} last={lastChat} recent={recentChats} onAsk={q => send(q)} onContinue={id => loadConversation(id)}/>
                  <h2>{greetingLine()}. What would you like to know?</h2>
                  <p>Stocks, mutual funds, market news, quick calculations, your portfolio, or anything in your uploaded reports.</p>
                  <div className="starter-grid">{STARTERS.map(([kind, tone, q]) => <button key={q} className={`starter tone-${tone}`} onClick={() => send(q)}><span>{kind}</span>{q}</button>)}</div>
                </div>
              ) : messages.map((m,i) => <Message onRetry={send} onBoardChoice={send} onOpenBoard={openBoard} onPinArtifact={pinFinArtifact} key={i} message={m.payload?.artifact ? {...m,payload:{...m.payload,artifact:finArtifacts.find(a=>a.artifactId===m.payload.artifact.artifactId) || m.payload.artifact}} : m} isAdmin={isAdmin} onInspect={p => {setInspect(p);setTab('sources');setInspectorOpen(true);if(isPhone())setMobileEvidence(true);}}/>)}
              {loading && <StageProgress events={stageLog} planned={["Checking"]} label="FinDoc is working"/>}
              <FinancialEvidenceChoice board={board} documents={documents} onStarted={evidenceStarted}/>
            </div>
            <div className="composer">
              <ComposerTools scopeLabel={scopeLabel} onMenu={() => setMv3Sheet('menu')} onScope={() => setMv3Sheet('scope')}/>
              <button className="attach" aria-label="Attach financial report" onClick={() => setShowUpload(true)}><Paperclip size={18}/></button>
              <button aria-label={voice.isListening?"Stop dictation":"Dictate financial question"} className={`voice-icon ${voice.isListening?'active':''}`} title={voice.isListening?'Stop dictation':'Dictate with ElevenLabs'} disabled={!voiceAvailable||loading||voice.isSpeaking} onClick={toggleDictation}>{voice.isListening?<MicOff size={18}/>:<Mic size={18}/>}</button>
              <textarea aria-label="Message FinDoc" value={input} onChange={e => setInput(e.target.value)} onKeyDown={e => {if(e.key==='Enter'&&!e.shiftKey){e.preventDefault();send();}}} placeholder={voice.isListening ? 'Listening… speak your financial question' : questionScope === 'COMPARE' ? 'Ask a comparison question across the two selected reports…' : isPhone() ? (messages.length ? 'Ask a follow-up' : 'Ask anything') : 'Ask about a stock, a fund, the news or your documents…'}/>
              <button className={`talk-fin ${voiceMode?'active':''}`} title={voiceStatusText} disabled={!active} onClick={toggleTalkMode}><Headphones size={17}/><span>{voiceMode?'End voice':'Talk to Fin'}</span></button>
              {voice.isSpeaking && <button className="voice-icon active" title="Stop Fin speaking" onClick={voice.stopSpeaking}><VolumeX size={17}/></button>}
              <button className="send" aria-label="Send message" disabled={!input.trim() || loading || conversationLoading} onClick={() => send()}><Send size={18}/></button>
            </div>
            {voice.error && <div className="voice-error">Voice: {voice.error}</div>}
            <p className="composer-disclaimer"><span className="mv3-desk-label">FinDoc is AI and can make mistakes. Check important figures before acting. Not investment advice.</span><span className="mv3-mob-label">AI can make mistakes. Not investment advice.</span></p>
          </section>
          </SplitLayout>
        </div>}
      </main>
      {workspaceView === 'assistant' && (inspectorOpen || mobileEvidence) && <aside className="inspector" aria-label="Evidence Inspector">
        <button className="inspector-close" aria-label="Close evidence panel" onClick={()=>{setInspectorOpen(false);setMobileEvidence(false);}}><X size={16}/></button>
        <button className="mobile-evidence-close" onClick={()=>setMobileEvidence(false)}>Close evidence</button>
        <div className="inspector-head"><div><PanelRight size={18}/><div><strong>Evidence Inspector</strong><span>Audit every answer</span></div></div>{inspect && isAdmin && <span className={`route-chip route-${inspect.route?.toLowerCase()}`}>{inspect.route}</span>}</div>
        <div className="tabs">
          {(isAdmin?['sources','evidence','sql','audit']:['sources','evidence']).map(t => <button key={t} className={tab===t?'active':''} onClick={()=>setTab(t)}>{t}</button>)}
        </div>
        <div className="inspector-body">
          {!inspect && <div className="empty-panel large"><FileSearch size={31}/><strong>No analysis selected</strong><p>Run a query or open an earlier analysis to inspect retrieved sources, calculations and quality checks.</p></div>}
          {inspect && tab==='sources' && <>{inspect.citations?.length ? inspect.citations.map(s => <SourceCard key={s.citation_id} source={s}/>) : <div className="empty-panel">No document citations were required for this route.</div>}</>}
          {inspect && tab==='evidence' && <>{inspect.evidence?.length ? inspect.evidence.map(e => <EvidenceCard key={e.evidence_id} item={e}/>) : <div className="empty-panel">This answer is narrative evidence only. Open Sources to inspect the retrieved passages.</div>}{inspect.handoff?.reference_id ? <ReviewStatusBox handoff={inspect.handoff} getStatus={getHandoffStatus}/> : inspect.handoff && <div className="review-box"><UserRound size={18}/><div><strong>Human review opened</strong><span>{inspect.handoff.reference_id}</span><p>{inspect.handoff.reason}</p></div></div>}</>}
          {inspect && tab==='sql' && <>{inspect.sql ? <><div className="code-label"><Table2 size={14}/> Executed read-only SQL</div><pre className="sql-block">{inspect.sql}</pre><div className="sql-results"><span>{inspect.sql_rows?.length || 0} rows returned</span>{inspect.sql_rows?.slice(0,8).map((r,i)=><code key={i}>{JSON.stringify(r)}</code>)}</div></> : <div className="empty-panel">No SQL query was used for this route.</div>}</>}
          {inspect && tab==='audit' && <AuditPanel audit={inspect.audit}/>} 
        </div>
        <div className="inspector-footer">
          <div><Clock3 size={14}/><span>Traceable response</span></div>
          <div><ShieldCheck size={14}/><span>Financial safety active</span></div>
        </div>
      </aside>}

      <FinDock workspaceView={workspaceView} modalOpen={Boolean(showUpload || showCompare || showQuality || showReviews || showArchitecture || deleteTarget)} uploading={uploading} uploadMessage={uploadJob?.message} loading={loading} statusText={statusText} selectedDocument={selectedDocument} comparison={comparison} onAsk={() => setShowQuickAsk(true)} onTalk={toggleTalkMode} active={active}/>
      {showQuickAsk && <aside className="quick-ask-drawer" role="dialog" aria-modal="true" aria-label="Ask FinDoc">
        <div className="quick-ask-head"><div><Sparkles size={18}/><div><strong>Ask FinDoc</strong><span>Context: {workspaceView==='compare' && comparison ? `${comparison.left.company} vs ${comparison.right.company}` : `${selectedDocument?.company_name || selectedDocument?.filename || 'All financial data'} · ${workspaceView}`}</span></div></div><button aria-label="Close Ask FinDoc" onClick={()=>setShowQuickAsk(false)}><X size={17}/></button></div>
        <div className="quick-ask-messages" ref={quickChatScroll.ref} onScroll={quickChatScroll.onScroll}>{messages.length===0?<div className="quick-ask-empty"><BrainCircuit size={28}/><strong>Ask about what you are viewing</strong><span>FinDoc keeps the current report/comparison context and returns traceable financial evidence.</span></div>:messages.slice(-6).map((m,i)=><Message onRetry={send} onOpenBoard={openBoard} onPinArtifact={pinFinArtifact} key={`quick-${i}`} message={m.payload?.artifact ? {...m,payload:{...m.payload,artifact:finArtifacts.find(a=>a.artifactId===m.payload.artifact.artifactId) || m.payload.artifact}} : m} isAdmin={false} onInspect={p=>{setInspect(p);setTab('sources');setShowQuickAsk(false);setWorkspaceView('assistant')}}/>) }{loading&&<div className="quick-ask-loading">{statusText||'Analyzing financial evidence…'}</div>}</div>
        <div className="quick-ask-compose"><button aria-label={voice.isListening?"Stop dictation":"Dictate financial question"} className={`voice-icon ${voice.isListening?'active':''}`} disabled={!voiceAvailable||loading||voice.isSpeaking} onClick={toggleDictation}>{voice.isListening?<MicOff size={17}/>:<Mic size={17}/>}</button><textarea aria-label="Message FinDoc" value={input} onChange={e=>setInput(e.target.value)} onKeyDown={e=>{if(e.key==='Enter'&&!e.shiftKey){e.preventDefault();send();}}} placeholder={voice.isListening?"Listening…":"Ask about this report, comparison, investment or research view…"}/><button aria-label="Send message" disabled={!input.trim()||loading} onClick={()=>send()}><Send size={18}/></button></div>
        <button className="open-full-assistant" onClick={()=>{setShowQuickAsk(false);setWorkspaceView('assistant')}}>Open full Ask FinDoc & evidence inspector <ChevronRight size={14}/></button>
      </aside>}

      {/* Mobile v3 sheets (opened only from phone controls): the composer's + menu, the document scope, saved memory. */}
      {mv3Sheet === 'menu' && <MobileSheet title="Ask FinDoc" onClose={() => setMv3Sheet(null)}>
        <div className="mv3-menu">
          <button type="button" onClick={() => { setMv3Sheet(null); setShowUpload(true); }}><Paperclip size={20} aria-hidden="true"/> Attach a report</button>
          <button type="button" onClick={() => setMv3Sheet('scope')}><FileText size={20} aria-hidden="true"/> Documents: {scopeLabel}</button>
          <button type="button" disabled={!voiceAvailable || loading || voice.isSpeaking} onClick={() => { setMv3Sheet(null); toggleDictation(); }}><Mic size={20} aria-hidden="true"/> {voice.isListening ? 'Stop dictation' : 'Dictate a question'}</button>
          <button type="button" onClick={() => { setMv3Sheet(null); newConversation(); }}><MessageSquarePlus size={20} aria-hidden="true"/> New chat</button>
          {messages.length > 0 && <button type="button" onClick={() => { setMv3Sheet(null); setMobileEvidence(true); }}><PanelRight size={20} aria-hidden="true"/> Evidence for this chat</button>}
          {conversationId && <button type="button" onClick={() => { setMv3Sheet(null); downloadAnalysisReport(conversationId).catch(e => alert(e.message)); }}><FileDown size={20} aria-hidden="true"/> Download this analysis (PDF)</button>}
          <button type="button" onClick={() => setMv3Sheet('memory')}><BrainCircuit size={20} aria-hidden="true"/> What FinDoc remembers</button>
          <button type="button" disabled={!active} onClick={() => { setMv3Sheet(null); toggleTalkMode(); }}><Headphones size={20} aria-hidden="true"/> {voiceMode ? 'End voice' : 'Talk to Fin'}</button>
        </div>
      </MobileSheet>}
      {mv3Sheet === 'scope' && <MobileSheet title="Documents for this question" onClose={() => setMv3Sheet(null)}>
        <p className="mv3-sheet-note">Smart Context uses your whole workspace; Selected Only keeps answers inside one report.</p>
        <div className="mv3-scope">{scopeControls}</div>
        <button type="button" className="mv3-sheet-done" onClick={() => setMv3Sheet(null)}>Done</button>
      </MobileSheet>}
      {mv3Sheet === 'memory' && <MobileSheet title="What FinDoc remembers" onClose={() => setMv3Sheet(null)}>
        <UserMemoryPanel key={`m-${profile?.sub || auth.user?.sub || 'local'}`} open/>
      </MobileSheet>}

      {deleteTarget && <div className="modal-backdrop" onMouseDown={()=>!deletingDocument&&setDeleteTarget(null)}><div className="delete-kb-modal" onMouseDown={e=>e.stopPropagation()}><div className="delete-kb-icon"><Trash2 size={22}/></div><h2>Delete knowledge base?</h2><p><strong>{deleteTarget.filename}</strong></p><span>This permanently removes the file, its pages, the figures and risks FinDoc read from it, and its search index. Earlier answers keep their history.</span>{deleteError&&<div className="delete-kb-error">{deleteError}</div>}<div className="delete-kb-actions"><button className="secondary" disabled={deletingDocument} onClick={()=>setDeleteTarget(null)}>Cancel</button><button className="danger" disabled={deletingDocument} onClick={removeDocument}>{deletingDocument?'Deleting…':'Delete knowledge base'}</button></div></div></div>}
      {showUpload && <div className="modal-backdrop" onMouseDown={()=>!uploading&&setShowUpload(false)}><div className="upload-modal" onMouseDown={e=>e.stopPropagation()}><button className="modal-close" onClick={()=>!uploading&&setShowUpload(false)} title={uploading?'Ingestion continues in the background':'Close'}><X size={18}/></button><div className="upload-icon"><Upload size={24}/></div><h2>Ingest financial document</h2><p>Your report is added to your private financial workspace with independently traceable document evidence.</p>{lastUpload && !uploading ? <div className="ingestion-success"><CheckCircle2 size={26}/><strong>{lastUpload.ingestion_warnings?.length ? 'Ready with quality notes' : 'Ready for analysis'}</strong><div className="pipeline-list completed">{ingestionStages.map(x=><span className="done" key={x.id}>✓ {x.label}</span>)}</div><small>{lastUpload.page_count ? `${lastUpload.page_count} pages read · ` : ''}{lastUpload.structured?.metrics || 0} metrics · {lastUpload.structured?.segments || 0} segments</small>{lastUpload.ingestion_warnings?.length>0&&<div className="ingestion-warning">{lastUpload.ingestion_warnings.map((w,i)=><span key={i}>⚠ {w}</span>)}</div>}<button onClick={()=>{setShowUpload(false);setLastUpload(null);setUploadJob(null);setUploadError('')}}>Open analysis workspace</button></div> : uploadError ? <div className="ingestion-error"><X size={25}/><strong>Ingestion needs attention</strong><p>{uploadError}</p><button onClick={()=>{setUploadError('');setUploadJob(null);fileRef.current?.click()}}>Choose file again</button>
      {uploadJob?.job_id && <button onClick={async()=>{
        try { await retryIngestion(uploadJob.job_id); setUploadError(''); setUploading(true);
          const done=await waitForIngestionJob(uploadJob.job_id,job=>setUploadJob(job));
          setLastUpload(done.result);setUploading(false);await refresh(); }
        catch(e){setUploadError(e.message);setUploading(false)}
      }}>Retry saved upload</button>}</div> : <><div className="drop-zone" onClick={()=>!uploading&&fileRef.current?.click()}><FileText size={27}/><strong>{uploading?'Building financial intelligence workspace…':'Choose a financial file'}</strong><span>{uploading ? (uploadJob?.message || 'FinDoc is processing the document on the backend.') : 'LlamaParse multimodal → table-aware hierarchy → hybrid retrieval → normalized metrics → deterministic calculations'}</span></div>{uploading&&<><div className="ingestion-progress-head"><span>{uploadJob?.message || 'Processing…'}</span><strong>{Math.max(0,Math.min(100,Number(uploadJob?.progress||0)))}%{uploadStartedAt ? ` · ${Math.max(0,Math.floor((Date.now()-uploadStartedAt)/1000))}s` : ''}</strong></div><div className="ingestion-progress"><i style={{width:`${Math.max(2,Math.min(100,Number(uploadJob?.progress||0)))}%`}}/></div><div className="pipeline-list running">{ingestionStages.map((x,i)=>{const current=ingestionStageIndex(uploadJob?.stage);const done=i<current||uploadJob?.stage==='complete';const activeStage=i===current&&uploadJob?.stage!=='complete';return <span className={done?'done':activeStage?'active':'pending'} key={x.id}>{done?'✓':activeStage?'●':'○'} {x.label}</span>})}</div><div className="ingestion-note"><Clock3 size={13}/><span>LlamaParse Agentic is a cloud parsing job and may take a few minutes for table-heavy PDFs. You may refresh FinDoc — this job is persisted and progress monitoring will resume automatically.</span></div></>}</>}<input ref={fileRef} type="file" hidden accept=".pdf,.docx,.xlsx,.xls,.csv,.txt,.md,.png,.jpg,.jpeg,.webp" onChange={e=>{const f=e.target.files?.[0];e.target.value='';handleUpload(f)}}/></div></div>}
      {showQuality && isReviewer && <QualityLab data={evalData} health={health} mcpStatus={mcpStatus} operations={operations} onClose={()=>setShowQuality(false)}/>}
      {showReviews && isReviewer && <ReviewCenter items={handoffs} onClose={()=>setShowReviews(false)} onUpdate={async(id,status,note)=>{await updateHandoff(id,status,note); await refresh();}}/>}
      {showCompare && <ComparisonLab documents={documents} data={comparison} loading={comparisonLoading} onClose={()=>setShowCompare(false)} onCompare={runComparison} onUpload={handleComparisonUpload}/>}
      {addDoc && <AddDocumentDialog initialFiles={addDoc.files} onClose={()=>setAddDoc(null)} onAsk={openReportChat}
        onOpenReports={id=>{setAddDoc(null);if(id)setSelectedDocumentId(id);setWorkspaceView('dashboard');}}
        onUploaded={id=>{refresh();if(addDoc.attach&&id){setSelectedDocumentId(id);setQuestionScope('AUTO');}}}/>}
      <MobileTabBar view={workspaceView} onChange={v => { setMobileNavigation(false); setWorkspaceView(v); }}/>
      {chartClose}
      {showArchitecture && isAdmin && <ArchitectureModal health={health} mcpStatus={mcpStatus} auth={auth} operations={operations} evalData={evalData} adminSummary={adminSummary} handoffs={handoffs} onClose={()=>setShowArchitecture(false)}/>}
    </div>
  );
}
