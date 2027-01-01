import React, { useState, useEffect, useRef, useCallback } from 'react';
import { AppWindow, Bell, Clock, Terminal } from 'lucide-react';
import { useSeyalAi } from '../../context/SeyalAiContext';
import { useVoice, type VoiceStateType } from '../../context/VoiceContext';
import { SoundWaveVisualizer } from '../../components/common/SoundWaveVisualizer';
import { PillTextInputBar } from './components/PillTextInputBar';
import { useAgentExecution } from './hooks/useAgentExecution';
import { useCockpitTelemetry } from './cockpit/useCockpitTelemetry';
import { CockpitPanelFrame, NetworkSparkline, RingGauge } from './cockpit/TelemetryWidgets';
import { TacticalReactorCore } from './cockpit/TacticalReactorCore';
import {
  HolographicFaceAvatar,
  type HoloFaceRenderStyle,
} from './cockpit/HolographicFaceAvatar';
import { CockpitDock } from './cockpit/CockpitDock';
import { PhoneRemoteModal } from './cockpit/PhoneRemoteModal';
import { HudCenterOverlay } from './cockpit/HudCenterOverlay';
import { FileDropConsole } from './cockpit/FileDropConsole';
import { CockpitAtmosphereCanvas } from './cockpit/CockpitAtmosphereCanvas';
import {
  applyHudAccentCss,
  HUD_ACCENTS,
  loadHudLookSettings,
  saveHudLookSettings,
  type HudLookSettings,
} from './cockpit/hudAppearance';
import { api } from '../../services/api';
import type { HudOverlayPayload } from '../../services/api/hudOverlay';
export type { StepItem } from './types';
export { formatMessageTime, computerUsePresets } from './types';

