import React, { useEffect, useRef, useState } from 'react';
import {
  Camera,
  FileText,
  Globe,
  Box,
  Smartphone,
  Workflow,
  FolderOpen,
  Settings,
  SlidersHorizontal,
  QrCode,
} from 'lucide-react';
import type { NavView } from '../../../context/SeyalAiContext';
import type { HoloFaceRenderStyle } from './HolographicFaceAvatar';
import {
  DEFAULT_HUD_LOOK,
  HUD_ACCENT_LIST,
  type HudBackdropStyle,
  type HudLookSettings,
  type HudMotionLevel,
} from './hudAppearance';

interface CockpitDockProps {
  onNavigate?: (view: NavView) => void;
  toolCount?: number;
  daemonRunning?: boolean;
  voiceState?: string;
  activeVoiceEngine?: 'gemini_live' | 'classic_offline';
  onToggleLiveEngine?: () => void;
  centerpiece?: 'face' | 'reactor';
  holoStyle?: HoloFaceRenderStyle;
  onChangeCenterpiece?: (next: 'face' | 'reactor') => void;
  onChangeHoloStyle?: (next: HoloFaceRenderStyle) => void;
  onOpenRemote?: () => void;
  remoteRunning?: boolean;
  look?: HudLookSettings;
  onChangeLook?: (next: HudLookSettings) => void;
}

const DOCK_ITEMS: Array<{ id: NavView; label: string; icon: React.ComponentType<{ className?: string }> }> = [
  { id: 'camera', label: 'Camera', icon: Camera },
  { id: 'documents', label: 'Docs', icon: FileText },
  { id: 'browser', label: 'Browser', icon: Globe },
  { id: 'creative', label: '3D Studio', icon: Box },
  { id: 'android', label: 'Android', icon: Smartphone },
  { id: 'automations', label: 'Routines', icon: Workflow },
  { id: 'files', label: 'Files', icon: FolderOpen },
  { id: 'settings', label: 'Setup', icon: Settings },
];

const BACKDROPS: HudBackdropStyle[] = ['grid', 'hex', 'stars', 'clean'];
const MOTIONS: HudMotionLevel[] = ['full', 'calm', 'off'];

const RoundDockButton: React.FC<{
  label: string;
  icon: React.ComponentType<{ className?: string }>;
  active?: boolean;
  badgeDot?: boolean;
  title?: string;
  testId?: string;
  onClick: () => void;
}> = ({ label, icon: Icon, active = false, badgeDot = false, title, testId, onClick }) => (
  <button
    type="button"
    data-testid={testId}
    onClick={onClick}
    title={title ?? `Open ${label}`}
    className="group relative flex flex-col items-center justify-center w-[54px] cursor-pointer focus:outline-none"
  >
    <div className="relative w-9 h-9 flex items-center justify-center">
      {/* Mark LVIII dual glowing opposing ring arcs */}
      <svg viewBox="0 0 40 40" className="absolute inset-0 w-full h-full pointer-events-none" aria-hidden="true">
        <circle
          cx="20"
          cy="20"
          r="15"
          fill="rgba(0, 6, 10, 0.72)"
          stroke="var(--cockpit-pri, #00d4ff)"
          strokeOpacity={active ? '0.95' : '0.42'}
          strokeWidth="1.2"
          className="transition-all duration-150 group-hover:stroke-opacity-100"
        />
        <path
          d="M 29.8 7.5 A 17.5 17.5 0 0 1 36.2 15.6"
          fill="none"
          stroke="var(--cockpit-pri, #00d4ff)"
          strokeOpacity={active ? '1' : '0.78'}
          strokeWidth="2.1"
          className="transition-all duration-150 group-hover:stroke-opacity-100"
        />
        <path
          d="M 10.2 32.5 A 17.5 17.5 0 0 1 3.8 24.4"
          fill="none"
          stroke="var(--cockpit-pri, #00d4ff)"
          strokeOpacity={active ? '1' : '0.78'}
          strokeWidth="2.1"
          className="transition-all duration-150 group-hover:stroke-opacity-100"
        />
      </svg>
      {badgeDot && (
        <span className="absolute top-0.5 right-0.5 w-1.5 h-1.5 rounded-full bg-emerald-400 animate-pulse z-10" />
      )}
      <Icon
        className={`w-3.5 h-3.5 relative z-10 transition-colors ${
          active ? 'text-white' : 'text-[var(--cockpit-pri,#00d4ff)] group-hover:text-white'
        }`}
      />
    </div>
    <span
      className={`mt-1 font-display text-[7.5px] tracking-[0.14em] uppercase whitespace-nowrap transition-colors ${
        active ? 'text-white' : 'text-cyan-200/75 group-hover:text-white'
      }`}
    >
      {label}
    </span>
  </button>
);

