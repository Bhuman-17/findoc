import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react';
import useFinActivity from './useFinActivity';
import useFinVoice from '../voice/useFinVoice';

const FinContext = createContext(null);

/** Mounted once for the entire authenticated application, not by workspace page. */
export function FinProvider({ children }) {
  const {finActivity,beginFinOperation,updateFinOperation,finishFinOperation}=useFinActivity();
  const finMood=finActivity.mood;
  const voiceOperations=useRef({});
  const [voiceMode, setVoiceMode] = useState(false);
  const [voiceAvailable, setVoiceAvailable] = useState(false);
  const [voiceStatusText, setVoiceStatusText] = useState('Checking voice service…');
  // null = automatic (expanded on Ask FinDoc, minimized elsewhere); true/false = the user's remembered choice.
  const [finMinimized, setFinMinimizedState] = useState(() => {
    try { const v = window.localStorage.getItem('findoc.fin.minimized'); return v === null ? null : v === '1'; } catch { return null; }
  });
  const setFinMinimized = useCallback(value => setFinMinimizedState(current => {
    const next = typeof value === 'function' ? value(current) : value;
    try { window.localStorage.setItem('findoc.fin.minimized', next ? '1' : '0'); } catch { /* private mode */ }
    return next;
  }), []);
  const [selectedFinMetric, setSelectedFinMetric] = useState(null);
  const [workspaceContext, setWorkspaceContext] = useState({ version: 2, page: 'dashboard', contextRevision: 0 });
  const revisionRef = useRef(0);
  const sendRef = useRef(null);
  const setInputRef = useRef(null);
  const voiceSubmitTimer = useRef(null);
  const talkModeRef = useRef(false);
  useEffect(() => { talkModeRef.current = voiceMode; }, [voiceMode]);
  useEffect(() => () => clearTimeout(voiceSubmitTimer.current), []);
  const listeningChange=useCallback(active=>{
    if(active && !voiceOperations.current.microphone) voiceOperations.current.microphone=beginFinOperation('microphone','listening');
    if(!active && voiceOperations.current.microphone){finishFinOperation('microphone',voiceOperations.current.microphone,{mood:'neutral',label:'Microphone stopped'},{settleMs:0});delete voiceOperations.current.microphone;}
  },[beginFinOperation,finishFinOperation]);
  const speakingChange=useCallback(active=>{
    if(active && !voiceOperations.current.speech) voiceOperations.current.speech=beginFinOperation('speech','speaking');
    if(!active && voiceOperations.current.speech){finishFinOperation('speech',voiceOperations.current.speech,{mood:'neutral',label:'Playback ended'},{settleMs:0});delete voiceOperations.current.speech;}
  },[beginFinOperation,finishFinOperation]);
  const voice = useFinVoice({
    onPartial: text => { if (text) { setInputRef.current?.(text); } },
    onCommitted: text => {
      if (!text?.trim()) return;
      setInputRef.current?.(text.trim());
      if (talkModeRef.current) {
        clearTimeout(voiceSubmitTimer.current);
        voiceSubmitTimer.current = setTimeout(() => sendRef.current?.(text.trim()), 850);
      }
    },
    onListeningChange:listeningChange,
    onSpeakingChange:speakingChange,
  });
  const publishContext = useCallback(snapshot => {
    revisionRef.current += 1;
    setWorkspaceContext({ ...snapshot, version: 2, contextRevision: revisionRef.current, updatedAt: Date.now() });
  }, []);
  const value = useMemo(() => ({
    finMood, finActivity, beginFinOperation, updateFinOperation, finishFinOperation, voice, voiceMode, setVoiceMode, voiceAvailable, setVoiceAvailable,
    voiceStatusText, setVoiceStatusText, finMinimized, setFinMinimized, selectedFinMetric,
    setSelectedFinMetric, workspaceContext, publishContext, sendRef, setInputRef,
    voiceSubmitTimer, talkModeRef,
  }), [finMood, finActivity, beginFinOperation, updateFinOperation, finishFinOperation, voice, voiceMode, voiceAvailable, voiceStatusText, finMinimized,
       selectedFinMetric, workspaceContext, publishContext]);
  return <FinContext.Provider value={value}>{children}</FinContext.Provider>;
}

export function useFin() {
  const context = useContext(FinContext);
  if (!context) throw new Error('FinProvider is required');
  return context;
}
