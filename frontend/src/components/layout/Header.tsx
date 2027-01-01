import React, { useState, useEffect, useRef } from 'react';
import { Power, Mic, MicOff, RotateCcw, LayoutGrid } from 'lucide-react';
import { useSeyalAi, type NavView } from '../../context/SeyalAiContext';
import { useAuth } from '../../context/AuthContext';
import { useVoice } from '../../context/VoiceContext';
import { SoundWaveVisualizer } from '../common/SoundWaveVisualizer';
import { UserAccountMenu } from '../profile/UserAccountMenu';
import { useUserProfile } from '../profile/useUserProfile';
import { GENERAL_SETTINGS_EVENT } from '../../utils/appearance';
import appLogo from '../../assets/app-logo.png';

const LoginPage = React.lazy(() => import('../auth/LoginPage').then((m) => ({ default: m.LoginPage })));
const EditProfileModal = React.lazy(() => import('../profile/EditProfileModal').then((m) => ({ default: m.EditProfileModal })));
const HelpModal = React.lazy(() => import('../profile/HelpModal').then((m) => ({ default: m.HelpModal })));

export const Header: React.FC = () => {
  const {
    identity,
    health,
    triggerEmergencyStop,
    resetChatContext,
    openHeroLogo,
    closeHeroLogo,
    isHeroLogoOpen,
    isHeroLogoClosing,
    setActiveView,
    activeView,
    openSettingsTab,
    setUserProfileAvatar,
  } = useSeyalAi();
  const { user, signOut } = useAuth();
  const {
    voiceState,
    isListening,
    isMuted,
    error: voiceError,
    startContinuousListening,
    stopListening,
    setIsMuted,
  } = useVoice();

  const handleHeaderMicToggle = () => {
    if (isListening && !isMuted) {
      stopListening();
      setIsMuted(true);
    } else {
      setIsMuted(false);
      startContinuousListening();
    }
  };
  const [timeStr, setTimeStr] = useState<string>('');
  const [dateStr, setDateStr] = useState<string>('');
  const [panelsOpen, setPanelsOpen] = useState<boolean>(false);
  const panelsRef = useRef<HTMLDivElement | null>(null);

  const navPanels: Array<{ id: NavView; label: string }> = [
    { id: 'assistant', label: 'Voice Agent' },
    { id: 'camera', label: 'Camera Vision' },
    { id: 'documents', label: 'Document Studio' },
    { id: 'browser', label: 'Browser & Research' },
    { id: 'creative', label: '3D & Creative Studio' },
    { id: 'android', label: 'Android Control' },
    { id: 'system', label: 'System Control' },
    { id: 'applications', label: 'Applications' },
    { id: 'files', label: 'Files OS' },
    { id: 'devices', label: 'Devices' },
    { id: 'automations', label: 'Automations' },
    { id: 'activity', label: 'Activity Log' },
    { id: 'settings', label: 'Settings' },
  ];

  const {
    profileMenuOpen,
    setProfileMenuOpen,
    profileMenuRef,
    customDisplayName,
    customUsername,
    avatarImage,
    isEditProfileOpen,
    setIsEditProfileOpen,
    isHelpModalOpen,
    setIsHelpModalOpen,
    isAddAccountModalOpen,
    setIsAddAccountModalOpen,
    userName,
    displayUserEmail,
    getInitials,
    handleSaveProfile,
  } = useUserProfile({
    user,
    identity,
    setUserProfileAvatar,
  });

  const [timeFormat, setTimeFormat] = useState<'12h' | '24h'>(() => {
    try {
      const saved = localStorage.getItem('seyal_general_config');
      if (saved) {
        const parsed = JSON.parse(saved);
        if (parsed.timeFormat === '12h' || parsed.timeFormat === '24h') return parsed.timeFormat;
      }
    } catch {
      // ignore
    }
    return '12h';
  });

  useEffect(() => {
    const onSettingsChanged = (ev: Event) => {
      const detail = (ev as CustomEvent)?.detail;
      if (detail?.timeFormat === '12h' || detail?.timeFormat === '24h') {
        setTimeFormat(detail.timeFormat);
      }
    };
    window.addEventListener(GENERAL_SETTINGS_EVENT, onSettingsChanged);
    return () => window.removeEventListener(GENERAL_SETTINGS_EVENT, onSettingsChanged);
  }, []);

  useEffect(() => {
    const updateTime = () => {
      const now = new Date();
      setTimeStr(
        now.toLocaleTimeString('en-US', {
          hour12: timeFormat === '12h',
          hour: '2-digit',
          minute: '2-digit',
          second: '2-digit',
        })
      );
      setDateStr(
        now.toLocaleDateString('en-US', {
          weekday: 'short',
          month: 'short',
          day: '2-digit',
          year: 'numeric',
        }).toUpperCase()
      );
    };

    updateTime();
    const interval = setInterval(updateTime, 1000);
    return () => clearInterval(interval);
  }, [timeFormat]);

  useEffect(() => {
    if (!profileMenuOpen && !panelsOpen) return;
    const handleOutside = (e: MouseEvent) => {
      if (profileMenuOpen && profileMenuRef.current && !profileMenuRef.current.contains(e.target as Node)) {
        setProfileMenuOpen(false);
      }
      if (panelsOpen && panelsRef.current && !panelsRef.current.contains(e.target as Node)) {
        setPanelsOpen(false);
      }
    };
    document.addEventListener('mousedown', handleOutside);
    return () => document.removeEventListener('mousedown', handleOutside);
  }, [profileMenuOpen, panelsOpen, profileMenuRef, setProfileMenuOpen]);

  const handleNewSession = async () => {
    await resetChatContext();
    setActiveView('assistant');
  };

  const assistantName = identity?.assistant_name || 'Seyal AI';

  return (
    <header className="rounded-none border-t-0 border-x-0 border-b border-cyan-500/25 px-5 py-2 flex items-center justify-between z-30 sticky top-0 bg-[#00060a]/95 backdrop-blur-xl shadow-[0_4px_24px_rgba(0,0,0,0.55)]">

      {/* LEFT — Brand + Assistant Name + AI Model */}
      <div className="flex items-center gap-3 shrink-0">
        <div className="flex flex-col leading-none">
          <h1 className="font-display font-black text-xl tracking-[0.18em] text-cyan-50 uppercase leading-none">
            Seyal <span className="text-cyan-400">AI</span>
          </h1>
          <span className="mt-0.5 font-mono text-[8px] tracking-[0.22em] text-cyan-400/70 uppercase">
            {assistantName} · Personal AI OS
          </span>
        </div>
        {health?.llm_providers?.length ? (
          <span className="hidden sm:inline-flex items-center gap-1.5 px-2 py-0.5 rounded-[2px] border border-emerald-500/35 bg-emerald-950/35 text-[10px] font-mono text-emerald-300 uppercase tracking-wider">
            <span className="w-1.5 h-1.5 rounded-full bg-emerald-400 animate-pulse" />
            {health.llm_providers.join(', ').toUpperCase()} LIVE
          </span>
        ) : null}
      </div>

      {/* CENTER — Clickable Live Microphone Toggle + Animated Sound Wave */}
      <button
        type="button"
        onClick={handleHeaderMicToggle}
        title={
          voiceError
            ? `Voice notice: ${voiceError} — Click to retry microphone`
            : isListening && !isMuted
            ? 'Microphone is ON & listening — Click to mute'
            : 'Microphone is OFF — Click to start listening'
        }
        className={`flex items-center gap-2.5 px-4 py-1.5 rounded-full border transition-all cursor-pointer ${
          isListening && !isMuted
            ? 'bg-emerald-950/50 border-emerald-500/50 hover:border-emerald-400 shadow-[0_0_14px_rgba(16,185,129,0.2)]'
            : voiceError
            ? 'bg-rose-950/50 border-rose-500/50 hover:border-rose-400'
            : 'bg-slate-900/60 border-slate-800 hover:border-cyan-500/50'
        }`}
      >
        {isListening && !isMuted ? (
          <Mic className="w-4 h-4 text-emerald-400 shrink-0 animate-pulse" />
        ) : (
          <MicOff className="w-4 h-4 text-rose-400 shrink-0" />
        )}
        <SoundWaveVisualizer state={voiceState} barCount={10} />
        <span className="font-tech text-xs font-semibold uppercase tracking-wider text-slate-300 whitespace-nowrap">
          MIC:{' '}
          <span className={isListening && !isMuted ? 'text-emerald-400' : 'text-cyan-400'}>
            {isMuted ? 'MUTED' : voiceState}
          </span>
        </span>
      </button>

      {/* RIGHT — Clock · New Session · Kill Switch · Profile · Hero Logo */}
      <div className="flex items-center gap-3 shrink-0">

        {/* Clock + Date */}
        <div className="text-right hidden md:block">
          <div className="font-mono font-bold text-sm text-cyan-200 tracking-wider leading-tight">
            {timeStr || '00:00:00'}
          </div>
          <div className="font-tech text-[9px] text-slate-500 tracking-widest">
            {dateStr || ''}
          </div>
        </div>

        <span className="hidden md:block w-px h-7 bg-slate-800" />

        {/* PANELS (Quick Switcher for Secondary OS Views) */}
        <div ref={panelsRef} className="relative shrink-0">
          <button
            type="button"
            onClick={(e) => {
              e.stopPropagation();
              setPanelsOpen((prev) => !prev);
            }}
            className="px-2.5 py-1.5 rounded-lg bg-slate-900/80 hover:bg-slate-800 border border-slate-700/70 hover:border-cyan-500/40 text-xs font-tech font-semibold text-slate-200 flex items-center gap-1.5 transition-all cursor-pointer"
            title="Switch between System, Applications, Files, Devices, Automations, and Activity views"
          >
            <LayoutGrid className="w-3.5 h-3.5 text-cyan-400" />
            <span className="hidden sm:inline">PANELS</span>
          </button>

          {panelsOpen && (
            <div
              onMouseDown={(e) => e.stopPropagation()}
              className="absolute right-0 top-full mt-2 w-48 bg-[#141619] border border-slate-700/80 rounded-2xl p-1.5 shadow-2xl z-[100] backdrop-blur-2xl"
            >
              {navPanels.map((panel) => {
                const isActive = activeView === panel.id;
                return (
                  <button
                    key={panel.id}
                    type="button"
                    onClick={() => {
                      setActiveView(panel.id);
                      setPanelsOpen(false);
                    }}
                    className={`w-full text-left px-3 py-1.5 rounded-lg text-xs font-medium transition-all cursor-pointer ${
                      isActive
                        ? 'bg-cyan-500/20 text-cyan-300 border border-cyan-500/30'
                        : 'text-slate-300 hover:text-white hover:bg-slate-800/70'
                    }`}
                  >
                    {panel.label}
                  </button>
                );
              })}
            </div>
          )}
        </div>

        {/* NEW SESSION (Clear temporary In-RAM context) */}
        <button
          type="button"
          onClick={handleNewSession}
          className="px-2.5 py-1.5 rounded-lg bg-slate-900/80 hover:bg-slate-800 border border-slate-700/70 hover:border-cyan-500/40 text-xs font-tech font-semibold text-cyan-200 flex items-center gap-1.5 transition-all cursor-pointer shrink-0"
          title="Clear current RAM session & start fresh"
        >
          <RotateCcw className="w-3.5 h-3.5 text-cyan-400" />
          <span className="hidden sm:inline">NEW SESSION</span>
        </button>

        {/* KILL SWITCH */}
        <button
          type="button"
          onClick={triggerEmergencyStop}
          className="cyber-btn cyber-btn-danger px-3 py-1.5 text-xs font-tech font-bold flex items-center gap-1.5 shrink-0"
          title="Universal Kill Switch — Emergency Stop All Autonomous Actions"
        >
          <Power className="w-3.5 h-3.5" />
          <span className="hidden sm:inline">KILL SWITCH</span>
        </button>

        {/* User Profile & Settings Dropdown */}
        <div ref={profileMenuRef} className="relative shrink-0">
          <button
            type="button"
            onClick={(e) => {
              e.stopPropagation();
              setProfileMenuOpen((prev) => !prev);
            }}
            className="w-8 h-8 rounded-full bg-cyan-600/25 hover:bg-cyan-600/40 text-cyan-200 border border-cyan-500/40 flex items-center justify-center text-xs font-bold overflow-hidden transition-all cursor-pointer"
            title={`${userName} — Account & Settings`}
          >
            {avatarImage ? (
              <img src={avatarImage} alt={userName} className="w-full h-full object-cover" />
            ) : (
              getInitials(userName)
            )}
          </button>

          <UserAccountMenu
            isOpen={profileMenuOpen}
            onClose={() => setProfileMenuOpen(false)}
            userName={userName}
            userEmail={displayUserEmail}
            avatarImage={avatarImage}
            getInitials={getInitials}
            onOpenUpgradePlan={() => openSettingsTab('upgrade_plan')}
            onOpenPersonalization={() => openSettingsTab('personalization')}
            onOpenProfile={() => setIsEditProfileOpen(true)}
            onOpenSettings={() => openSettingsTab('general')}
            onOpenHelp={() => setIsHelpModalOpen(true)}
            onAddAccount={() => setIsAddAccountModalOpen(true)}
            onSignOut={signOut}
            accountsFlyoutSide="left"
            className="right-0 top-full mt-2 w-60"
          />
        </div>

        {/* Conversational Computer Use Agent Logo */}
        <button
          type="button"
          onClick={(e) => {
            e.stopPropagation();
            if (activeView !== 'assistant' && activeView !== 'computer_use') {
              setActiveView('assistant');
              openHeroLogo();
            } else if (isHeroLogoOpen && !isHeroLogoClosing) {
              closeHeroLogo();
            } else {
              openHeroLogo();
            }
          }}
          className="relative shrink-0 group focus:outline-none cursor-pointer transition-transform hover:scale-110 active:scale-95"
          title={isHeroLogoOpen && !isHeroLogoClosing ? 'Click to close Center Hero Logo Popup' : 'Click to open Center Hero Logo Popup'}
          id="header-hero-logo-btn"
        >
          <div className={`w-9 h-9 rounded-full overflow-hidden border-2 shadow-[0_0_14px_rgba(0,240,255,0.5)] group-hover:shadow-[0_0_22px_rgba(0,240,255,0.8)] bg-slate-950 transition-all duration-300 ${isHeroLogoOpen && !isHeroLogoClosing ? 'border-cyan-400 ring-2 ring-cyan-400/40' : 'border-cyan-400/60 group-hover:border-cyan-300'}`}>
            <img
              src={appLogo}
              alt="Seyal AI Agent"
              className="w-full h-full object-cover rounded-full group-hover:rotate-6 transition-transform duration-300"
            />
          </div>
          <span className="absolute bottom-0 right-0 w-2.5 h-2.5 rounded-full bg-cyan-400 border-2 border-slate-950 animate-ping" />
          <span className="absolute bottom-0 right-0 w-2.5 h-2.5 rounded-full bg-cyan-400 border-2 border-slate-950" />
        </button>

      </div>

      <React.Suspense fallback={null}>
        <EditProfileModal
          isOpen={isEditProfileOpen}
          onClose={() => setIsEditProfileOpen(false)}
          currentDisplayName={customDisplayName}
          currentUsername={customUsername}
          currentAvatarImage={avatarImage}
          getInitials={getInitials}
          onSave={handleSaveProfile}
        />
        <HelpModal
          isOpen={isHelpModalOpen}
          onClose={() => setIsHelpModalOpen(false)}
        />
        {isAddAccountModalOpen && (
          <LoginPage
            isModal
            onClose={() => setIsAddAccountModalOpen(false)}
            onSuccess={() => {
              setIsAddAccountModalOpen(false);
              setProfileMenuOpen(false);
            }}
          />
        )}
      </React.Suspense>
    </header>
  );
};