export const CockpitDock: React.FC<CockpitDockProps> = ({
  onNavigate,
  toolCount = 0,
  daemonRunning = false,
  voiceState = 'idle',
  activeVoiceEngine = 'classic_offline',
  onToggleLiveEngine,
  centerpiece = 'face',
  holoStyle = 'hybrid',
  onChangeCenterpiece,
  onChangeHoloStyle,
  onOpenRemote,
  remoteRunning = false,
  look = DEFAULT_HUD_LOOK,
  onChangeLook,
}) => {
  const isLive = activeVoiceEngine === 'gemini_live';
  const [lookOpen, setLookOpen] = useState(false);
  const lookRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!lookOpen) return;
    const onOutside = (e: MouseEvent) => {
      if (lookRef.current && !lookRef.current.contains(e.target as Node)) {
        setLookOpen(false);
      }
    };
    document.addEventListener('mousedown', onOutside);
    return () => document.removeEventListener('mousedown', onOutside);
  }, [lookOpen]);

  return (
    <div className="w-full flex flex-col items-center gap-1.5 shrink-0 relative">
      {/* Mark LVIII Raised Chamfered Trapezoid Dock Plate */}
      <nav
        aria-label="Seyal AI tactical dock"
        className="relative flex items-center gap-0.5 sm:gap-1 px-5 sm:px-7 pt-2.5 pb-1.5 backdrop-blur-xl flex-wrap justify-center"
        style={{
          background:
            'linear-gradient(180deg, rgba(var(--cockpit-pri-rgb, 0, 212, 255), 0.13) 0%, rgba(1, 13, 20, 0.88) 100%)',
          clipPath: 'polygon(20px 0%, calc(100% - 20px) 0%, 100% 18px, 100% 100%, 0% 100%, 0% 18px)',
          boxShadow: '0 -2px 24px rgba(var(--cockpit-pri-rgb, 0, 212, 255), 0.12)',
        }}
      >
        {/* Top glowing edge accent rails */}
        <span
          aria-hidden="true"
          className="absolute top-0 left-7 w-10 h-[2px]"
          style={{ background: 'var(--cockpit-pri, #00d4ff)' }}
        />
        <span
          aria-hidden="true"
          className="absolute top-0 right-7 w-10 h-[2px]"
          style={{ background: 'var(--cockpit-pri, #00d4ff)' }}
        />
        <span
          aria-hidden="true"
          className="absolute top-0 inset-x-5 h-px opacity-45"
          style={{
            background:
              'linear-gradient(90deg, transparent, var(--cockpit-pri, #00d4ff), transparent)',
          }}
        />

        {DOCK_ITEMS.map(({ id, label, icon }) => (
          <RoundDockButton
            key={id}
            label={label}
            icon={icon}
            onClick={() => onNavigate?.(id)}
          />
        ))}

        {/* Phone Remote QR Modal Trigger */}
        <RoundDockButton
          label="Remote"
          icon={QrCode}
          testId="dock-remote-btn"
          badgeDot={remoteRunning}
          title="Open Phone Remote Control & QR Code"
          onClick={() => onOpenRemote?.()}
        />

        {/* Look popover trigger (keeps center HUD 100% spotless!) */}
        <div ref={lookRef} className="relative">
          <RoundDockButton
            label="Look"
            icon={SlidersHorizontal}
            testId="dock-look-btn"
            active={lookOpen}
            title="Customize centerpiece, accent, backdrop & motion"
            onClick={() => setLookOpen((v) => !v)}
          />

          {lookOpen && (
            <div
              role="dialog"
              aria-label="HUD appearance"
              className="absolute bottom-full right-0 mb-3 w-56 rounded-md bg-[#010d14]/96 border border-[var(--border-hover,rgba(0,212,255,0.45))] shadow-[0_0_28px_rgba(0,212,255,0.22)] backdrop-blur-2xl p-3 flex flex-col gap-2.5 z-50"
            >
              <div>
                <div className="font-mono text-[8px] tracking-[0.18em] text-cyan-400/75 uppercase mb-1">
                  Centerpiece
                </div>
                <div className="grid grid-cols-2 gap-1">
                  <button
                    type="button"
                    onClick={() => onChangeCenterpiece?.('face')}
                    className={`py-1 rounded-[2px] border font-mono text-[9px] uppercase tracking-wider cursor-pointer transition-colors ${
                      centerpiece === 'face'
                        ? 'border-cyan-400/65 bg-cyan-500/22 text-cyan-100'
                        : 'border-cyan-500/20 text-slate-400 hover:text-cyan-200'
                    }`}
                  >
                    Face
                  </button>
                  <button
                    type="button"
                    onClick={() => onChangeCenterpiece?.('reactor')}
                    className={`py-1 rounded-[2px] border font-mono text-[9px] uppercase tracking-wider cursor-pointer transition-colors ${
                      centerpiece === 'reactor'
                        ? 'border-cyan-400/65 bg-cyan-500/22 text-cyan-100'
                        : 'border-cyan-500/20 text-slate-400 hover:text-cyan-200'
                    }`}
                  >
                    Reactor
                  </button>
                </div>
              </div>

              {centerpiece === 'face' && (
                <div>
                  <div className="font-mono text-[8px] tracking-[0.18em] text-cyan-400/75 uppercase mb-1">
                    Face Style
                  </div>
                  <div className="grid grid-cols-2 gap-1">
                    <button
                      type="button"
                      onClick={() => onChangeHoloStyle?.('hybrid')}
                      className={`py-1 rounded-[2px] border font-mono text-[9px] uppercase tracking-wider cursor-pointer transition-colors ${
                        holoStyle === 'hybrid'
                          ? 'border-cyan-400/65 bg-cyan-500/22 text-cyan-100'
                          : 'border-cyan-500/20 text-slate-400 hover:text-cyan-200'
                      }`}
                    >
                      Hologram
                    </button>
                    <button
                      type="button"
                      onClick={() => onChangeHoloStyle?.('point_cloud')}
                      className={`py-1 rounded-[2px] border font-mono text-[9px] uppercase tracking-wider cursor-pointer transition-colors ${
                        holoStyle === 'point_cloud'
                          ? 'border-emerald-400/65 bg-emerald-500/20 text-emerald-200'
                          : 'border-cyan-500/20 text-slate-400 hover:text-cyan-200'
                      }`}
                    >
                      Point Cloud
                    </button>
                  </div>
                </div>
              )}

              <div>
                <div className="font-mono text-[8px] tracking-[0.18em] text-cyan-400/75 uppercase mb-1">
                  Accent
                </div>
                <div className="flex items-center justify-between gap-1.5">
                  {HUD_ACCENT_LIST.map((acc) => (
                    <button
                      key={acc.id}
                      type="button"
                      title={acc.label}
                      aria-label={`Accent ${acc.label}`}
                      onClick={() => onChangeLook?.({ ...look, accent: acc.id })}
                      className={`w-6 h-6 rounded-full border-2 cursor-pointer transition-transform ${
                        look.accent === acc.id
                          ? 'scale-110 border-white'
                          : 'border-transparent opacity-75 hover:opacity-100'
                      }`}
                      style={{
                        backgroundColor: acc.hex,
                        boxShadow: look.accent === acc.id ? `0 0 10px ${acc.hex}` : undefined,
                      }}
                    />
                  ))}
                </div>
              </div>

              <div>
                <div className="font-mono text-[8px] tracking-[0.18em] text-cyan-400/75 uppercase mb-1">
                  Backdrop
                </div>
                <div className="grid grid-cols-4 gap-1">
                  {BACKDROPS.map((bg) => (
                    <button
                      key={bg}
                      type="button"
                      onClick={() => onChangeLook?.({ ...look, backdrop: bg })}
                      className={`py-1 rounded-[2px] border font-mono text-[8.5px] uppercase cursor-pointer transition-colors ${
                        look.backdrop === bg
                          ? 'border-cyan-400/65 bg-cyan-500/22 text-cyan-100'
                          : 'border-cyan-500/20 text-slate-400 hover:text-cyan-200'
                      }`}
                    >
                      {bg}
                    </button>
                  ))}
                </div>
              </div>

              <div>
                <div className="font-mono text-[8px] tracking-[0.18em] text-cyan-400/75 uppercase mb-1">
                  Motion
                </div>
                <div className="grid grid-cols-3 gap-1">
                  {MOTIONS.map((m) => (
                    <button
                      key={m}
                      type="button"
                      onClick={() => onChangeLook?.({ ...look, motion: m })}
                      className={`py-1 rounded-[2px] border font-mono text-[8.5px] uppercase cursor-pointer transition-colors ${
                        look.motion === m
                          ? 'border-cyan-400/65 bg-cyan-500/22 text-cyan-100'
                          : 'border-cyan-500/20 text-slate-400 hover:text-cyan-200'
                      }`}
                    >
                      {m}
                    </button>
                  ))}
                </div>
              </div>
            </div>
          )}
        </div>
      </nav>

      {/* Bottom Telemetry & Hotkey Strip */}
      <div className="w-full flex items-center justify-between gap-3 px-2 py-0.5 border-t border-[var(--border,rgba(0,212,255,0.18))] font-mono text-[9px] tracking-[0.12em] uppercase text-slate-400/90">
        <div className="flex items-center gap-2.5 flex-wrap">
          <button
            type="button"
            onClick={onToggleLiveEngine}
            title={
              isLive
                ? 'Gemini Live real-time audio active — click to switch to Offline Faster-Whisper + WinRT'
                : 'Offline voice engine active — click to switch to Gemini Live real-time audio'
            }
            className={`flex items-center gap-1.5 px-1.5 py-0.5 rounded-[2px] border transition-colors cursor-pointer ${
              isLive
                ? 'border-emerald-500/45 bg-emerald-950/30 text-emerald-300 hover:bg-emerald-500/20'
                : 'border-cyan-500/35 bg-cyan-950/25 text-cyan-300 hover:bg-cyan-500/15'
            }`}
          >
            <span
              className={`w-1.5 h-1.5 rounded-full inline-block ${
                isLive ? 'bg-emerald-400 animate-pulse' : 'bg-cyan-400'
              }`}
            />
            {isLive ? 'ENGINE · SEYAL LIVE AUDIO' : 'ENGINE · SEYAL OFFLINE'}
          </button>
          <span className="hidden sm:inline text-slate-600">·</span>
          <span className="hidden sm:inline text-slate-300">
            TOOLS · <span className="text-cyan-200">{toolCount || '—'}</span>
          </span>
          <span className="hidden md:inline text-slate-600">·</span>
          <span className={`hidden md:inline ${daemonRunning ? 'text-emerald-400' : 'text-slate-400'}`}>
            DAEMON · {daemonRunning ? 'LIVE' : 'IDLE'}
          </span>
          <span className="text-slate-600">·</span>
          <span className="text-cyan-200">VOICE · {voiceState}</span>
        </div>

        <div className="hidden sm:flex items-center gap-3 text-slate-500 shrink-0">
          <span>
            <kbd className="text-cyan-300/85">F4</kbd> MUTE
          </span>
          <span>
            <kbd className="text-cyan-300/85">/</kbd> COMMAND
          </span>
          <span>
            <kbd className="text-cyan-300/85">ESC</kbd> INTERRUPT
          </span>
        </div>
      </div>
    </div>
  );
};
