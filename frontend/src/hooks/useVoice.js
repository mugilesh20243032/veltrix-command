import { useState, useRef, useCallback, useEffect } from 'react';
import { api, API_BASE } from '../services/api';
import { WS_BASE } from '../services/websocket';
import { authHeaders, withToken } from '../services/config';
import { browserVoiceFor, displayNameFor } from '../services/catalogStore';

export function cleanTextForSpeech(text) {
  if (!text) return '';
  let cleaned = String(text);
  cleaned = cleaned.replace(/\[emotion:\s*[^\]]+\]/gi, '');
  cleaned = cleaned.replace(/\*\*(Memory Retrieval|Task Dispatcher|System Health Audit|Tool Execution|Agent Search)( Output)?:?\*\*/gi, '');
  cleaned = cleaned.replace(/(Memory Retrieval Output|Task Dispatcher Output|System Health Audit Output|Tool Execution Output):?/gi, '');
  cleaned = cleaned.replace(/Tool Execution Outputs:[\s\S]*/gi, '');
  cleaned = cleaned.replace(/\*\*(.*?)\*\*/g, '$1');
  cleaned = cleaned.replace(/\*(.*?)\*/g, '$1');
  cleaned = cleaned.replace(/__(.*?)__/g, '$1');
  cleaned = cleaned.replace(/_(.*?)_/g, '$1');
  cleaned = cleaned.replace(/^#+\s+/gm, '');
  cleaned = cleaned.replace(/^\s*[\*\-\+]\s+/gm, '');
  cleaned = cleaned.replace(/\[([^\]]+)\]\([^)]+\)/g, '$1');
  cleaned = cleaned.replace(/`([^`]+)`/g, '$1');
  cleaned = cleaned.replace(/```[\s\S]*?```/g, '');
  cleaned = cleaned.replace(/[#*`_~<>{}\[\]\\]/g, '');
  cleaned = cleaned.replace(/\s+/g, ' ').trim();
  return cleaned;
}

export function splitSpeechChunks(text) {
  if (!text) return [];
  const clean = cleanTextForSpeech(text);
  if (!clean) return [];
  const rawMatches = clean.match(/[^.!?]+[.!?]+|\S+[^.!?]*$/g) || [clean];
  const chunks = [];
  for (const raw of rawMatches) {
    const trimmed = raw.trim();
    if (!trimmed) continue;
    if (chunks.length > 0 && (trimmed.length < 25 || chunks[chunks.length - 1].length < 25)) {
      chunks[chunks.length - 1] += ' ' + trimmed;
    } else {
      chunks.push(trimmed);
    }
  }
  return chunks.length > 0 ? chunks : [clean];
}

export function selectAgentVoice(agentKey = 'maya') {
  if (typeof window === 'undefined' || !('speechSynthesis' in window)) return null;
  const voices = window.speechSynthesis.getVoices();
  if (!voices || voices.length === 0) return null;

  const profile = browserVoiceFor(agentKey);
  const isFemale = profile.gender === 'female';
  const maleNames = ['guy', 'david', 'christopher', 'eric', 'mark', 'george', 'stefan', 'paul', 'james'];
  const femaleNames = ['zira', 'jenny', 'aria', 'sarah', 'ana', 'samantha', 'victoria', 'karen', 'catherine', 'hazel', 'susan', 'female'];

  const matched = voices.find(v => {
    const name = v.name.toLowerCase();
    const keywordMatch = profile.voiceKeywords.some(k => name.includes(k));
    if (!keywordMatch) return false;
    if (isFemale) {
      return !maleNames.some(m => name.includes(m)) && (femaleNames.some(f => name.includes(f)) || !name.includes('male'));
    } else {
      return maleNames.some(m => name.includes(m)) && !femaleNames.some(f => name.includes(f) && !name.includes('male'));
    }
  });

  if (matched) return { voice: matched, pitch: profile.pitch, rate: profile.rate, gender: profile.gender };

  const fallback = voices.find(v => {
    const name = v.name.toLowerCase();
    return isFemale ? !maleNames.some(m => name.includes(m)) : !femaleNames.some(f => name.includes(f));
  }) || voices[0];

  return { voice: fallback, pitch: profile.pitch, rate: profile.rate, gender: profile.gender };
}