export const ConvoComputerUseAgentView: React.FC = () => {
  const {
    setComputerUseMessages,
    computerUseConversationId,
    setComputerUseConversationId,
    addActivity,
    activities = [],
    identity,
    health,
    setActiveView,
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
    toggleMute,
    voiceState = 'idle',
    isMuted = false,
    liveVoiceEnabled,
    setLiveVoiceEnabled,
    activeVoiceEngine = 'classic_offline',
    getLiveViseme,
    getMicLevel,
    registerLiveToolEventHandler,
  } = useVoice();

  const [lookSettings, setLookSettings] = useState<HudLookSettings>(() => loadHudLookSettings());
  useEffect(() => {
    applyHudAccentCss(lookSettings.accent);
  }, [lookSettings.accent]);

  const handleChangeLook = useCallback((next: HudLookSettings) => {
    setLookSettings(next);
    saveHudLookSettings(next);
    applyHudAccentCss(next.accent);
  }, []);

  const [liveActiveTool, setLiveActiveTool] = useState<string>('');
  const [isRemoteModalOpen, setIsRemoteModalOpen] = useState<boolean>(false);
  const [remoteRunning, setRemoteRunning] = useState<boolean>(false);
  const [hudOverlay, setHudOverlay] = useState<HudOverlayPayload | null>(null);
  const hudOverlayVersionRef = useRef<number>(0);
  const [centerpiece, setCenterpiece] = useState<'face' | 'reactor'>(() => {
    try {
      const saved = localStorage.getItem('seyal_hud_centerpiece');
      return saved === 'reactor' ? 'reactor' : 'face';
    } catch {
      return 'face';
    }
  });
  const [holoStyle, setHoloStyle] = useState<HoloFaceRenderStyle>(() => {
    try {
      const saved = localStorage.getItem('seyal_holo_style');
      return saved === 'point_cloud' ? 'point_cloud' : 'hybrid';
    } catch {
      return 'hybrid';
    }
  });

  const switchCenterpiece = useCallback((next: 'face' | 'reactor') => {
    setCenterpiece(next);
    try {
      localStorage.setItem('seyal_hud_centerpiece', next);
    } catch {
      // ignore
    }
  }, []);

  const switchHoloStyle = useCallback((next: HoloFaceRenderStyle) => {
    setHoloStyle(next);
    try {
      localStorage.setItem('seyal_holo_style', next);
    } catch {
      // ignore
    }
  }, []);

  const [inputMessage, setInputMessage] = useState('');
  const [showAddMenu, setShowAddMenu] = useState(false);

  const addMenuRef = useRef<HTMLDivElement | null>(null);
  const plusButtonRef = useRef<HTMLButtonElement | null>(null);
  const textInputRef = useRef<HTMLInputElement>(null);
  const isUserScrolledUpRef = useRef<boolean>(false);

  // Live hardware, open windows, network sparkline & proactive daemon state
  const telemetry = useCockpitTelemetry();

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

  // Global hotkeys: 'F4' toggles mute; '/' opens bottom-right text popup; 'Esc' closes menu -> popup -> stops speech/task
  useEffect(() => {
    const handleGlobalKey = (e: KeyboardEvent) => {
      if (e.key === 'F4') {
        e.preventDefault();
        if (typeof toggleMute === 'function') {
          toggleMute();
        } else {
          handleToggleMic();
        }
        return;
      }
      if (e.key === 'Escape') {
        if (showAddMenu) {
          setShowAddMenu(false);
        } else if (isTextInputPopupOpen) {
          setIsTextInputPopupOpen(false);
        } else if (hudOverlay) {
          setHudOverlay(null);
          if (typeof api.dismissHudOverlay === 'function') {
            api.dismissHudOverlay(hudOverlay.id).catch(() => {});
          }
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
  }, [showAddMenu, isTextInputPopupOpen, setIsTextInputPopupOpen, hudOverlay, isSpeaking, isTaskExecuting, stopSpeaking, toggleMute, handleToggleMic]);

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

  const handleInterrupt = useCallback(() => {
    stopSpeaking();
    if (isTaskExecuting) {
      api.stopComputerUse().catch(() => {});
      setIsTaskExecuting(false);
    }
  }, [stopSpeaking, isTaskExecuting, setIsTaskExecuting]);

  // Manual primary orb click: instant stop while speaking/executing, else toggle mic cleanly
  const handleOrbClick = () => {
    if (isSpeaking || isTaskExecuting) {
      handleInterrupt();
      return;
    }
    handleToggleMic();
  };

  const handleSwitchWindow = async (title: string) => {
    if (typeof api.executeLaptopTool !== 'function') return;
    try {
      await api.executeLaptopTool('switch_application', { app_name: title });
      addActivity?.({
        type: 'tool_exec',
        title: 'Window Focused',
        detail: title.slice(0, 60),
        status: 'success',
      });
    } catch {
      addActivity?.({
        type: 'system',
        title: 'Window Switch',
        detail: `Could not focus ${title.slice(0, 40)}`,
        status: 'warning',
      });
    }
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

  // Guarded In-Cockpit HUD Overlay polling (2.5s): shows News / Video / Quiz / Review
  // projected by voice commands without leaving the 3D Holographic Face.
  useEffect(() => {
    if (typeof api.getHudOverlay !== 'function') return;
    let cancelled = false;

    const pollOverlay = async () => {
      if (cancelled || document.hidden) return;
      try {
        const res = await api.getHudOverlay();
        if (!res || typeof res.version !== 'number') return;
        if (res.version !== hudOverlayVersionRef.current) {
          hudOverlayVersionRef.current = res.version;
          setHudOverlay(res.active ?? null);
        }
      } catch {
        // silent retry
      }
    };

    void pollOverlay();
    const timer = window.setInterval(() => void pollOverlay(), 2500);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, []);

  const handleDismissOverlay = useCallback((overlayId?: string) => {
    setHudOverlay(null);
    if (typeof api.dismissHudOverlay === 'function') {
      api.dismissHudOverlay(overlayId).catch(() => {});
    }
  }, []);

  const effectiveVoiceState: VoiceStateType = isSpeaking
    ? 'speaking'
    : isBusyThinking
    ? 'processing'
    : isListening
    ? 'listening'
    : voiceState;

  const statusPillLabel = isSpeaking
    ? 'Speaking'
    : isTaskExecuting
    ? 'Executing Task'
    : isBusyThinking
    ? 'Thinking'
    : isListening
    ? 'Listening'
    : isMuted
    ? 'Mic Muted'
    : 'Seyal AI Ready';

  const statusPillClasses = isSpeaking || isListening
    ? 'border-emerald-400/55 bg-emerald-950/35 text-emerald-300'
    : isBusyThinking || isTaskExecuting
    ? 'border-amber-400/55 bg-amber-950/35 text-amber-300'
    : isMuted
    ? 'border-rose-500/50 bg-rose-950/35 text-rose-300'
    : 'border-cyan-500/45 bg-cyan-950/30 text-cyan-200';

  const statusDotClass = isSpeaking || isListening
    ? 'bg-emerald-400 animate-pulse'
    : isBusyThinking || isTaskExecuting
    ? 'bg-amber-400 animate-pulse'
    : isMuted
    ? 'bg-rose-400'
    : 'bg-cyan-400';

  // Subscribe to Gemini Live tool execution events so 05 COMMUNICATIONS shows real-time progress
  useEffect(() => {
    if (typeof registerLiveToolEventHandler !== 'function') return;
    const unsubscribe = registerLiveToolEventHandler((ev) => {
      if (ev.phase === 'start') {
        setLiveActiveTool(ev.name);
        addActivity?.({
          type: 'tool_exec',
          title: `Live Tool · ${ev.name}`,
          detail: ev.args ? JSON.stringify(ev.args).slice(0, 80) : 'Executing...',
          status: 'info',
        });
      } else {
        setLiveActiveTool('');
        addActivity?.({
          type: 'tool_exec',
          title: `Done · ${ev.name}`,
          detail: (ev.output || '').slice(0, 90) || (ev.success ? 'Completed' : 'Failed'),
          status: ev.success ? 'success' : 'error',
        });
      }
    });
    return () => {
      unsubscribe();
    };
  }, [registerLiveToolEventHandler, addActivity]);

  const latestStep = isTaskExecuting && liveSteps.length > 0 ? liveSteps[liveSteps.length - 1] : null;
  const activeStepAction = liveActiveTool || latestStep?.action || '';

  // Compact monospace system/tool log entries (zero user/assistant chat bubbles)
  const logEntries = activities.slice(0, 12);

  return (
    <div
      data-testid="voice-only-hud"
      className={`cockpit-bg flex-1 flex flex-col min-h-0 relative w-full h-full overflow-hidden transition-all duration-300 ${
        isHeroLogoOpen ? 'blur-[2.5px]' : ''
      }`}
    >
      {/* Subtle tactical scanline sheen */}
      <div className="cockpit-scanline absolute inset-0 pointer-events-none z-0 opacity-60" />

      {/* Moving energy dots, 3D orbital motes & circuit trace pulses across cockpit */}
      <CockpitAtmosphereCanvas
        voiceState={effectiveVoiceState}
        isTaskExecuting={isTaskExecuting}
        isMuted={isMuted}
        look={lookSettings}
      />

      {/* 3-Column Tactical Cockpit Grid */}
      <div className="relative z-10 flex-1 min-h-0 flex gap-3 p-3 overflow-hidden">
        {/* LEFT COLUMN — Live Hardware Systems, Windows, Network, Tasks */}
        <aside className="hidden lg:flex w-[245px] xl:w-[275px] flex-col gap-2.5 shrink-0 min-h-0">
          {/* 01 SYSTEMS */}
          <CockpitPanelFrame
            index="01"
            title="Systems"
            tag={telemetry.isLive ? 'LIVE' : 'STANDBY'}
            tagTone={telemetry.isLive ? 'emerald' : 'muted'}
            className="shrink-0"
            bodyClassName="py-2"
          >
            <div className="grid grid-cols-2 gap-1.5">
              <RingGauge label="CPU" value={telemetry.cpuPercent} />
              <RingGauge label="Memory" value={telemetry.ramPercent} />
              <RingGauge label="Disk" value={telemetry.diskPercent} />
              <RingGauge
                label="Battery"
                value={telemetry.batteryPercent}
                warnHigh={false}
                warnLow
                sublabel={telemetry.batteryPlugged ? 'AC' : 'BAT'}
              />
            </div>
          </CockpitPanelFrame>

          {/* 02 WINDOWS */}
          <CockpitPanelFrame
            index="02"
            title="Windows"
            tag={`${telemetry.openWindows.length} OPEN`}
            tagTone={telemetry.openWindows.length > 0 ? 'amber' : 'muted'}
            className="shrink-0"
            bodyClassName="p-2"
          >
            {telemetry.openWindows.length === 0 ? (
              <p className="font-mono text-[10px] text-slate-500 py-1">
                No active windows detected.
              </p>
            ) : (
              <div className="grid grid-cols-2 gap-1.5">
                {telemetry.openWindows.map((w, idx) => (
                  <button
                    key={`${w.hwnd ?? idx}-${w.title}`}
                    type="button"
                    onClick={() => void handleSwitchWindow(w.title)}
                    title={`Switch to ${w.title}`}
                    className="flex items-center gap-1.5 px-2 py-1.5 rounded-[2px] border border-cyan-500/25 bg-[#01131e]/80 hover:border-cyan-400/60 hover:bg-cyan-500/12 text-left transition-all cursor-pointer min-w-0"
                  >
                    <AppWindow className="w-3 h-3 text-cyan-400 shrink-0" />
                    <span className="font-mono text-[9px] text-cyan-100 uppercase truncate">
                      {w.title}
                    </span>
                  </button>
                ))}
              </div>
            )}
          </CockpitPanelFrame>

          {/* 03 NETWORK */}
          <CockpitPanelFrame
            index="03"
            title="Network"
            tag={`${telemetry.netKbps.toFixed(1)} KB/s`}
            tagTone="amber"
            className="shrink-0"
            bodyClassName="p-2"
          >
            <NetworkSparkline history={telemetry.netHistory} />
          </CockpitPanelFrame>

          {/* 04 TASKS & REMINDERS */}
          <CockpitPanelFrame
            index="04"
            title="Tasks"
            rightAction={
              <button
                type="button"
                onClick={() => setActiveView?.('automations')}
                className="font-mono text-[9px] tracking-[0.12em] uppercase px-1.5 py-0.5 rounded-[2px] border border-cyan-500/35 text-cyan-300 hover:bg-cyan-500/15 transition-colors cursor-pointer"
              >
                Routines
              </button>
            }
            className="flex-1 min-h-0"
            bodyClassName="overflow-y-auto p-2"
          >
            {telemetry.pendingReminders.length === 0 ? (
              <p className="font-mono text-[10px] text-slate-500 leading-relaxed">
                No pending reminders — ask Seyal AI to schedule one.
              </p>
            ) : (
              <ul className="space-y-1.5">
                {telemetry.pendingReminders.map((rem) => (
                  <li
                    key={rem.id}
                    className="flex items-start gap-1.5 px-2 py-1 rounded-[2px] border border-cyan-500/20 bg-cyan-950/15"
                  >
                    <Bell className="w-3 h-3 text-cyan-400 shrink-0 mt-0.5" />
                    <div className="min-w-0">
                      <div className="font-mono text-[10px] text-cyan-100 truncate">
                        {rem.title}
                      </div>
                      {rem.target_time && (
                        <div className="flex items-center gap-1 font-mono text-[8px] text-amber-300/85">
                          <Clock className="w-2.5 h-2.5" />
                          {rem.target_time}
                        </div>
                      )}
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </CockpitPanelFrame>
        </aside>

        {/* CENTER COLUMN — Clean Cinematic 3D Holographic Face (or Reactor) + Bottom Dock */}
        <section className="flex-1 flex flex-col items-center justify-between min-w-0 min-h-0 py-1 relative">
          {/* Pure Centerpiece Stage (ZERO extra buttons cluttering the center!) */}
          <div className="flex-1 w-full flex flex-col items-center justify-center min-h-0 relative">
            {centerpiece === 'face' ? (
              <HolographicFaceAvatar
                effectiveVoiceState={effectiveVoiceState}
                isListening={isListening}
                isSpeaking={isSpeaking}
                isBusyThinking={isBusyThinking}
                isTaskExecuting={isTaskExecuting}
                isMuted={isMuted}
                statusLabel={statusPillLabel}
                renderStyle={holoStyle}
                getLiveViseme={getLiveViseme}
                getMicLevel={getMicLevel}
                accentRgb={HUD_ACCENTS[lookSettings.accent].rgb}
                onOrbClick={handleOrbClick}
              />
            ) : (
              <div className="flex flex-col items-center justify-center gap-3">
                <div
                  className={`px-5 py-1 rounded-[3px] border font-display text-[11px] tracking-[0.26em] uppercase flex items-center gap-2.5 backdrop-blur-md transition-colors ${statusPillClasses}`}
                >
                  <span className={`w-2 h-2 rounded-full ${statusDotClass}`} />
                  <span>{statusPillLabel}</span>
                </div>
                <TacticalReactorCore
                  effectiveVoiceState={effectiveVoiceState}
                  isListening={isListening}
                  isSpeaking={isSpeaking}
                  isBusyThinking={isBusyThinking}
                  isTaskExecuting={isTaskExecuting}
                  isMuted={isMuted}
                  cpuPercent={telemetry.cpuPercent}
                  ramPercent={telemetry.ramPercent}
                  netKbps={telemetry.netKbps}
                  onOrbClick={handleOrbClick}
                />
                <SoundWaveVisualizer state={effectiveVoiceState} barCount={18} />
              </div>
            )}

            {/* Minimal transient action badge ONLY while executing a live OS step or Live tool */}
            {(isTaskExecuting || liveActiveTool) && activeStepAction && (
              <div className="absolute bottom-2 px-4 py-1 rounded-[3px] bg-[#010d14]/90 border border-amber-500/45 text-[10px] font-mono text-amber-200 flex items-center gap-2 animate-fadeIn">
                <span className="w-1.5 h-1.5 rounded-full bg-amber-400 animate-pulse" />
                <span>Action: {activeStepAction}</span>
              </div>
            )}
          </div>

          {/* In-Cockpit Pop-In Overlay (News / Video / Quiz / Review — hidden when idle) */}
          <HudCenterOverlay overlay={hudOverlay} onDismiss={handleDismissOverlay} />

          {/* Bottom Floating Tactical Dock + Telemetry Strip (LOOK popover lives here!) */}
          <CockpitDock
            onNavigate={setActiveView}
            toolCount={health?.tool_count ?? 0}
            daemonRunning={telemetry.daemonRunning}
            voiceState={effectiveVoiceState}
            activeVoiceEngine={activeVoiceEngine}
            onToggleLiveEngine={() => {
              if (typeof setLiveVoiceEnabled === 'function') {
                setLiveVoiceEnabled(!(liveVoiceEnabled ?? activeVoiceEngine === 'gemini_live'));
              }
            }}
            centerpiece={centerpiece}
            holoStyle={holoStyle}
            onChangeCenterpiece={switchCenterpiece}
            onChangeHoloStyle={switchHoloStyle}
            onOpenRemote={() => setIsRemoteModalOpen(true)}
            remoteRunning={remoteRunning}
            look={lookSettings}
            onChangeLook={handleChangeLook}
          />
        </section>

        {/* RIGHT COLUMN — Live Comms/System Log + Command File Drop Console */}
        <aside className="hidden lg:flex w-[260px] xl:w-[295px] flex-col gap-2.5 shrink-0 min-h-0">
          {/* 05 COMMUNICATIONS / SYSTEM LOG */}
          <CockpitPanelFrame
            index="05"
            title="Communications"
            tag="LOG"
            tagTone="cyan"
            className="flex-1 min-h-0"
            bodyClassName="overflow-y-auto p-2.5"
          >
            {logEntries.length === 0 ? (
              <div className="flex flex-col gap-1 font-mono text-[10px] text-slate-400">
                <div className="flex items-center gap-1.5 text-cyan-300/80">
                  <Terminal className="w-3 h-3" />
                  <span>SYS · READY</span>
                </div>
                <p className="text-slate-300/90">
                  Seyal AI online. Voice-only output active.
                </p>
              </div>
            ) : (
              <ul className="space-y-2">
                {logEntries.map((ev, idx) => (
                  <li
                    key={ev.id || `log-${idx}`}
                    className="border-l-2 border-cyan-500/40 pl-2 py-0.5 font-mono"
                  >
                    <div className="flex items-center justify-between gap-2 text-[8px] uppercase tracking-wider">
                      <span
                        className={
                          ev.status === 'error'
                            ? 'text-rose-400'
                            : ev.status === 'warning'
                            ? 'text-amber-300'
                            : ev.status === 'success'
                            ? 'text-emerald-400'
                            : 'text-cyan-400'
                        }
                      >
                        {ev.type || 'SYS'}
                      </span>
                      <span className="text-slate-500">{ev.timestamp || ''}</span>
                    </div>
                    <div className="text-[10px] text-cyan-100/95 truncate">{ev.title}</div>
                    {ev.detail && (
                      <div className="text-[9px] text-slate-400 leading-snug line-clamp-2">
                        {ev.detail}
                      </div>
                    )}
                  </li>
                ))}
              </ul>
            )}
          </CockpitPanelFrame>

          {/* 06 COMMAND — File Drop + Mic Active + Interrupt */}
          <CockpitPanelFrame
            index="06"
            title="Command"
            tag="INPUT"
            tagTone="cyan"
            className="shrink-0"
            bodyClassName="p-2.5"
          >
            <FileDropConsole
              isListening={isListening}
              isMuted={isMuted}
              isSpeaking={isSpeaking}
              isTaskExecuting={isTaskExecuting}
              onToggleMic={handleToggleMic}
              onInterrupt={handleInterrupt}
              onNavigate={setActiveView}
              onLog={(title, detail, status = 'info') =>
                addActivity?.({ type: 'system', title, detail, status })
              }
              onSpeak={(msg) => {
                if (typeof speakText === 'function') {
                  speakText(msg).catch(() => {});
                }
              }}
            />
          </CockpitPanelFrame>
        </aside>
      </div>

      {/* Smooth Collapsible Bottom-Right Text Input Popup (Voice-Only Output preserved) */}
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

      {/* Phone Remote Control & QR Pairing Modal (opened cleanly from bottom dock) */}
      <PhoneRemoteModal
        isOpen={isRemoteModalOpen}
        onClose={() => setIsRemoteModalOpen(false)}
        onStatusChange={setRemoteRunning}
      />
    </div>
  );
};
