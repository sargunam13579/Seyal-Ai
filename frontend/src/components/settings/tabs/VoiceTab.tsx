import React, { useState, useEffect, useRef, useMemo, useCallback } from 'react';
import { AlertCircle, CheckCircle2 } from 'lucide-react';
import { useVoice } from '../../../context/VoiceContext';
import { api } from '../../../services/api';
import {
  VOICE_PRESETS,
  VoiceStudioHeader,
  VoicePresentationHero,
  VoiceQuickPickerGrid,
  MicrophoneTesterCard,
  SpeechCadenceCard,
  ConversationalModesCard,
  ClapLaunchCard,
} from './voice';
import type { VoicePreset } from './voice';

export const VoiceTab: React.FC = () => {
  const {
    autoVoiceResponse,
    setAutoVoiceResponse,
    selectedVoiceName,
    setSelectedVoiceName,
    speechSpeed,
    setSpeechSpeed,
    isSpeaking,
    stopSpeaking,
    speakInstant,
    recognitionLang,
    setRecognitionLang,
    autoListen,
    setAutoListen,
    bargeInEnabled,
    setBargeInEnabled,
    selectedAudioInputId,
    setSelectedAudioInputId,
  } = useVoice();

  const [activeCategory, setActiveCategory] = useState<'all' | 'tamil' | 'global' | 'indian'>('all');
  const [playingVoiceId, setPlayingVoiceId] = useState<string | null>(null);
  const [isMicTesting, setIsMicTesting] = useState(false);
  const [micVolume, setMicVolume] = useState(0);
  const [micDeviceLabel, setMicDeviceLabel] = useState<string | null>(null);
  const [micError, setMicError] = useState<string | null>(null);
  const [toast, setToast] = useState<{ type: 'success' | 'error'; message: string } | null>(null);

  // Audio analyser references for live mic meter
  const audioContextRef = useRef<AudioContext | null>(null);
  const analyserRef = useRef<AnalyserNode | null>(null);
  const micStreamRef = useRef<MediaStream | null>(null);
  const animFrameRef = useRef<number | null>(null);
  const speedDebounceRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const toastTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const showToast = useCallback((type: 'success' | 'error', message: string) => {
    setToast({ type, message });
    if (toastTimerRef.current) clearTimeout(toastTimerRef.current);
    toastTimerRef.current = setTimeout(() => setToast(null), 2600);
  }, []);

  const persistVoiceConfig = useCallback(
    async (
      patch: Parameters<typeof api.updateVoiceConfig>[0],
      successMessage?: string
    ) => {
      try {
        await api.updateVoiceConfig(patch);
        if (successMessage) showToast('success', successMessage);
      } catch (err: any) {
        const detail = err?.response?.data?.detail || err?.message || 'Failed to save voice setting';
        showToast('error', String(detail));
      }
    },
    [showToast]
  );

  // Hydrate live backend voice configuration on mount so Settings reflects server truth
  useEffect(() => {
    let active = true;
    const loadBackendConfig = async () => {
      try {
        const cfg = await api.getVoiceConfig();
        if (!active || !cfg) return;
        if (cfg.tts_voice && cfg.tts_voice !== 'auto') {
          setSelectedVoiceName(cfg.tts_voice);
        }
        if (typeof cfg.tts_speed === 'number' && cfg.tts_speed >= 0.7 && cfg.tts_speed <= 1.3) {
          setSpeechSpeed(cfg.tts_speed);
        }
        if (cfg.language) {
          setRecognitionLang(cfg.language);
        }
        if (typeof cfg.interrupt_enabled === 'boolean') {
          setBargeInEnabled(cfg.interrupt_enabled);
        }
        if (typeof cfg.auto_listen === 'boolean') {
          setAutoListen(cfg.auto_listen);
        }
        if (typeof cfg.auto_voice_response === 'boolean') {
          setAutoVoiceResponse(cfg.auto_voice_response);
        }
      } catch {
        // Keep VoiceContext localStorage state if backend is temporarily unreachable
      }
    };
    void loadBackendConfig();
    return () => {
      active = false;
    };
  }, [
    setSelectedVoiceName,
    setSpeechSpeed,
    setRecognitionLang,
    setBargeInEnabled,
    setAutoListen,
    setAutoVoiceResponse,
  ]);

  const currentVoiceIndex = Math.max(
    0,
    VOICE_PRESETS.findIndex((v) => v.id === selectedVoiceName)
  );
  const currentVoice = VOICE_PRESETS[currentVoiceIndex] || VOICE_PRESETS[0];

  const filteredVoices = useMemo(() => {
    if (activeCategory === 'all') return VOICE_PRESETS;
    return VOICE_PRESETS.filter((v) => v.category === activeCategory);
  }, [activeCategory]);

  const syncVoiceWithBackend = (voiceId: string) => {
    setSelectedVoiceName(voiceId);
    void persistVoiceConfig({ tts_voice: voiceId });
  };

  const handlePrevVoice = () => {
    const nextIdx = (currentVoiceIndex - 1 + VOICE_PRESETS.length) % VOICE_PRESETS.length;
    syncVoiceWithBackend(VOICE_PRESETS[nextIdx].id);
  };

  const handleNextVoice = () => {
    const nextIdx = (currentVoiceIndex + 1) % VOICE_PRESETS.length;
    syncVoiceWithBackend(VOICE_PRESETS[nextIdx].id);
  };

  const handleTogglePlaySample = (voice: VoicePreset) => {
    // Clicking Stop on the currently playing voice stops it; clicking Play on a DIFFERENT voice switches and plays it!
    if (isSpeaking && playingVoiceId === voice.id) {
      stopSpeaking();
      setPlayingVoiceId(null);
      return;
    }
    if (isSpeaking) {
      stopSpeaking();
    }
    syncVoiceWithBackend(voice.id);
    setPlayingVoiceId(voice.id);
    speakInstant(
      voice.samplePhrase,
      () => {
        setPlayingVoiceId((prev) => (prev === voice.id ? null : prev));
      },
      undefined,
      voice.id
    );
  };

  const handleSpeedChange = (val: number) => {
    setSpeechSpeed(val);
    if (speedDebounceRef.current) clearTimeout(speedDebounceRef.current);
    speedDebounceRef.current = setTimeout(() => {
      void persistVoiceConfig({ tts_speed: val });
    }, 250);
  };

  const handleResetSpeed = () => {
    if (speedDebounceRef.current) clearTimeout(speedDebounceRef.current);
    setSpeechSpeed(0.88);
    void persistVoiceConfig({ tts_speed: 0.88 }, 'Speech cadence reset to 0.88x');
  };

  // Live Mic Level Visualizer Test
  const toggleMicTest = async () => {
    if (isMicTesting) {
      // Stop testing
      if (animFrameRef.current) cancelAnimationFrame(animFrameRef.current);
      if (micStreamRef.current) {
        micStreamRef.current.getTracks().forEach((t) => t.stop());
        micStreamRef.current = null;
      }
      if (audioContextRef.current && audioContextRef.current.state !== 'closed') {
        audioContextRef.current.close().catch(() => {});
        audioContextRef.current = null;
      }
      analyserRef.current = null;
      setIsMicTesting(false);
      setMicVolume(0);
      setMicDeviceLabel(null);
      setMicError(null);
    } else {
      // Start testing
      setMicError(null);
      if (typeof navigator === 'undefined' || !navigator.mediaDevices?.getUserMedia) {
        setMicError('Microphone capture is not supported in this environment.');
        return;
      }
      try {
        const stream = await navigator.mediaDevices.getUserMedia({
          audio: {
            echoCancellation: true,
            noiseSuppression: true,
            autoGainControl: true,
          },
        });
        micStreamRef.current = stream;
        const track = stream.getAudioTracks()[0];
        setMicDeviceLabel(track?.label || 'Default System Microphone');

        const AudioContextCtor = window.AudioContext || (window as any).webkitAudioContext;
        const ctx = new AudioContextCtor();
        audioContextRef.current = ctx;
        if (ctx.state === 'suspended') {
          await ctx.resume();
        }
        const analyser = ctx.createAnalyser();
        analyser.fftSize = 256;
        analyserRef.current = analyser;
        const source = ctx.createMediaStreamSource(stream);
        source.connect(analyser);

        const timeData = new Uint8Array(analyser.fftSize);
        const updateMeter = () => {
          if (!analyserRef.current) return;
          analyserRef.current.getByteTimeDomainData(timeData);
          let sumSq = 0;
          for (let i = 0; i < timeData.length; i++) {
            const sample = (timeData[i] - 128) / 128;
            sumSq += sample * sample;
          }
          const rms = Math.sqrt(sumSq / timeData.length);
          const normalized = Math.min(100, Math.round(rms * 320));
          setMicVolume(normalized);
          animFrameRef.current = requestAnimationFrame(updateMeter);
        };
        setIsMicTesting(true);
        updateMeter();
      } catch (err: any) {
        const msg =
          err?.name === 'NotAllowedError'
            ? 'Microphone permission was denied. Enable Microphone in Permissions or OS settings.'
            : err?.name === 'NotFoundError'
            ? 'No microphone hardware device detected on this machine.'
            : err?.message || 'Unable to access microphone device.';
        setMicError(msg);
        setIsMicTesting(false);
        setMicDeviceLabel(null);
      }
    }
  };

  useEffect(() => {
    return () => {
      if (animFrameRef.current) cancelAnimationFrame(animFrameRef.current);
      if (speedDebounceRef.current) clearTimeout(speedDebounceRef.current);
      if (toastTimerRef.current) clearTimeout(toastTimerRef.current);
      if (micStreamRef.current) {
        micStreamRef.current.getTracks().forEach((t) => t.stop());
      }
      if (audioContextRef.current && audioContextRef.current.state !== 'closed') {
        audioContextRef.current.close().catch(() => {});
      }
    };
  }, []);

  const effectivePlayingVoiceId = isSpeaking ? playingVoiceId : null;

  return (
    <div className="flex-1 flex flex-col h-full overflow-y-auto custom-scrollbar animate-fadeIn">
      {/* Sticky Cyber Header */}
      <VoiceStudioHeader
        isSpeaking={isSpeaking}
        currentVoice={currentVoice}
        speechSpeed={speechSpeed}
        autoVoiceResponse={autoVoiceResponse}
      />

      {/* Main Content Body */}
      <div className="flex-1 flex flex-col items-center px-6 sm:px-12 pt-6 pb-12 w-full max-w-4xl mx-auto space-y-6">
        {toast && (
          <div
            className={`w-full px-4 py-2.5 rounded-xl border text-xs flex items-center gap-2 ${
              toast.type === 'error'
                ? 'bg-rose-950/60 border-rose-500/40 text-rose-200'
                : 'bg-emerald-950/60 border-emerald-500/40 text-emerald-200'
            }`}
          >
            {toast.type === 'error' ? (
              <AlertCircle className="w-4 h-4 text-rose-400 shrink-0" />
            ) : (
              <CheckCircle2 className="w-4 h-4 text-emerald-400 shrink-0" />
            )}
            <span>{toast.message}</span>
          </div>
        )}

        {/* Central Voice Hero Presentation Card */}
        <VoicePresentationHero
          currentVoice={currentVoice}
          currentVoiceIndex={currentVoiceIndex}
          isSpeaking={isSpeaking && (effectivePlayingVoiceId === null || effectivePlayingVoiceId === currentVoice.id)}
          onPrevVoice={handlePrevVoice}
          onNextVoice={handleNextVoice}
          onSelectVoice={syncVoiceWithBackend}
          onTogglePlaySample={handleTogglePlaySample}
        />

        {/* Quick Voice Picker Grid */}
        <VoiceQuickPickerGrid
          activeCategory={activeCategory}
          setActiveCategory={setActiveCategory}
          filteredVoices={filteredVoices}
          selectedVoiceName={selectedVoiceName}
          playingVoiceId={effectivePlayingVoiceId}
          onSelectVoice={syncVoiceWithBackend}
          onTogglePlaySample={handleTogglePlaySample}
        />

        {/* Detailed Controls Sections */}
        <div className="w-full space-y-4 pt-2">
          {/* Section 1: Microphone Hardware & Live Audio Meter */}
          <MicrophoneTesterCard
            isMicTesting={isMicTesting}
            micVolume={micVolume}
            micDeviceLabel={micDeviceLabel}
            micError={micError}
            selectedDeviceId={selectedAudioInputId}
            onSelectDevice={setSelectedAudioInputId}
            toggleMicTest={toggleMicTest}
          />

          {/* Section 2: Speech Cadence (Speed) & Presets */}
          <SpeechCadenceCard
            speechSpeed={speechSpeed}
            onSpeedChange={handleSpeedChange}
            onResetSpeed={handleResetSpeed}
          />

          {/* Section 3: Conversational Intelligence (Language & Interruption) */}
          <ConversationalModesCard
            recognitionLang={recognitionLang}
            setRecognitionLang={setRecognitionLang}
            bargeInEnabled={bargeInEnabled}
            setBargeInEnabled={setBargeInEnabled}
            autoListen={autoListen}
            setAutoListen={setAutoListen}
            autoVoiceResponse={autoVoiceResponse}
            setAutoVoiceResponse={setAutoVoiceResponse}
            onLanguageChange={(val) => {
              void persistVoiceConfig({ language: val });
            }}
            onBargeInChange={(enabled) => {
              void persistVoiceConfig({ interrupt_enabled: enabled });
            }}
            onInteractionModeChange={(mode) => {
              void persistVoiceConfig({
                interaction_mode: mode,
                auto_listen: mode === 'hands_free',
              });
            }}
            onAutoVoiceResponseChange={(enabled) => {
              void persistVoiceConfig({ auto_voice_response: enabled });
            }}
          />

          {/* Section 4: Opt-In Clap-to-Launch (Strictly OFF by Default) */}
          <ClapLaunchCard />
        </div>
      </div>
    </div>
  );
};
