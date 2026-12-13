import { useCallback, useEffect, useRef, useState } from 'react';
import { CommitStrategy, useScribe } from '@elevenlabs/react';
import { getScribeToken, synthesizeSpeech } from '../services/api';
import { SCRIBE_LANGUAGE_CODE, scribeOptions } from './voiceLanguage.mjs';

// FinDoc voice keeps the financial brain inside FinDoc. ElevenLabs is used for
// realtime transcription and natural speech only; the normal /api/query/stream
// pipeline still performs routing, RAG/SQL/MCP, verification and citations.
export default function useFinVoice({ onPartial, onCommitted, onListeningChange, onSpeakingChange } = {}) {
  const [isSpeaking, setIsSpeaking] = useState(false);
  const [audioLevel, setAudioLevel] = useState(0);
  const [error, setError] = useState('');
  const audioRef = useRef(null);
  const objectUrlRef = useRef('');
  const rafRef = useRef(0);
  const contextRef = useRef(null);
  const sourceRef = useRef(null);
  const analyserRef = useRef(null);

  const scribe = useScribe(scribeOptions({
    modelId: 'scribe_v2_realtime',
    // VAD is required for hands-free Talk to Fin: a short natural pause commits
    // the utterance, which is then routed through the normal FinDoc backend.
    commitStrategy: CommitStrategy.VAD,
    vadSilenceThresholdSecs: 0.75,
    vadThreshold: 0.45,
    minSpeechDurationMs: 120,
    minSilenceDurationMs: 350,
    onPartialTranscript: data => onPartial?.(data?.text || ''),
    onCommittedTranscript: data => onCommitted?.(data?.text || ''),
    onError: event => setError(event?.message || 'Voice transcription failed'),
  }));

  const isListening = Boolean(scribe.isConnected);

  useEffect(() => { onListeningChange?.(isListening); }, [isListening, onListeningChange]);
  useEffect(() => { onSpeakingChange?.(isSpeaking); }, [isSpeaking, onSpeakingChange]);

  const startListening = useCallback(async () => {
    setError('');
    if (scribe.isConnected) return;
    try {
      if (!navigator.mediaDevices?.getUserMedia) throw new Error('Microphone access requires HTTPS or localhost and a supported browser.');
      // Probe permission without retaining a second active microphone stream.
      const permissionStream = await navigator.mediaDevices.getUserMedia({ audio: true });
      permissionStream.getTracks().forEach(track => track.stop());
      scribe.clearTranscripts?.();
      const { token } = await getScribeToken();
      await scribe.connect({
        token,
        languageCode: SCRIBE_LANGUAGE_CODE,
        microphone: { echoCancellation: true, noiseSuppression: true },
      });
    } catch (err) {
      setError(err?.message || 'Could not start the microphone');
      throw err;
    }
  }, [scribe]);

  const stopListening = useCallback(async () => {
    try { await scribe.disconnect(); } catch {}
  }, [scribe]);

  const stopSpeaking = useCallback(() => {
    cancelAnimationFrame(rafRef.current);
    if (audioRef.current) { audioRef.current.pause(); audioRef.current.currentTime = 0; }
    try { sourceRef.current?.disconnect(); } catch {}
    try { analyserRef.current?.disconnect(); } catch {}
    if (objectUrlRef.current) URL.revokeObjectURL(objectUrlRef.current);
    objectUrlRef.current = '';
    setAudioLevel(0);
    setIsSpeaking(false);
  }, []);

  const speak = useCallback(async text => {
    if (!String(text || '').trim()) return;
    stopSpeaking();
    setError('');
    try {
      const blob = await synthesizeSpeech(text);
      const url = URL.createObjectURL(blob);
      objectUrlRef.current = url;
      const audio = new Audio(url);
      audio.crossOrigin = 'anonymous';
      audioRef.current = audio;

      const AudioCtx = window.AudioContext || window.webkitAudioContext;
      const ctx = contextRef.current || (AudioCtx ? new AudioCtx() : null);
      contextRef.current = ctx;
      if (ctx) {
        if (ctx.state === 'suspended') await ctx.resume();
        const source = ctx.createMediaElementSource(audio);
        const analyser = ctx.createAnalyser();
        analyser.fftSize = 256;
        source.connect(analyser); analyser.connect(ctx.destination);
        sourceRef.current = source; analyserRef.current = analyser;
        const bins = new Uint8Array(analyser.frequencyBinCount);
        const sample = () => {
          if (!audioRef.current || audioRef.current.paused || audioRef.current.ended) return;
          analyser.getByteFrequencyData(bins);
          const avg = bins.reduce((a,b)=>a+b,0) / Math.max(1,bins.length) / 255;
          setAudioLevel(Math.min(1, avg * 2.1));
          rafRef.current = requestAnimationFrame(sample);
        };
        audio.addEventListener('play', sample, { once: true });
      }
      audio.onended = stopSpeaking;
      audio.onerror = () => { setError('Audio playback failed'); stopSpeaking(); };
      await audio.play();
      setIsSpeaking(true);
    } catch (err) {
      setError(err?.message || 'Fin could not speak this answer');
      stopSpeaking();
      throw err;
    }
  }, [stopSpeaking]);

  useEffect(() => () => { stopSpeaking(); try { scribe.disconnect(); } catch {} }, []); // eslint-disable-line react-hooks/exhaustive-deps

  return {
    isListening, isSpeaking, audioLevel, error,
    partialTranscript: scribe.partialTranscript || '',
    committedTranscripts: scribe.committedTranscripts || [],
    startListening, stopListening, speak, stopSpeaking,
  };
}
