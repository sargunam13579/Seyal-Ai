import { useRef, useState, useCallback, useEffect, useMemo } from 'react';
import { getAccessTokenSafe } from '../../services/supabase';
import {
  extractVisemeFramesFromPcm,
  SILENT_VISEME,
  VisemeScheduler,
  type VisemeFrame,
} from './viseme';

export interface LiveToolEvent {
  phase: 'start' | 'done';
  name: string;
  args?: Record<string, unknown>;
  output?: string;
  success?: boolean;
}

export interface UseGeminiLiveVoiceOptions {
  recognitionLangRef: React.MutableRefObject<string>;
  bargeInEnabledRef: React.MutableRefObject<boolean>;
  selectedVoiceNameRef: React.MutableRefObject<string>;
  onSpeakingStateChange: (speaking: boolean) => void;
  onConnectedMode?: (mode: 'native' | 'browser') => void;
  onInputTranscript?: (text: string) => void;
  onOutputTranscript?: (text: string) => void;
  onToolEvent?: (ev: LiveToolEvent) => void;
  onFallbackToOffline: (reason: string) => void;
}

export function useGeminiLiveVoice(options: UseGeminiLiveVoiceOptions) {
  const {
    recognitionLangRef,
    bargeInEnabledRef,
    selectedVoiceNameRef,
    onSpeakingStateChange,
    onConnectedMode,
    onInputTranscript,
    onOutputTranscript,
    onToolEvent,
    onFallbackToOffline,
  } = options;

  const callbacksRef = useRef({
    onSpeakingStateChange,
    onConnectedMode,
    onInputTranscript,
    onOutputTranscript,
    onToolEvent,
    onFallbackToOffline,
  });
  useEffect(() => {
    callbacksRef.current = {
      onSpeakingStateChange,
      onConnectedMode,
      onInputTranscript,
      onOutputTranscript,
      onToolEvent,
      onFallbackToOffline,
    };
  });

  const liveWsRef = useRef<WebSocket | null>(null);
  const pingIntervalRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const reconnectTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const speakingGuardTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const reconnectAttemptRef = useRef<number>(0);
  const connectLiveRef = useRef<() => Promise<void>>(async () => {});
  const audioCtxRef = useRef<AudioContext | null>(null);
  const nextPlayTimeRef = useRef<number>(0);
  const activeSourcesRef = useRef<Set<AudioBufferSourceNode>>(new Set());
  const turnCompleteRef = useRef<boolean>(false);
  const isLiveSpeakingRef = useRef<boolean>(false);
  const receivedConnectedRef = useRef<boolean>(false);
  const manualCloseRef = useRef<boolean>(false);
  const visemeSchedulerRef = useRef<VisemeScheduler>(new VisemeScheduler());
  const audioModeRef = useRef<'native' | 'browser'>('browser');
  const nativeMicLevelRef = useRef<number>(0);
  const nativeVisemeRef = useRef<VisemeFrame>(SILENT_VISEME);

  // Unlock suspended AudioContext on the very first user gesture
  useEffect(() => {
    const unlock = () => {
      if (audioCtxRef.current && audioCtxRef.current.state === 'suspended') {
        audioCtxRef.current.resume().catch(() => {});
      }
    };
    window.addEventListener('pointerdown', unlock, { passive: true });
    window.addEventListener('keydown', unlock, { passive: true });
    return () => {
      window.removeEventListener('pointerdown', unlock);
      window.removeEventListener('keydown', unlock);
    };
  }, []);

  const [isLiveConnected, setIsLiveConnected] = useState<boolean>(false);
  const [liveModel, setLiveModel] = useState<string | null>(null);

  const ensurePlaybackCtx = useCallback((): AudioContext | null => {
    if (typeof window === 'undefined') return null;
    const AudioCtxCtor = window.AudioContext || (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
    if (!AudioCtxCtor) return null;
    if (!audioCtxRef.current || audioCtxRef.current.state === 'closed') {
      try {
        audioCtxRef.current = new AudioCtxCtor({ sampleRate: 24000 });
      } catch {
        audioCtxRef.current = new AudioCtxCtor();
      }
      nextPlayTimeRef.current = 0;
    }
    if (audioCtxRef.current.state === 'suspended') {
      audioCtxRef.current.resume().catch(() => {});
    }
    return audioCtxRef.current;
  }, []);

  const setSpeakingFlag = useCallback((speaking: boolean) => {
    if (isLiveSpeakingRef.current !== speaking) {
      isLiveSpeakingRef.current = speaking;
      callbacksRef.current.onSpeakingStateChange(speaking);
      const ws = liveWsRef.current;
      if (ws && ws.readyState === WebSocket.OPEN) {
        try {
          ws.send(JSON.stringify({ type: 'assistant_speaking', status: speaking }));
        } catch {
          // ignore
        }
      }
    }
  }, []);

  const flushPlayback = useCallback(() => {
    if (speakingGuardTimerRef.current) {
      clearTimeout(speakingGuardTimerRef.current);
      speakingGuardTimerRef.current = null;
    }
    activeSourcesRef.current.forEach((node) => {
      try {
        node.onended = null;
        node.stop();
        node.disconnect();
      } catch {
        // ignore
      }
    });
    activeSourcesRef.current.clear();
    visemeSchedulerRef.current.clear();
    nextPlayTimeRef.current = 0;
    turnCompleteRef.current = false;
    setSpeakingFlag(false);
  }, [setSpeakingFlag]);

  const getLiveViseme = useCallback((): VisemeFrame => {
    if (!isLiveSpeakingRef.current) {
      return SILENT_VISEME;
    }
    if (audioModeRef.current === 'native') {
      return nativeVisemeRef.current;
    }
    if (!audioCtxRef.current) {
      return SILENT_VISEME;
    }
    return visemeSchedulerRef.current.sample(audioCtxRef.current.currentTime) ?? SILENT_VISEME;
  }, []);

  const getNativeMicLevel = useCallback((): number => nativeMicLevelRef.current, []);

  const sendMute = useCallback((muted: boolean) => {
    const ws = liveWsRef.current;
    if (muted) {
      nativeMicLevelRef.current = 0;
    }
    if (ws && ws.readyState === WebSocket.OPEN) {
      try {
        ws.send(JSON.stringify({ type: 'mute', status: muted }));
      } catch {
        // ignore
      }
    }
  }, []);

  const enqueuePcm24k = useCallback(
    (bufferData: ArrayBuffer) => {
      const ctx = ensurePlaybackCtx();
      if (!ctx || bufferData.byteLength < 2) return;

      const sampleCount = Math.floor(bufferData.byteLength / 2);
      const int16 = new Int16Array(bufferData, 0, sampleCount);
      const float32 = new Float32Array(sampleCount);
      for (let i = 0; i < sampleCount; i++) {
        float32[i] = int16[i] / 32768;
      }

      const audioBuf = ctx.createBuffer(1, sampleCount, 24000);
      audioBuf.copyToChannel(float32, 0);

      const src = ctx.createBufferSource();
      src.buffer = audioBuf;
      src.connect(ctx.destination);

      const now = ctx.currentTime;
      const startAt = Math.max(now + 0.02, nextPlayTimeRef.current);
      nextPlayTimeRef.current = startAt + audioBuf.duration;

      // Feed real-time 20ms lip-sync frames anchored to exact speaker playback time
      visemeSchedulerRef.current.push(extractVisemeFramesFromPcm(float32, 24000, 20), startAt, 0.02);

      activeSourcesRef.current.add(src);
      turnCompleteRef.current = false;
      setSpeakingFlag(true);

      // Safety watchdog: never let a suspended AudioContext trap half-duplex speaking=true forever
      const remainingMs = Math.max(0, (nextPlayTimeRef.current - ctx.currentTime) * 1000);
      if (speakingGuardTimerRef.current) clearTimeout(speakingGuardTimerRef.current);
      speakingGuardTimerRef.current = setTimeout(() => {
        speakingGuardTimerRef.current = null;
        if (
          ctx.state === 'suspended' ||
          (turnCompleteRef.current && activeSourcesRef.current.size > 0)
        ) {
          flushPlayback();
        } else if (activeSourcesRef.current.size === 0) {
          setSpeakingFlag(false);
        }
      }, Math.max(1500, remainingMs + 1200));

      src.onended = () => {
        activeSourcesRef.current.delete(src);
        try {
          src.disconnect();
        } catch {
          // ignore
        }
        if (activeSourcesRef.current.size === 0 && turnCompleteRef.current) {
          if (speakingGuardTimerRef.current) {
            clearTimeout(speakingGuardTimerRef.current);
            speakingGuardTimerRef.current = null;
          }
          nextPlayTimeRef.current = 0;
          setSpeakingFlag(false);
        }
      };

      try {
        src.start(startAt);
      } catch {
        activeSourcesRef.current.delete(src);
      }
    },
    [ensurePlaybackCtx, flushPlayback, setSpeakingFlag]
  );

  const disconnectLive = useCallback(() => {
    manualCloseRef.current = true;
    receivedConnectedRef.current = false;
    reconnectAttemptRef.current = 0;
    if (reconnectTimerRef.current) {
      clearTimeout(reconnectTimerRef.current);
      reconnectTimerRef.current = null;
    }
    if (pingIntervalRef.current) {
      clearInterval(pingIntervalRef.current);
      pingIntervalRef.current = null;
    }
    flushPlayback();
    const ws = liveWsRef.current;
    liveWsRef.current = null;
    if (ws) {
      try {
        ws.onopen = null;
        ws.onmessage = null;
        ws.onerror = null;
        ws.onclose = null;
        if (ws.readyState === WebSocket.OPEN || ws.readyState === WebSocket.CONNECTING) {
          ws.close();
        }
      } catch {
        // ignore
      }
    }
    setIsLiveConnected(false);
    setLiveModel(null);
  }, [flushPlayback]);

  const sendPcmChunk = useCallback((pcm16: Int16Array): boolean => {
    const ws = liveWsRef.current;
    if (ws && ws.readyState === WebSocket.OPEN) {
      try {
        ws.send(pcm16.buffer as ArrayBuffer);
        return true;
      } catch {
        return false;
      }
    }
    return false;
  }, []);

  const sendTextTurn = useCallback((text: string): boolean => {
    const cleaned = text.trim();
    const ws = liveWsRef.current;
    if (!cleaned || !ws || ws.readyState !== WebSocket.OPEN) return false;
    try {
      ws.send(JSON.stringify({ type: 'text', text: cleaned }));
      return true;
    } catch {
      return false;
    }
  }, []);

  const sendConfig = useCallback((language: string, interruptEnabled?: boolean) => {
    const ws = liveWsRef.current;
    if (!ws || ws.readyState !== WebSocket.OPEN) return;
    try {
      const payload: Record<string, unknown> = { type: 'config', language };
      if (typeof interruptEnabled === 'boolean') {
        payload.interrupt_enabled = interruptEnabled;
      }
      ws.send(JSON.stringify(payload));
    } catch {
      // ignore
    }
  }, []);

  const sendInterrupt = useCallback(() => {
    const ws = liveWsRef.current;
    if (audioModeRef.current === 'native' && ws && ws.readyState === WebSocket.OPEN) {
      try {
        ws.send(JSON.stringify({ type: 'interrupt' }));
      } catch {
        // ignore
      }
    }
    nativeVisemeRef.current = SILENT_VISEME;
    flushPlayback();
  }, [flushPlayback]);

  const connectLive = useCallback(async () => {
    if (
      liveWsRef.current &&
      (liveWsRef.current.readyState === WebSocket.OPEN ||
        liveWsRef.current.readyState === WebSocket.CONNECTING)
    ) {
      return;
    }

    manualCloseRef.current = false;
    receivedConnectedRef.current = false;

    let wsUrl = 'ws://127.0.0.1:8000/api/voice/live';
    if (typeof window !== 'undefined') {
      if (window.location.protocol === 'file:' || Boolean((window as { electronAPI?: unknown }).electronAPI)) {
        wsUrl = 'ws://127.0.0.1:8000/api/voice/live';
      } else if (window.location.port === '5173') {
        const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
        const host = window.location.hostname || 'localhost';
        wsUrl = `${proto}//${host}:8000/api/voice/live`;
      } else {
        const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
        const host = window.location.hostname || 'localhost';
        const portPart = window.location.port ? `:${window.location.port}` : '';
        wsUrl = `${proto}//${host}${portPart}/api/voice/live`;
      }
    }

    const params = new URLSearchParams();
    params.set('voice', selectedVoiceNameRef.current || 'Aoede');
    params.set('language', recognitionLangRef.current || 'auto');
    params.set('interrupt_enabled', String(Boolean(bargeInEnabledRef.current)));
    params.set('audio_mode', 'native');

    const accessToken = await getAccessTokenSafe().catch(() => null);
    if (accessToken) {
      params.set('token', accessToken);
    }

    const fullUrl = `${wsUrl}?${params.toString()}`;
    let ws: WebSocket;
    try {
      ws = new WebSocket(fullUrl);
    } catch (err) {
      callbacksRef.current.onFallbackToOffline(String(err));
      return;
    }
    ws.binaryType = 'arraybuffer';
    liveWsRef.current = ws;

    ws.onopen = () => {
      if (pingIntervalRef.current) clearInterval(pingIntervalRef.current);
      pingIntervalRef.current = setInterval(() => {
        if (ws.readyState === WebSocket.OPEN) {
          try {
            ws.send(JSON.stringify({ type: 'ping' }));
          } catch {
            // ignore
          }
        }
      }, 15000);
    };

    ws.onmessage = (event) => {
      if (event.data instanceof ArrayBuffer) {
        enqueuePcm24k(event.data);
        return;
      }
      if (typeof event.data !== 'string') return;
      try {
        const msg = JSON.parse(event.data);
        if (msg.event === 'live_connected') {
          receivedConnectedRef.current = true;
          reconnectAttemptRef.current = 0;
          const mode: 'native' | 'browser' = msg.audio_mode === 'native' ? 'native' : 'browser';
          audioModeRef.current = mode;
          setIsLiveConnected(true);
          setLiveModel(typeof msg.model === 'string' ? msg.model : null);
          if (mode === 'browser') {
            ensurePlaybackCtx();
          }
          callbacksRef.current.onConnectedMode?.(mode);
        } else if (msg.event === 'audio_telemetry') {
          if (typeof msg.mic === 'number') {
            nativeMicLevelRef.current = msg.mic;
          }
          if (msg.viseme && typeof msg.viseme === 'object') {
            nativeVisemeRef.current = {
              level: Number(msg.viseme.level) || 0,
              openness: Number(msg.viseme.openness) || 0,
              width: typeof msg.viseme.width === 'number' ? msg.viseme.width : 0.5,
            };
          }
          if (typeof msg.speaking === 'boolean') {
            setSpeakingFlag(msg.speaking);
          }
        } else if (msg.event === 'live_fallback') {
          receivedConnectedRef.current = false;
          disconnectLive();
          callbacksRef.current.onFallbackToOffline(String(msg.reason || 'Live engine unavailable'));
        } else if (msg.event === 'live_interrupted') {
          flushPlayback();
        } else if (msg.event === 'input_transcript' && msg.text) {
          callbacksRef.current.onInputTranscript?.(String(msg.text));
        } else if (msg.event === 'output_transcript' && msg.text) {
          callbacksRef.current.onOutputTranscript?.(String(msg.text));
        } else if (msg.event === 'turn_complete') {
          turnCompleteRef.current = true;
          if (
            activeSourcesRef.current.size === 0 ||
            audioCtxRef.current?.state === 'suspended'
          ) {
            flushPlayback();
          }
        } else if (msg.event === 'tool_start') {
          callbacksRef.current.onToolEvent?.({
            phase: 'start',
            name: String(msg.name || 'tool'),
            args: msg.args && typeof msg.args === 'object' ? msg.args : undefined,
          });
        } else if (msg.event === 'tool_done') {
          callbacksRef.current.onToolEvent?.({
            phase: 'done',
            name: String(msg.name || 'tool'),
            success: Boolean(msg.success),
            output: typeof msg.output === 'string' ? msg.output : undefined,
          });
        }
      } catch {
        // ignore non-JSON frames
      }
    };

    ws.onerror = () => {
      if (!manualCloseRef.current && !receivedConnectedRef.current) {
        disconnectLive();
        callbacksRef.current.onFallbackToOffline('WebSocket handshake failed');
      }
    };

    ws.onclose = () => {
      if (pingIntervalRef.current) {
        clearInterval(pingIntervalRef.current);
        pingIntervalRef.current = null;
      }
      liveWsRef.current = null;
      const wasConnected = receivedConnectedRef.current;
      setIsLiveConnected(false);
      setLiveModel(null);
      flushPlayback();
      if (manualCloseRef.current) {
        return;
      }
      if (wasConnected && reconnectAttemptRef.current < 3) {
        reconnectAttemptRef.current += 1;
        const delayMs = reconnectAttemptRef.current * 1200;
        console.warn(`[GEMINI LIVE] Stream closed; reconnecting (${reconnectAttemptRef.current}/3) in ${delayMs}ms...`);
        if (reconnectTimerRef.current) clearTimeout(reconnectTimerRef.current);
        reconnectTimerRef.current = setTimeout(() => {
          reconnectTimerRef.current = null;
          if (!manualCloseRef.current) {
            void connectLiveRef.current();
          }
        }, delayMs);
        return;
      }
      callbacksRef.current.onFallbackToOffline('Live voice stream closed unexpectedly');
    };
  }, [
    bargeInEnabledRef,
    disconnectLive,
    enqueuePcm24k,
    ensurePlaybackCtx,
    flushPlayback,
    recognitionLangRef,
    selectedVoiceNameRef,
  ]);

  useEffect(() => {
    connectLiveRef.current = connectLive;
  }, [connectLive]);

  useEffect(() => {
    return () => {
      disconnectLive();
      if (audioCtxRef.current && audioCtxRef.current.state !== 'closed') {
        try {
          audioCtxRef.current.close();
        } catch {
          // ignore
        }
        audioCtxRef.current = null;
      }
    };
  }, [disconnectLive]);

  return useMemo(
    () => ({
      liveWsRef,
      audioModeRef,
      isLiveConnected,
      liveModel,
      isLiveSpeakingRef,
      connectLive,
      disconnectLive,
      sendPcmChunk,
      sendTextTurn,
      sendConfig,
      sendMute,
      flushPlayback,
      sendInterrupt,
      getLiveViseme,
      getNativeMicLevel,
    }),
    [
      isLiveConnected,
      liveModel,
      connectLive,
      disconnectLive,
      sendPcmChunk,
      sendTextTurn,
      sendConfig,
      sendMute,
      flushPlayback,
      sendInterrupt,
      getLiveViseme,
      getNativeMicLevel,
    ]
  );
}