export function useVoice({ hasGpu = false, onAfterProcess } = {}) {
  const [sessionId, setSessionId] = useState(() => `sess_${Math.random().toString(36).substring(2, 10)}`);
  const [connectedAgent, setConnectedAgent] = useState('maya');
  const [activeSpeaker, setActiveSpeaker] = useState('maya');
  
  // Voice & VAD States:
  // voiceState: 'idle' | 'listening' | 'speech_detected' | 'reasoning' | 'executing' | 'speaking' | 'error'
  // vadState: 'IDLE' | 'LISTENING' | 'SPEECH_DETECTED' | 'SPEECH_ACTIVE' | 'ENDPOINT_PENDING' | 'FINALIZING'
  const [voiceState, setVoiceState] = useState('idle');
  const [vadState, setVadState] = useState('IDLE');
  const [audioLevel, setAudioLevel] = useState(0); // 0.0 to 1.0 real-time reactive energy
  const [pipelineStage, setPipelineStage] = useState(1);
  const [pendingApproval, setPendingApproval] = useState(null); // { query, sttMetadata, approvals: [{tool,label,kind,prompt,preview}] }
  const [liveCaption, setLiveCaption] = useState('VELTRIX Command Console ready for voice instructions.');
  const [highlightWordIdx, setHighlightWordIdx] = useState(-1);
  const [messages, setMessages] = useState([]);
  const [recommendedAgents, setRecommendedAgents] = useState([]);
  const [isAutoListenActive, setIsAutoListenActive] = useState(false);

  // Real Faster-Whisper STT trace metadata directly from backend
  const [sttTrace, setSttTrace] = useState({
    raw: null,
    normalized: null,
    model: null,
    device: null,
    compute_type: null,
    processing_ms: null,
    confidence_score: null
  });

  // Audio Capture & WebSocket Streaming Refs
  const wsRef = useRef(null);
  const mediaStreamRef = useRef(null);
  const mediaRecorderRef = useRef(null);
  const audioContextRef = useRef(null);
  const vadIntervalRef = useRef(null);

  // VAD State Machine Refs
  const vadStateRef = useRef('IDLE');
  const noiseFloorRef = useRef(14.0);
  const noiseFloorSamplesRef = useRef([]);
  const noiseFloorCalibratedRef = useRef(false);
  const speechStartTimeRef = useRef(0);
  const lastSpeechTimeRef = useRef(0);
  const silenceStartTimeRef = useRef(0);
  const sessionStartTimeRef = useRef(0);
  const hasConfirmedSpeechRef = useRef(false);
  const ttsCooldownUntilRef = useRef(0);

  // Speech Output Refs
  const isSpeakingRef = useRef(false);
  const audioPlayerRef = useRef(null);
  const playbackIdRef = useRef(0);
  const isAutoListenRef = useRef(false);
  const isProcessingRef = useRef(false);
  const startListeningLoopRef = useRef(null);

  useEffect(() => {
    if (typeof window !== 'undefined' && 'speechSynthesis' in window) {
      window.speechSynthesis.getVoices();
    }
  }, []);

  // Unlocks browser autoplay restriction during user click gesture with an ephemeral silent buffer
  const primeAudioPlayer = useCallback(() => {
    if (typeof window === 'undefined') return;
    try {
      const dummy = new Audio('data:audio/wav;base64,UklGRigAAABXQVZFZm10IBIAAAABAAEARKwAAIhYAQACABAAAABkYXRhAgAAAAEA');
      const p = dummy.play();
      if (p && typeof p.catch === 'function') {
        p.catch(() => {});
      }
    } catch (e) {}
  }, []);

  // Resource cleanup helper for microphone, audio context, and MediaRecorder
  const cleanupRecording = useCallback(() => {
    if (vadIntervalRef.current) {
      clearInterval(vadIntervalRef.current);
      vadIntervalRef.current = null;
    }
    if (mediaRecorderRef.current) {
      try {
        if (mediaRecorderRef.current.state !== 'inactive') {
          mediaRecorderRef.current.stop();
        }
      } catch (e) {}
      mediaRecorderRef.current = null;
    }
    if (mediaStreamRef.current) {
      try {
        mediaStreamRef.current.getTracks().forEach(track => {
          track.stop();
        });
      } catch (e) {}
      mediaStreamRef.current = null;
    }
    if (audioContextRef.current) {
      try {
        if (audioContextRef.current.state !== 'closed') {
          audioContextRef.current.close().catch(() => {});
        }
      } catch (e) {}
      audioContextRef.current = null;
    }
    setAudioLevel(0);
  }, []);

  const stopSpeaking = useCallback(() => {
    playbackIdRef.current++;
    ttsCooldownUntilRef.current = Date.now() + 400;
    if (typeof window !== 'undefined' && 'speechSynthesis' in window) {
      window.speechSynthesis.cancel();
    }
    if (audioPlayerRef.current) {
      try {
        audioPlayerRef.current.pause();
        audioPlayerRef.current.currentTime = 0;
        audioPlayerRef.current.removeAttribute('src');
        audioPlayerRef.current.load();
      } catch (e) {}
      audioPlayerRef.current = null;
    }
    setVoiceState('idle');
    setVadState('IDLE');
    vadStateRef.current = 'IDLE';
    setHighlightWordIdx(-1);
    isSpeakingRef.current = false;
    isProcessingRef.current = false;
  }, []);

  const handleSpeechEnd = useCallback(() => {
    setVoiceState('idle');
    setVadState('IDLE');
    vadStateRef.current = 'IDLE';
    setHighlightWordIdx(-1);
    isSpeakingRef.current = false;
    isProcessingRef.current = false;
    ttsCooldownUntilRef.current = Date.now() + 500; // 500ms acoustic echo suppression cooldown

    if (audioPlayerRef.current) {
      try {
        audioPlayerRef.current.pause();
        audioPlayerRef.current.removeAttribute('src');
        audioPlayerRef.current.load();
      } catch (e) {}
      audioPlayerRef.current = null;
    }

    // Auto-resume microphone listening after agent finishes speaking if continuous mode is active
    if (isAutoListenRef.current) {
      setTimeout(() => {
        if (isAutoListenRef.current && !isSpeakingRef.current && !isProcessingRef.current) {
          if (startListeningLoopRef.current) {
            startListeningLoopRef.current();
          }
        }
      }, 550);
    }
  }, []);

  const fallbackSpeechSynthesis = useCallback((clean, speakerKey) => {
    if (typeof window === 'undefined' || !('speechSynthesis' in window)) {
      handleSpeechEnd();
      return;
    }
    const utterance = new SpeechSynthesisUtterance(clean);
    const voiceObj = selectAgentVoice(speakerKey);
    if (voiceObj) {
      if (voiceObj.voice) utterance.voice = voiceObj.voice;
      utterance.pitch = voiceObj.pitch;
      utterance.rate = voiceObj.rate;
    }

    utterance.onboundary = (e) => {
      if (e.name === 'word') {
        const charIdx = e.charIndex;
        const upToChar = clean.substring(0, charIdx);
        const wordIdx = upToChar.trim().split(/\s+/).length - 1;
        setHighlightWordIdx(Math.max(0, wordIdx));
      }
    };

    utterance.onend = () => {
      handleSpeechEnd();
    };

    utterance.onerror = () => {
      handleSpeechEnd();
    };

    window.speechSynthesis.speak(utterance);
  }, [handleSpeechEnd]);

  const speakText = useCallback(async (text, speakerKey = 'maya', emotion = null) => {
    if (typeof window === 'undefined') return;
    const currentPlaybackId = ++playbackIdRef.current;

    if ('speechSynthesis' in window) {
      window.speechSynthesis.cancel();
    }
    if (audioPlayerRef.current) {
      try {
        audioPlayerRef.current.pause();
      } catch (e) {}
      audioPlayerRef.current = null;
    }

    const clean = cleanTextForSpeech(text);
    if (!clean) {
      handleSpeechEnd();
      return;
    }

    // Echo Protection: Mute/pause mic recording while TTS is playing to avoid acoustic feedback
    cleanupRecording();
    vadStateRef.current = 'IDLE';
    setVadState('IDLE');
    if (wsRef.current && wsRef.current.readyState === WebSocket.OPEN) {
      try {
        wsRef.current.send(JSON.stringify({ action: "reset" }));
      } catch (e) {}
    }

    setLiveCaption(clean);
    setActiveSpeaker(speakerKey);
    setVoiceState('executing');
    setPipelineStage(5);
    isSpeakingRef.current = true;

    console.log(`🎙️ [VOICE] Requesting Edge-TTS neural speech for ${speakerKey} (emotion: ${emotion || 'default'}): "${clean}"`);

    try {
      const resp = await fetch(`${API_BASE}/api/voice/synthesize`, {
        method: 'POST',
        headers: authHeaders({ 'Content-Type': 'application/json' }),
        body: JSON.stringify({ 
          text: clean, 
          agent_key: speakerKey,
          emotion: emotion || undefined
        })
      });

      if (playbackIdRef.current !== currentPlaybackId) return;

      if (resp.ok && resp.headers.get('content-type')?.includes('audio')) {
        const blob = await resp.blob();
        if (playbackIdRef.current !== currentPlaybackId) return;

        const audioUrl = URL.createObjectURL(blob);
        let audio = audioPlayerRef.current;
        if (!audio) {
          audio = new Audio();
          audio.preload = 'auto';
          audioPlayerRef.current = audio;
        }

        audio.src = audioUrl;
        audio.volume = 1.0;
        audio.muted = false;

        audio.onplay = () => {
          console.log(`🔊 [VOICE] Full neural audio playback started for ${speakerKey}`);
          setVoiceState('speaking');
          setPipelineStage(6);
          isSpeakingRef.current = true;
        };

        audio.onended = () => {
          console.log(`✅ [VOICE] Audio playback finished completely for ${speakerKey}`);
          URL.revokeObjectURL(audioUrl);
          handleSpeechEnd();
        };

        audio.onerror = (err) => {
          console.warn('⚠️ [VOICE] Audio playback error, falling back:', err);
          URL.revokeObjectURL(audioUrl);
          fallbackSpeechSynthesis(clean, speakerKey);
        };

        try {
          await audio.play();
          return;
        } catch (playErr) {
          console.warn('⚠️ [VOICE] audio.play() rejected, falling back to Web Speech:', playErr);
          URL.revokeObjectURL(audioUrl);
          fallbackSpeechSynthesis(clean, speakerKey);
          return;
        }
      } else {
        console.warn('⚠️ [VOICE] Edge-TTS response not audio, falling back to Web Speech');
      }
    } catch (e) {
      console.warn('⚠️ [VOICE] Edge-TTS synthesis offline, using Web Speech fallback:', e);
    }

    if (playbackIdRef.current === currentPlaybackId) {
      fallbackSpeechSynthesis(clean, speakerKey);
    }
  }, [cleanupRecording, fallbackSpeechSynthesis, handleSpeechEnd]);

  // Finalizes recording and signals Faster-Whisper to transcribe buffered audio
  const finalizeRecording = useCallback(() => {
    vadStateRef.current = 'FINALIZING';
    setVadState('FINALIZING');
    cleanupRecording();

    if (wsRef.current && wsRef.current.readyState === WebSocket.OPEN) {
      console.log('🎙️ [VOICE] Finalizing recording stream, requesting Faster-Whisper transcription...');
      setVoiceState('reasoning');
      setPipelineStage(2);
      setLiveCaption('Transcribing speech with local Faster-Whisper...');
      wsRef.current.send(JSON.stringify({
        action: 'finalize',
        session_id: sessionId
      }));
    } else {
      setVoiceState('idle');
      setVadState('IDLE');
      vadStateRef.current = 'IDLE';
    }
  }, [cleanupRecording, sessionId]);

  const handleProcessInput = useCallback(async (transcriptText, sttMetadata = null, options = {}) => {
    primeAudioPlayer();
    if (!transcriptText || !transcriptText.trim()) return;
    const query = transcriptText.trim();

    // Immediately stop current audio playback and active microphone
    stopSpeaking();
    cleanupRecording();

    isProcessingRef.current = true;
    setVoiceState('reasoning');
    setVadState('IDLE');
    vadStateRef.current = 'IDLE';
    setPipelineStage(3);

    // If real Faster-Whisper metadata was passed from WebSocket, apply it immediately
    if (sttMetadata) {
      setSttTrace({
        raw: sttMetadata.raw_transcript || query,
        normalized: sttMetadata.normalized_transcript || query,
        model: sttMetadata.model || null,
        device: sttMetadata.device || null,
        compute_type: sttMetadata.compute_type || null,
        processing_ms: sttMetadata.processing_ms !== undefined ? sttMetadata.processing_ms : null,
        confidence_score: sttMetadata.confidence_score !== undefined ? sttMetadata.confidence_score : null
      });
    }

    // The run id is chosen here so the live event stream can be matched to this message before the reply arrives.
    const runId = `run_${(globalThis.crypto?.randomUUID?.() || `${Date.now()}${Math.random().toString(16).slice(2)}`).replace(/-/g, '').slice(0, 20)}`;
    if (!options.resend) setMessages(prev => [...prev, { role: 'user', text: query, runId }]);
    setPendingApproval(null);

    try {
      setPipelineStage(4);
      const rawTranscript = sttMetadata?.raw_transcript || query;
      const data = await api.converse(query, sessionId, connectedAgent, rawTranscript, runId, options.approvedTools);

      // Tools that did not run because they need the user's say-so: ask, and re-send with their approval if given.
      if (Array.isArray(data.approvals_required) && data.approvals_required.length > 0) {
        setPendingApproval({ query, sttMetadata, approvals: data.approvals_required });
      }

      // If invoked via manual keyboard text typing, reflect manual input in trace
      if (!sttMetadata) {
        setSttTrace({
          raw: data.raw_transcript || query,
          normalized: data.normalized_transcript || data.normalized_query || query,
          interpreted_request: data.interpreted_request || null,
          model: 'Manual Text Input',
          device: 'client',
          compute_type: 'n/a',
          processing_ms: 0,
          confidence_score: 1.0
        });
      } else {
        setSttTrace(prev => ({
          ...prev,
          raw: data.raw_transcript || prev.raw,
          normalized: data.normalized_transcript || prev.normalized,
          interpreted_request: data.interpreted_request || null,
        }));
      }

      // speaker_key is who wrote the reply. routed_to can name a specialist Maya is only recommending, and treating that as the
      // speaker labelled Maya's third-person suggestion as Byte and connected the user before they accepted.
      const rawTarget = data.speaker_key || data.routed_to || data.speaker || connectedAgent;
      const targetAgent = (typeof rawTarget === 'object' && rawTarget ? (rawTarget.agent_key || rawTarget.name) : String(rawTarget || 'maya')).toLowerCase();
      if (targetAgent !== connectedAgent) {
        setConnectedAgent(targetAgent);
      }

      if (data.recommended_agents && Array.isArray(data.recommended_agents)) {
        setRecommendedAgents(data.recommended_agents);
      }

      if (data.tools_ran && data.tools_ran.length > 0) {
        setPipelineStage(5);
        setVoiceState('executing');
        await new Promise(r => setTimeout(r, 250));
      }

      const rawReply = data.message;
      let replyText = typeof rawReply === 'string' ? rawReply : (rawReply ? (typeof rawReply === 'object' ? JSON.stringify(rawReply) : String(rawReply)) : "Instruction received.");
      replyText = replyText.replace(/\[emotion:\s*[^\]]+\]/gi, '').trim();
      setMessages(prev => [...prev, { role: 'assistant', agent: targetAgent, text: replyText, runId: data.run_id || runId }]);

      isProcessingRef.current = false;
      const detectedEmotion = data.emotion || null;
      speakText(replyText, targetAgent, detectedEmotion);

      if (onAfterProcess) {
        onAfterProcess();
      }

    } catch (err) {
      console.error('[useVoice] Conversation process error:', err);
      isProcessingRef.current = false;
      setVoiceState('error');
      const errorMsg = "Unable to connect to VELTRIX agent runtime.";
      setMessages(prev => [...prev, { role: 'assistant', agent: connectedAgent, text: errorMsg }]);
      speakText(errorMsg, connectedAgent);
    }
  }, [sessionId, connectedAgent, speakText, cleanupRecording, onAfterProcess, primeAudioPlayer, stopSpeaking]);

  /** The user's answer to an approval request. Approve re-sends the same request with those tools approved. */
  const resolveApproval = useCallback(async (approve) => {
    const pending = pendingApproval;
    if (!pending) return;
    setPendingApproval(null);
    const names = pending.approvals.map((a) => a.label).join(', ');
    if (!approve) {
      setMessages((prev) => [...prev, { role: 'system', text: `Denied: ${names}. Nothing was run.` }]);
      return;
    }
    setMessages((prev) => [...prev, { role: 'system', text: `Approved: ${names}` }]);
    await handleProcessInput(pending.query, pending.sttMetadata, { approvedTools: pending.approvals.map((a) => a.tool), resend: true });
  }, [pendingApproval, handleProcessInput]);

  const stopListeningLoop = useCallback(() => {
    isAutoListenRef.current = false;
    setIsAutoListenActive(false);
    cleanupRecording();
    if (wsRef.current) {
      try {
        if (wsRef.current.readyState === WebSocket.OPEN) {
          wsRef.current.send(JSON.stringify({ action: "reset" }));
        }
        wsRef.current.close();
      } catch (e) {}
      wsRef.current = null;
    }
    setVoiceState('idle');
    setVadState('IDLE');
    vadStateRef.current = 'IDLE';
    setLiveCaption('Voice input paused. Tap microphone to start.');
  }, [cleanupRecording]);

  const startListeningLoop = useCallback(async () => {
    // 1. Audio feedback safety: do not start if already speaking or processing
    if (isSpeakingRef.current || isProcessingRef.current) {
      return;
    }

    // Cooldown check for residual room reverberations post-TTS
    if (Date.now() < ttsCooldownUntilRef.current) {
      const waitMs = ttsCooldownUntilRef.current - Date.now();
      setTimeout(() => {
        if (!isSpeakingRef.current && !isProcessingRef.current && isAutoListenRef.current) {
          startListeningLoop();
        }
      }, waitMs);
      return;
    }

    // Clean up any stale recording and WebSocket instances
    cleanupRecording();
    if (wsRef.current) {
      try {
        wsRef.current.close();
      } catch (e) {}
      wsRef.current = null;
    }

    // Validate browser microphone capability
    if (typeof navigator === 'undefined' || !navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      setVoiceState('error');
      setVadState('IDLE');
      vadStateRef.current = 'IDLE';
      setLiveCaption('Microphone API unavailable. HTTPS or supported browser required.');
      return;
    }

    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true
        }
      });
      mediaStreamRef.current = stream;

      // Connect real WebSocket to /api/voice/stream
      const wsUrl = `${WS_BASE}/api/voice/stream`;
      console.log(`🎙️ [VOICE] Connecting to Faster-Whisper STT stream: ${wsUrl}`);
      const ws = new WebSocket(withToken(wsUrl));
      ws.binaryType = 'arraybuffer';
      wsRef.current = ws;

      let isConnected = false;
      const pendingChunks = [];

      ws.onopen = () => {
        isConnected = true;
        console.log('✅ [VOICE] WebSocket connected to Faster-Whisper stream');
        while (pendingChunks.length > 0) {
          const chunk = pendingChunks.shift();
          if (ws.readyState === WebSocket.OPEN) {
            ws.send(chunk);
          }
        }
      };

      ws.onmessage = (e) => {
        try {
          const msg = JSON.parse(e.data);
          if (msg.type === 'final_transcript') {
            console.log('📝 [VOICE] Received Faster-Whisper final transcript:', msg);
            
            // Record real STT metadata from backend
            setSttTrace({
              raw: msg.raw_transcript || null,
              normalized: msg.normalized_transcript || null,
              model: msg.model || null,
              device: msg.device || null,
              compute_type: msg.compute_type || null,
              processing_ms: msg.processing_ms !== undefined ? msg.processing_ms : null,
              confidence_score: msg.confidence_score !== undefined ? msg.confidence_score : null
            });

            const rawText = (msg.raw_transcript || '').trim();
            const normalizedText = (msg.normalized_transcript || rawText).trim();
            const isRejected = msg.status === 'rejected' || !normalizedText;

            // WHISPER SAFETY FILTER: Reject silence hallucinations or zero speech cleanly
            if (isRejected) {
              console.log(`🛡️ [VOICE] Whisper transcript rejected (${msg.reason || 'no_speech'}). Safeguarding Maya.`);
              setLiveCaption('No speech detected. Listening...');
              setVoiceState('listening');
              setVadState('LISTENING');
              vadStateRef.current = 'LISTENING';
              setPipelineStage(1);

              if (isAutoListenRef.current && !isSpeakingRef.current && !isProcessingRef.current) {
                setTimeout(() => {
                  if (isAutoListenRef.current && !isSpeakingRef.current && !isProcessingRef.current) {
                    startListeningLoopRef.current?.();
                  }
                }, 400);
              }
              return;
            }

            setLiveCaption(normalizedText);
            handleProcessInput(normalizedText, msg);

          } else if (msg.type === 'error') {
            console.error('❌ [VOICE] Faster-Whisper STT error:', msg.message);
            setVoiceState('error');
            setVadState('IDLE');
            vadStateRef.current = 'IDLE';
            setLiveCaption(msg.message || 'STT transcription error');
          }
        } catch (parseErr) {
          console.warn('[VOICE] WebSocket parse error:', parseErr);
        }
      };

      ws.onerror = (err) => {
        console.error('❌ [VOICE] WebSocket error:', err);
        setVoiceState('error');
        setVadState('IDLE');
        vadStateRef.current = 'IDLE';
        setLiveCaption('Voice stream connection error');
      };

      ws.onclose = () => {
        console.log('🔒 [VOICE] WebSocket stream closed');
      };

      // Select supported audio MIME container
      let mimeType = 'audio/webm;codecs=opus';
      if (typeof MediaRecorder !== 'undefined') {
        if (!MediaRecorder.isTypeSupported('audio/webm;codecs=opus')) {
          mimeType = MediaRecorder.isTypeSupported('audio/webm') 
            ? 'audio/webm' 
            : (MediaRecorder.isTypeSupported('audio/ogg') ? 'audio/ogg' : '');
        }
      }

      const recorderOptions = mimeType ? { mimeType } : undefined;
      const recorder = new MediaRecorder(stream, recorderOptions);
      mediaRecorderRef.current = recorder;

      recorder.ondataavailable = async (e) => {
        if (e.data && e.data.size > 0) {
          const buffer = await e.data.arrayBuffer();
          if (ws.readyState === WebSocket.OPEN) {
            ws.send(buffer);
          } else if (!isConnected) {
            pendingChunks.push(buffer);
          }
        }
      };

      // Stream binary chunks every 250ms
      recorder.start(250);

      // Initialize state machine to LISTENING
      setVoiceState('listening');
      setVadState('LISTENING');
      vadStateRef.current = 'LISTENING';
      setPipelineStage(1);
      setLiveCaption('Listening... (Streaming audio to Faster-Whisper)');
      isAutoListenRef.current = true;
      setIsAutoListenActive(true);

      // Reset VAD state variables
      noiseFloorSamplesRef.current = [];
      noiseFloorCalibratedRef.current = false;
      noiseFloorRef.current = 14.0;
      speechStartTimeRef.current = 0;
      lastSpeechTimeRef.current = 0;
      silenceStartTimeRef.current = 0;
      sessionStartTimeRef.current = Date.now();
      hasConfirmedSpeechRef.current = false;

      // =========================================================================
      // ADVANCED 6-STATE WEB AUDIO VAD ENGINE
      // States: IDLE -> LISTENING -> SPEECH_DETECTED -> SPEECH_ACTIVE -> ENDPOINT_PENDING -> FINALIZING
      // =========================================================================
      try {
        const AudioContextClass = window.AudioContext || window.webkitAudioContext;
        if (AudioContextClass) {
          const audioCtx = new AudioContextClass();
          audioContextRef.current = audioCtx;
          const source = audioCtx.createMediaStreamSource(stream);
          const analyser = audioCtx.createAnalyser();
          analyser.fftSize = 512;
          analyser.smoothingTimeConstant = 0.2;
          source.connect(analyser);

          const dataArray = new Uint8Array(analyser.frequencyBinCount);

          // Sample at 50ms intervals (20 Hz analysis rate)
          vadIntervalRef.current = setInterval(() => {
            if (isSpeakingRef.current || isProcessingRef.current) {
              return;
            }

            analyser.getByteFrequencyData(dataArray);

            // Calculate voice band energy (bins 1 to 40 correspond to ~85Hz to ~3500Hz)
            let voiceBandSum = 0;
            const voiceBins = Math.min(40, dataArray.length);
            for (let i = 1; i < voiceBins; i++) {
              voiceBandSum += dataArray[i];
            }
            const currentEnergy = voiceBandSum / (voiceBins - 1);

            const now = Date.now();

            // 1. Dynamic Noise Floor Calibration (First 400ms = 8 samples)
            if (!noiseFloorCalibratedRef.current) {
              noiseFloorSamplesRef.current.push(currentEnergy);
              if (noiseFloorSamplesRef.current.length >= 8) {
                const avgFloor = noiseFloorSamplesRef.current.reduce((a, b) => a + b, 0) / noiseFloorSamplesRef.current.length;
                // Bound dynamic noise floor to sensible limits [6.0, 32.0]
                noiseFloorRef.current = Math.min(32.0, Math.max(6.0, avgFloor));
                noiseFloorCalibratedRef.current = true;
                console.log(`🎙️ [VAD] Dynamic noise floor calibrated: ${noiseFloorRef.current.toFixed(1)}`);
              }
            } else if (vadStateRef.current === 'LISTENING') {
              // Slow background ambient noise tracking (leaky integrator)
              if (currentEnergy < noiseFloorRef.current * 1.5) {
                noiseFloorRef.current = noiseFloorRef.current * 0.96 + currentEnergy * 0.04;
              }
            }

            // Real-Time Audio Level calculation (0.0 to 1.0) for reactive organic waveform
            const dynamicFloor = noiseFloorRef.current;
            const effectiveLevel = Math.min(1.0, Math.max(0.0, (currentEnergy - dynamicFloor) / 45.0));
            setAudioLevel(effectiveLevel);

            // Dynamic Thresholds relative to measured noise floor
            const speechMargin = 12.0;
            const speechThreshold = Math.max(14.0, dynamicFloor + speechMargin);
            const speechHoldThreshold = Math.max(10.0, speechThreshold * 0.72); // Hysteresis hold
            const minSpeechDurationMs = 250; // Sustained speech requirement (filters clicks/taps)
            const silenceHangoverMs = 1400; // Tolerates natural pauses like "Hey Maya ... what's my GPU temp?"

            const currentState = vadStateRef.current;

            switch (currentState) {
              case 'LISTENING':
                if (currentEnergy > speechThreshold) {
                  // Potential speech onset
                  vadStateRef.current = 'SPEECH_DETECTED';
                  setVadState('SPEECH_DETECTED');
                  setVoiceState('speech_detected');
                  speechStartTimeRef.current = now;
                  console.log(`🎙️ [VAD] Energy (${currentEnergy.toFixed(1)}) > threshold (${speechThreshold.toFixed(1)}). State -> SPEECH_DETECTED`);
                } else {
                  // Check 20s overall inactivity timeout
                  if (now - sessionStartTimeRef.current > 20000 && !hasConfirmedSpeechRef.current) {
                    console.log('🎤 [VAD] Inactivity timeout. Stopping microphone.');
                    cleanupRecording();
                    setVoiceState('idle');
                    setVadState('IDLE');
                    vadStateRef.current = 'IDLE';
                    setLiveCaption('Microphone timed out. Tap to speak.');
                    if (wsRef.current && wsRef.current.readyState === WebSocket.OPEN) {
                      wsRef.current.close();
                    }
                  }
                }
                break;

              case 'SPEECH_DETECTED':
                if (currentEnergy >= speechHoldThreshold) {
                  const speechDuration = now - speechStartTimeRef.current;
                  if (speechDuration >= minSpeechDurationMs) {
                    // Confirmed sustained speech! Not a transient click or pop
                    vadStateRef.current = 'SPEECH_ACTIVE';
                    setVadState('SPEECH_ACTIVE');
                    setVoiceState('speech_detected');
                    lastSpeechTimeRef.current = now;
                    hasConfirmedSpeechRef.current = true;
                    console.log(`🎙️ [VAD] Sustained speech confirmed (${speechDuration}ms). State -> SPEECH_ACTIVE`);
                  }
                } else {
                  // Energy dropped below hold threshold before 250ms: transient noise/click rejected!
                  vadStateRef.current = 'LISTENING';
                  setVadState('LISTENING');
                  setVoiceState('listening');
                  console.log(`🎙️ [VAD] Transient noise rejected (< ${minSpeechDurationMs}ms). Returning to LISTENING`);
                }
                break;

              case 'SPEECH_ACTIVE':
                if (currentEnergy >= speechHoldThreshold) {
                  lastSpeechTimeRef.current = now;
                } else {
                  // Energy dropped below threshold: enter ENDPOINT_PENDING (hangover active)
                  vadStateRef.current = 'ENDPOINT_PENDING';
                  setVadState('ENDPOINT_PENDING');
                  silenceStartTimeRef.current = now;
                  console.log(`🎙️ [VAD] Energy dipped below hold threshold. State -> ENDPOINT_PENDING (hangover: ${silenceHangoverMs}ms)`);
                }
                break;

              case 'ENDPOINT_PENDING':
                if (currentEnergy >= speechThreshold) {
                  // User resumed speaking within the pause window!
                  vadStateRef.current = 'SPEECH_ACTIVE';
                  setVadState('SPEECH_ACTIVE');
                  lastSpeechTimeRef.current = now;
                  console.log(`🎙️ [VAD] Natural pause bridged: speech resumed! Returning to SPEECH_ACTIVE`);
                } else {
                  const silenceElapsed = now - silenceStartTimeRef.current;
                  if (silenceElapsed >= silenceHangoverMs) {
                    // Speech finished! Transition to FINALIZING
                    console.log(`🎤 [VAD] Natural sentence end detected (${silenceElapsed}ms silence). Finalizing audio stream.`);
                    vadStateRef.current = 'FINALIZING';
                    setVadState('FINALIZING');
                    finalizeRecording();
                  }
                }
                break;

              case 'FINALIZING':
              case 'IDLE':
              default:
                break;
            }
          }, 50);
        }
      } catch (vadErr) {
        console.warn('⚠️ [VOICE] Web Audio VAD initialization skipped:', vadErr);
      }

    } catch (err) {
      console.error('❌ [VOICE] Microphone initialization failed:', err);
      cleanupRecording();
      setVoiceState('error');
      setVadState('IDLE');
      vadStateRef.current = 'IDLE';
      setLiveCaption('Microphone permission denied or device not found.');
    }
  }, [cleanupRecording, finalizeRecording, handleProcessInput]);

  startListeningLoopRef.current = startListeningLoop;

  const toggleListening = useCallback(() => {
    primeAudioPlayer();
    if (voiceState === 'listening' || voiceState === 'speech_detected') {
      finalizeRecording();
    } else if (isAutoListenRef.current && voiceState !== 'idle') {
      stopListeningLoop();
    } else {
      startListeningLoop();
    }
  }, [primeAudioPlayer, voiceState, finalizeRecording, stopListeningLoop, startListeningLoop]);

  const switchAgentHandoff = useCallback(async (agentKey) => {
    const isObj = typeof agentKey === 'object' && agentKey !== null;
    const rawKey = isObj ? (agentKey.agent_key || agentKey.name || agentKey.key) : agentKey;
    const key = String(rawKey || 'maya').toLowerCase();
    const handoffId = isObj ? agentKey.pending_handoff_id : undefined;

    setConnectedAgent(key);
    setActiveSpeaker(key);

    try {
      // 1. Accept a pending specialist handoff, but only if the backend actually has one for this agent.
      //    (Connecting directly from the agent grid has nothing pending; calling accept there is a 404.)
      let pending = null;
      try {
        const res = await api.getPendingHandoff(sessionId);
        pending = res && res.pending_handoff ? res.pending_handoff : null;
      } catch (_) { /* no pending-handoff info: fall through to the plain agent sync below */ }
      const acceptable = pending && (!pending.target_agent || String(pending.target_agent).toLowerCase() === key);
      const handoffRes = acceptable
        ? await api.acceptHandoff(sessionId, key, handoffId || pending.handoff_id)
        : null;
      if (handoffRes && handoffRes.message) {
        setMessages(prev => [
          ...prev,
          { role: 'system', text: `Handoff: Connected to ${displayNameFor(key)}` },
          { role: 'assistant', text: handoffRes.message, speaker: handoffRes.speaker || key }
        ]);
        speakText(handoffRes.message, key);
        return;
      }
    } catch (err) {
      console.info('[useVoice] Handoff acceptance failed, syncing active agent instead:', err.message);
    }

    // Fallback: simple agent sync
    api.setConnectedAgent(sessionId, key).catch((err) => {
      console.warn('[useVoice] Failed to sync connected agent to backend:', err);
    });
    // the name, never the routing key: "Connected to DEV" was spelled out and "echo" was read as Echo instead of Ethan
    const name = displayNameFor(key);
    const greeting = `Hi, I'm ${name}. How can I help you?`;
    setMessages(prev => [...prev, { role: 'system', text: `Handoff: Connected to ${name}` }]);
    speakText(greeting, key);
  }, [sessionId, speakText]);

  const handleResetSession = useCallback(async () => {
    stopSpeaking();
    stopListeningLoop();
    try {
      const data = await api.resetSession(sessionId);
      if (data && data.new_session_id) {
        setSessionId(data.new_session_id);
      }
    } catch (e) {
      setSessionId(`sess_${Math.random().toString(36).substring(2, 10)}`);
    }
    setConnectedAgent('maya');
    setActiveSpeaker('maya');
    setMessages([]);
    setLiveCaption('Session reset. Maya is ready for instructions.');
    setVoiceState('idle');
    setVadState('IDLE');
    vadStateRef.current = 'IDLE';
    setAudioLevel(0);
    setSttTrace({
      raw: null,
      normalized: null,
      model: null,
      device: null,
      compute_type: null,
      processing_ms: null,
      confidence_score: null
    });
  }, [sessionId, stopSpeaking, stopListeningLoop]);

  // Clean up all resources on unmount
  useEffect(() => {
    return () => {
      cleanupRecording();
      if (wsRef.current) {
        try { wsRef.current.close(); } catch (e) {}
        wsRef.current = null;
      }
      stopSpeaking();
    };
  }, [cleanupRecording, stopSpeaking]);

  return {
    sessionId,
    connectedAgent,
    activeSpeaker,
    voiceState,
    vadState,
    audioLevel,
    pipelineStage,
    pendingApproval,
    resolveApproval,
    liveCaption,
    highlightWordIdx,
    messages,
    sttTrace,
    recommendedAgents,
    isAutoListenActive,
    toggleListening,
    stopSpeaking,
    handleProcessInput,
    switchAgentHandoff,
    handleResetSession
  };
}
