import React, { useState, useEffect, useRef, useCallback } from 'react';
import {
  Shield,
  ShieldAlert,
  AlertTriangle,
  CheckCircle2,
  FolderOpen,
  Sliders,
  RotateCcw,
  EyeOff,
  StopCircle,
} from 'lucide-react';
import { api } from '../../../services/api';
import {
  defaultSafetySettings,
  SecurityProfilesCard,
  DestructiveActionSafeguardsCard,
  FinancialPrivacyMaskingCard,
  RestrictedZonesCard,
  EmergencyKillswitchCard,
} from './safety';
import type { SafetySettings } from './safety';

export type { SafetySettings };

export const SafetyTab: React.FC = () => {
  const [safetySettings, setSafetySettings] = useState<SafetySettings>(() => {
    try {
      const saved = localStorage.getItem('seyal_safety_config');
      return saved ? { ...defaultSafetySettings, ...JSON.parse(saved) } : defaultSafetySettings;
    } catch {
      return defaultSafetySettings;
    }
  });

  const [newBlacklistPath, setNewBlacklistPath] = useState('');
  const [newSafeWorkspace, setNewSafeWorkspace] = useState('');
  const [newBlockedApp, setNewBlockedApp] = useState('');
  const [confirmReset, setConfirmReset] = useState(false);
  const [toast, setToast] = useState<{ type: 'success' | 'error'; message: string } | null>(null);

  const settingsRef = useRef<SafetySettings>(safetySettings);
  const toastTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const sliderDebounceRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => {
    settingsRef.current = safetySettings;
  }, [safetySettings]);

  const showToast = useCallback((message: string, type: 'success' | 'error' = 'success') => {
    setToast({ type, message });
    if (toastTimerRef.current) clearTimeout(toastTimerRef.current);
    toastTimerRef.current = setTimeout(() => setToast(null), 4000);
  }, []);

  useEffect(() => {
    let active = true;
    const loadFromBackend = async () => {
      try {
        const res = await api.getSafetySettings();
        if (active && res) {
          const merged = { ...defaultSafetySettings, ...res };
          settingsRef.current = merged;
          setSafetySettings(merged);
          try {
            localStorage.setItem('seyal_safety_config', JSON.stringify(merged));
          } catch {
            // ignore
          }
        }
      } catch (err) {
        console.warn('Could not load backend safety settings:', err);
      }
    };
    void loadFromBackend();
    return () => {
      active = false;
      if (toastTimerRef.current) clearTimeout(toastTimerRef.current);
      if (sliderDebounceRef.current) clearTimeout(sliderDebounceRef.current);
    };
  }, []);

  const persistSafetySettings = useCallback(
    async (updated: SafetySettings, successMessage?: string) => {
      try {
        localStorage.setItem('seyal_safety_config', JSON.stringify(updated));
      } catch {
        // ignore
      }
      try {
        await api.updateSafetySettings(updated);
        if (successMessage) showToast(successMessage, 'success');
      } catch (err: any) {
        const detail = err?.response?.data?.detail || err?.message || 'Failed to sync safety policy';
        showToast(String(detail), 'error');
      }
    },
    [showToast]
  );

  const updateSafetySetting = <K extends keyof SafetySettings>(key: K, val: SafetySettings[K]) => {
    const updated: SafetySettings = { ...settingsRef.current, [key]: val };
    settingsRef.current = updated;
    setSafetySettings(updated);

    if (key === 'confirmationTimeoutSec') {
      try {
        localStorage.setItem('seyal_safety_config', JSON.stringify(updated));
      } catch {
        // ignore
      }
      if (sliderDebounceRef.current) clearTimeout(sliderDebounceRef.current);
      sliderDebounceRef.current = setTimeout(() => {
        void persistSafetySettings(settingsRef.current);
      }, 250);
      return;
    }

    void persistSafetySettings(updated);
  };

  const applyProfile = (profile: 'zero_trust' | 'balanced' | 'developer') => {
    let updated: SafetySettings;
    let msg: string;
    if (profile === 'zero_trust') {
      updated = {
        ...settingsRef.current,
        profile: 'zero_trust',
        requireConfirmDelete: true,
        requireConfirmTerminal: true,
        blockPaymentGateways: true,
        preventSelfKill: true,
        credentialProtection: true,
        maskApiKeys: true,
        maskCreditCards: true,
        maskPasswords: true,
        confirmationTimeoutSec: 15,
      };
      msg = 'Applied Zero-Trust Paranoid Guardrail profile';
    } else if (profile === 'developer') {
      updated = {
        ...settingsRef.current,
        profile: 'developer',
        requireConfirmDelete: false,
        requireConfirmTerminal: false,
        blockPaymentGateways: true,
        preventSelfKill: true,
        credentialProtection: true,
        maskApiKeys: true,
        maskCreditCards: true,
        maskPasswords: true,
        confirmationTimeoutSec: 60,
      };
      msg = 'Applied High-Velocity Developer profile';
    } else {
      updated = {
        ...settingsRef.current,
        profile: 'balanced',
        requireConfirmDelete: true,
        requireConfirmTerminal: true,
        blockPaymentGateways: true,
        preventSelfKill: true,
        credentialProtection: true,
        maskApiKeys: true,
        maskCreditCards: true,
        maskPasswords: true,
        confirmationTimeoutSec: 30,
      };
      msg = 'Applied Balanced Operator Guardrail profile';
    }
    settingsRef.current = updated;
    setSafetySettings(updated);
    void persistSafetySettings(updated, msg);
  };

  const handleResetToDefaults = () => {
    setConfirmReset(false);
    const freshDefaults: SafetySettings = {
      ...defaultSafetySettings,
      blacklistPaths: [...defaultSafetySettings.blacklistPaths],
      safeWorkspaces: [...defaultSafetySettings.safeWorkspaces],
      blockedApplications: [...defaultSafetySettings.blockedApplications],
    };
    settingsRef.current = freshDefaults;
    setSafetySettings(freshDefaults);
    void persistSafetySettings(freshDefaults, 'Reset safety guardrails to factory defaults');
  };

  const handleTriggerEmergencyStop = async () => {
    try {
      await api.emergencyStopTasks('EMERGENCY FREEZE initiated by Operator');
      showToast('EMERGENCY STOP EXECUTED: All background agent tasks frozen.', 'error');
    } catch (err: any) {
      showToast(
        `Emergency Stop failed: ${err?.response?.data?.detail || err?.message || err}`,
        'error'
      );
    }
  };

  const renderToggle = (checked: boolean, onChange: (val: boolean) => void) => (
    <button
      type="button"
      onClick={() => onChange(!checked)}
      className={`w-11 h-6 flex items-center rounded-full p-1 transition-colors cursor-pointer shrink-0 ${
        checked ? 'bg-cyan-500 justify-end shadow-sm shadow-cyan-500/50' : 'bg-slate-700 justify-start'
      }`}
    >
      <span className="w-4 h-4 rounded-full bg-white shadow-md transition-all" />
    </button>
  );

  // Dynamic Active Safeguards Count (8 total switches)
  const activeSafeguardsCount = [
    safetySettings.requireConfirmDelete,
    safetySettings.requireConfirmTerminal,
    safetySettings.blockPaymentGateways,
    safetySettings.preventSelfKill,
    safetySettings.credentialProtection,
    safetySettings.maskApiKeys,
    safetySettings.maskCreditCards,
    safetySettings.maskPasswords,
  ].filter(Boolean).length;

  const shieldLabel =
    activeSafeguardsCount === 8
      ? `STRICT (${activeSafeguardsCount}/8)`
      : activeSafeguardsCount >= 5
      ? `ACTIVE (${activeSafeguardsCount}/8)`
      : activeSafeguardsCount >= 1
      ? `REDUCED (${activeSafeguardsCount}/8)`
      : 'EXPOSED (0/8)';

  const shieldColorClass =
    activeSafeguardsCount >= 7
      ? 'text-emerald-400'
      : activeSafeguardsCount >= 4
      ? 'text-amber-300'
      : 'text-rose-400';

  return (
    <div className="flex-1 flex flex-col h-full overflow-y-auto custom-scrollbar animate-fadeIn">
      {/* Sticky Cyber Header */}
      <div className="px-6 sm:px-8 py-4 border-b border-rose-500/20 shrink-0 sticky top-0 bg-[#080e1d]/95 backdrop-blur-md z-40 shadow-lg shadow-black/40">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <div className="p-2.5 rounded-xl bg-rose-500/10 border border-rose-500/30 text-rose-400 shadow-sm shadow-rose-500/20">
              <ShieldAlert className="w-5 h-5 text-rose-400 animate-pulse" />
            </div>
            <div>
              <h2 className="text-base font-bold text-slate-100 flex items-center gap-2">
                <span>Safety & Operator Guardrails</span>
                <span className="px-2 py-0.5 text-[10px] uppercase font-mono tracking-wider font-semibold rounded-full bg-rose-500/10 text-rose-400 border border-rose-500/30">
                  Sandboxed
                </span>
              </h2>
              <p className="text-xs text-slate-400">
                Autonomous system boundaries, critical command approvals, and emergency execution freeze.
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2 self-start sm:self-auto">
            {confirmReset ? (
              <div className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-slate-900 border border-amber-500/50 text-xs">
                <span className="text-amber-200 font-medium">Reset all?</span>
                <button
                  type="button"
                  onClick={handleResetToDefaults}
                  className="px-2 py-0.5 rounded bg-amber-600 hover:bg-amber-500 text-white font-semibold cursor-pointer"
                >
                  Confirm
                </button>
                <button
                  type="button"
                  onClick={() => setConfirmReset(false)}
                  className="px-2 py-0.5 rounded bg-slate-800 hover:bg-slate-700 text-slate-300 cursor-pointer"
                >
                  Cancel
                </button>
              </div>
            ) : (
              <button
                type="button"
                onClick={() => setConfirmReset(true)}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-900/80 hover:bg-slate-800 border border-slate-700/60 hover:border-slate-600 text-xs font-medium text-slate-300 transition-all cursor-pointer"
                title="Reset to factory safe defaults"
              >
                <RotateCcw className="w-3.5 h-3.5 text-slate-400" />
                <span>Reset Defaults</span>
              </button>
            )}
            <button
              type="button"
              onClick={() => void handleTriggerEmergencyStop()}
              className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg bg-rose-600 hover:bg-rose-500 border border-rose-500 text-xs font-bold text-white shadow-md shadow-rose-950/50 transition-all cursor-pointer"
              title="Immediately freeze all running agent subprocesses"
            >
              <StopCircle className="w-3.5 h-3.5" />
              <span>Emergency Freeze</span>
            </button>
          </div>
        </div>

        {/* Top Security HUD Metrics Bar */}
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5 mt-3 pt-3 border-t border-slate-800/80 text-[11px]">
          <div className="px-3 py-2 rounded-lg bg-slate-900/60 border border-slate-800 flex items-center justify-between">
            <span className="text-slate-400 flex items-center gap-1.5">
              <Shield className={`w-3.5 h-3.5 ${shieldColorClass}`} />
              Shield Status:
            </span>
            <span className={`font-semibold font-mono ${shieldColorClass}`}>{shieldLabel}</span>
          </div>

          <div className="px-3 py-2 rounded-lg bg-slate-900/60 border border-slate-800 flex items-center justify-between">
            <span className="text-slate-400 flex items-center gap-1.5">
              <Sliders className="w-3.5 h-3.5 text-cyan-400" />
              Interceptors Active:
            </span>
            <span className="font-semibold text-cyan-300 font-mono">{activeSafeguardsCount} Rules</span>
          </div>

          <div className="px-3 py-2 rounded-lg bg-slate-900/60 border border-slate-800 flex items-center justify-between">
            <span className="text-slate-400 flex items-center gap-1.5">
              <FolderOpen className="w-3.5 h-3.5 text-rose-400" />
              Protected Paths:
            </span>
            <span className="font-semibold text-rose-300 font-mono">{safetySettings.blacklistPaths.length} Zones</span>
          </div>

          <div className="px-3 py-2 rounded-lg bg-slate-900/60 border border-slate-800 flex items-center justify-between">
            <span className="text-slate-400 flex items-center gap-1.5">
              <EyeOff className="w-3.5 h-3.5 text-amber-400" />
              Masked Apps:
            </span>
            <span className="font-semibold text-amber-300 font-mono">{safetySettings.blockedApplications.length} Apps</span>
          </div>
        </div>
      </div>

      {/* Toast Notification Banner */}
      {toast && (
        <div
          className={`mx-6 sm:mx-8 mt-4 text-xs px-4 py-2.5 rounded-lg flex items-center gap-2.5 shadow-lg border animate-in fade-in ${
            toast.type === 'error'
              ? 'bg-rose-950/80 border-rose-500/40 text-rose-200 shadow-rose-950/50'
              : 'bg-emerald-950/80 border-emerald-500/40 text-emerald-200 shadow-emerald-950/50'
          }`}
        >
          {toast.type === 'error' ? (
            <AlertTriangle className="w-4 h-4 text-rose-400 shrink-0" />
          ) : (
            <CheckCircle2 className="w-4 h-4 text-emerald-400 shrink-0" />
          )}
          <span className="font-medium">{toast.message}</span>
        </div>
      )}

      {/* Main Content Body */}
      <div className="p-6 sm:p-8 space-y-6 w-full max-w-5xl mx-auto">
        {/* 1. 1-Click Security Profiles */}
        <SecurityProfilesCard
          currentProfile={safetySettings.profile}
          onApplyProfile={applyProfile}
        />

        {/* 2. Destructive Action Safeguards */}
        <DestructiveActionSafeguardsCard
          safetySettings={safetySettings}
          updateSafetySetting={updateSafetySetting}
          renderToggle={renderToggle}
        />

        {/* 3 & 4. Financial & PII Masking */}
        <FinancialPrivacyMaskingCard
          safetySettings={safetySettings}
          updateSafetySetting={updateSafetySetting}
          renderToggle={renderToggle}
        />

        {/* 5 & 6. Restricted Zones & Blacklists */}
        <RestrictedZonesCard
          safetySettings={safetySettings}
          updateSafetySetting={updateSafetySetting}
          newBlacklistPath={newBlacklistPath}
          setNewBlacklistPath={setNewBlacklistPath}
          newSafeWorkspace={newSafeWorkspace}
          setNewSafeWorkspace={setNewSafeWorkspace}
          newBlockedApp={newBlockedApp}
          setNewBlockedApp={setNewBlockedApp}
        />

        {/* 7. Emergency Killswitch Hero */}
        <EmergencyKillswitchCard
          onTriggerEmergencyStop={() => void handleTriggerEmergencyStop()}
        />
      </div>
    </div>
  );
};

export default SafetyTab;
