import React, { useState, useEffect, useRef, useCallback } from 'react';
import { Mic, MicOff, Square, Loader2 } from 'lucide-react';
import { useSeyalAi } from '../../context/SeyalAiContext';
import { useVoice, type VoiceStateType } from '../../context/VoiceContext';
import { SoundWaveVisualizer } from '../../components/common/SoundWaveVisualizer';
import { PillTextInputBar } from './components/PillTextInputBar';
import { useAgentExecution } from './hooks/useAgentExecution';
import { api } from '../../services/api';
export type { StepItem } from './types';
export { formatMessageTime, computerUsePresets } from './types';

export const ConvoComputerUseAgentView: React.FC = () => {
  const {
    setComputerUseMessages,
    computerUseConversationId,
    setComputerUseConversationId,
    addActivity,
    identity,
    setActiveConversationId,
    isHeroLogoOpen,
    isTextInputPopupOpen,
    setIsTextInputPopupOpen,
    isTaskExecuting,
    setIsTaskExecuting,
    agentStatus,
    setAgentStatus,
    liveSteps,
    setLiveSteps,
  } = useSeyalAi();

  const {
    stopSpeaking,
    speakText,
    voiceState = 'idle',
    isMuted = false,
  } = useVoice();

  const [inputMessage, setInputMessage] = useState('');
  const [showAddMenu, setShowAddMenu] = useState(false);

  const addMenuRef = useRef<HTMLDivElement | null>(null);
  const plusButtonRef = useRef<HTMLButtonElement | null>(null);
  const textInputRef = useRef<HTMLInputElement>(null);
  const isUserScrolledUpRef = useRef<boolean>(false);

  // No chat scroll container in Pure Voice-Only HUD (no-op callback kept for execution hook)
  const scrollToBottom = useCallback(() => {}, []);

  const {
    isWaiting,
    isAgentGenerating,
    isListening,
    isSpeaking,
    handleSend,
    handleToggleMic,
  } = useAgentExecution({
    setComputerUseMessages,
    computerUseConversationId,
    setComputerUseConversationId,
    setActiveConversationId,
    addActivity,
    identity,
    isTaskExecuting,
    setIsTaskExecuting,
    agentStatus,
    setAgentStatus,
    liveSteps,
    setLiveSteps,
    inputMessage,
    setInputMessage,
    setShowAddMenu,
    scrollToBottom,
    isUserScrolledUpRef,
  });

  // Focus text input when bottom-right popup opens
  useEffect(() => {
    if (isTextInputPopupOpen) {
      const timer = setTimeout(() => {
        textInputRef.current?.focus();
      }, 100);
      return () => clearTimeout(timer);
    }
  }, [isTextInputPopupOpen]);

  // Global keydown: '/' opens bottom-right text input popup; 'Esc' closes menu -> closes popup -> stops active speech
  useEffect(() => {
    const handleGlobalKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        if (showAddMenu) {
          setShowAddMenu(false);
        } else if (isTextInputPopupOpen) {
          setIsTextInputPopupOpen(false);
        } else if (isSpeaking || isTaskExecuting) {
          stopSpeaking();
          if (isTaskExecuting) {
            api.stopComputerUse().catch(() => {});
          }
        }
      } else if (e.key === '/' && !isTextInputPopupOpen) {
        const activeTag = document.activeElement?.tagName.toLowerCase();
        if (activeTag !== 'input' && activeTag !== 'textarea') {
          e.preventDefault();
          setIsTextInputPopupOpen(true);
        }
      }
    };
    window.addEventListener('keydown', handleGlobalKey);
    return () => window.removeEventListener('keydown', handleGlobalKey);
  }, [showAddMenu, isTextInputPopupOpen, setIsTextInputPopupOpen, isSpeaking, isTaskExecuting, stopSpeaking]);

  // Close preset menu on outside click
  useEffect(() => {
    const handleClickOutside = (e: MouseEvent) => {
      const target = e.target as Node;
      if (addMenuRef.current && addMenuRef.current.contains(target)) return;
      if (plusButtonRef.current && plusButtonRef.current.contains(target)) return;
      setShowAddMenu(false);
    };

    if (showAddMenu) {
      document.addEventListener('mousedown', handleClickOutside);
    }
    return () => {
      document.removeEventListener('mousedown', handleClickOutside);
    };
  }, [showAddMenu]);

  const handleKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'Escape') {
      e.preventDefault();
      e.stopPropagation();
      if (showAddMenu) {
        setShowAddMenu(false);
      } else {
        setIsTextInputPopupOpen(false);
      }
      return;
    }
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      if (inputMessage.trim()) {
        handleSend();
      }
    }
  };

  // Manual primary orb click: instant stop while speaking/executing, else toggle mic cleanly
  const handleOrbClick = () => {
    if (isSpeaking || isTaskExecuting) {
      stopSpeaking();
      if (isTaskExecuting) {
        api.stopComputerUse().catch(() => {});
        setIsTaskExecuting(false);
      }
      return;
    }
    handleToggleMic();
  };

  const isBusyThinking = isWaiting || isAgentGenerating;
  const isSpeakingRef = useRef<boolean>(isSpeaking);
  const isTaskExecutingRef = useRef<boolean>(isTaskExecuting);
  const spokenAlertIdsRef = useRef<Set<string>>(new Set());

  useEffect(() => {
    isSpeakingRef.current = isSpeaking;
  }, [isSpeaking]);

  useEffect(() => {
    isTaskExecutingRef.current = isTaskExecuting;
  }, [isTaskExecuting]);

  // Proactive Worker Daemon polling (15s): speaks due reminders & battery alerts aloud
  // without adding any chat bubbles (Pure Voice-Only HUD).
  useEffect(() => {
    if (typeof api.getProactiveAlerts !== 'function') return;
    let cancelled = false;

    const pollAlerts = async () => {
      if (cancelled || isSpeakingRef.current || isTaskExecutingRef.current) return;
      try {
        const res = await api.getProactiveAlerts(false);
        const alerts = Array.isArray(res?.alerts) ? res.alerts : [];
        const fresh = alerts.filter(
          (a) => a && a.id && !spokenAlertIdsRef.current.has(a.id)
        );
        if (fresh.length === 0) return;

        const alert = fresh[0];
        spokenAlertIdsRef.current.add(alert.id);
        addActivity?.({
          type: 'system',
          title: alert.title || 'Proactive Alert',
          detail: alert.message,
          status: 'info',
        });

        if (typeof speakText === 'function' && alert.message) {
          speakText(alert.message).catch(() => {});
        }
        if (typeof api.ackProactiveAlerts === 'function') {
          api.ackProactiveAlerts([alert.id]).catch(() => {});
        }
      } catch {
        // Silent retry on next 15s tick when backend is busy or offline
      }
    };

    const timer = setInterval(pollAlerts, 15000);
    return () => {
      cancelled = true;
      clearInterval(timer);
    };
  }, [addActivity, speakText]);
  const effectiveVoiceState: VoiceStateType = isSpeaking
    ? 'speaking'
    : isBusyThinking
    ? 'processing'
    : isListening
    ? 'listening'
    : voiceState;

  const statusLabel = isSpeaking
    ? 'Speaking — Click orb or Esc to stop'
    : isTaskExecuting
    ? 'Running desktop task — Click orb to stop'
    : isBusyThinking
    ? 'Thinking...'
    : isListening
    ? 'Listening...'
    : isMuted
    ? 'Mic muted — Click orb to speak'
    : 'Ready — Click orb or press Ctrl+Space';

  const statusColorClass = isSpeaking
    ? 'text-emerald-300'
    : isBusyThinking || isTaskExecuting
    ? 'text-purple-300'
    : isListening
    ? 'text-cyan-300'
    : isMuted
    ? 'text-rose-300/90'
    : 'text-slate-300';

  const orbRingClass = isSpeaking
    ? 'border-emerald-400/70 bg-emerald-500/15 shadow-[0_0_55px_rgba(16,185,129,0.35)] hover:bg-emerald-500/25'
    : isBusyThinking || isTaskExecuting
    ? 'border-purple-400/70 bg-purple-500/15 shadow-[0_0_55px_rgba(168,85,247,0.32)] hover:bg-purple-500/25'
    : isListening
    ? 'border-cyan-400/80 bg-cyan-500/15 shadow-[0_0_60px_rgba(0,240,255,0.38)] hover:bg-cyan-500/25'
    : isMuted
    ? 'border-rose-500/50 bg-rose-500/10 shadow-[0_0_32px_rgba(244,63,94,0.2)] hover:bg-rose-500/20'
    : 'border-cyan-500/45 bg-slate-900/70 shadow-[0_0_40px_rgba(0,240,255,0.2)] hover:border-cyan-400/80 hover:bg-slate-800/80';

  const latestStep = isTaskExecuting && liveSteps.length > 0 ? liveSteps[liveSteps.length - 1] : null;
  const activeStepAction = latestStep?.action || '';

  return (
    <div
      className={`flex-1 flex flex-col min-h-0 relative w-full h-full items-center justify-center transition-all duration-300 ${
        isHeroLogoOpen ? 'blur-[2.5px]' : ''
      }`}
    >
      {/* Pure Voice-Only HUD (zero text conversation bubbles / zero agent text output) */}
      <div
        data-testid="voice-only-hud"
        className="flex flex-col items-center justify-center gap-6 px-6 select-none"
      >
        <button
          type="button"
          data-testid="voice-dock-mic-btn"
          onClick={handleOrbClick}
          aria-label={
            isSpeaking || isTaskExecuting
              ? 'Stop active response'
              : isListening
              ? 'Stop listening'
              : 'Start listening'
          }
          className={`relative w-36 h-36 sm:w-44 sm:h-44 rounded-full border-2 backdrop-blur-2xl flex items-center justify-center transition-all duration-300 focus:outline-none cursor-pointer active:scale-95 ${orbRingClass}`}
        >
          {(isListening || isSpeaking) && (
            <span
              className={`absolute inset-0 rounded-full border animate-ping opacity-25 pointer-events-none ${
                isSpeaking ? 'border-emerald-400' : 'border-cyan-400'
              }`}
            />
          )}

          <div className="flex flex-col items-center justify-center gap-2">
            {isSpeaking || isTaskExecuting ? (
              <Square className="w-10 h-10 text-emerald-300 fill-emerald-300/30" />
            ) : isBusyThinking ? (
              <Loader2 className="w-10 h-10 text-purple-300 animate-spin" />
            ) : isListening ? (
              <Mic className="w-11 h-11 text-cyan-300 animate-pulse" />
            ) : isMuted ? (
              <MicOff className="w-11 h-11 text-rose-400" />
            ) : (
              <Mic className="w-11 h-11 text-cyan-300" />
            )}
          </div>
        </button>

        {/* Live Soundwave Visualizer */}
        <SoundWaveVisualizer state={effectiveVoiceState} barCount={16} />

        {/* Single-line minimal voice state indicator */}
        <p className={`text-sm font-tech tracking-wider uppercase transition-colors ${statusColorClass}`}>
          {statusLabel}
        </p>

        {/* Minimal transient action badge ONLY while executing a live OS step */}
        {isTaskExecuting && activeStepAction && (
          <div className="px-4 py-1.5 rounded-full bg-slate-900/80 border border-purple-500/40 text-xs font-mono text-purple-200 flex items-center gap-2 animate-fadeIn">
            <span className="w-2 h-2 rounded-full bg-purple-400 animate-pulse" />
            <span>Action: {activeStepAction}</span>
          </div>
        )}
      </div>

      {/* Smooth Collapsible Bottom-Right Text Input Popup (Voice-Only Output) */}
      <PillTextInputBar
        isOpen={isTextInputPopupOpen}
        inputMessage={inputMessage}
        setInputMessage={setInputMessage}
        showAddMenu={showAddMenu}
        setShowAddMenu={setShowAddMenu}
        onOpenTextInput={() => setIsTextInputPopupOpen(true)}
        onCloseTextInput={() => {
          setShowAddMenu(false);
          setIsTextInputPopupOpen(false);
        }}
        onSend={handleSend}
        onKeyDown={handleKeyDown}
        textInputRef={textInputRef}
        plusButtonRef={plusButtonRef}
        addMenuRef={addMenuRef}
      />
    </div>
  );
};
