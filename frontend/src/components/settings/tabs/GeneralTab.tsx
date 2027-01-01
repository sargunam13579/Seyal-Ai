import React, { useState, useEffect, useCallback } from 'react';
import { Settings, RefreshCw } from 'lucide-react';
import { useSeyalAi } from '../../../context/SeyalAiContext';
import { useVoice } from '../../../context/VoiceContext';
import { api } from '../../../services/api';
import { settingsApi } from '../../../services/api/settings';
import { systemApi } from '../../../services/api/system';
import { applyAppearanceSettings } from '../../../utils/appearance';
import {
  defaultGeneralSettings,
  DEFAULT_SHORTCUTS,
  SystemBehaviorCard,
  AppearanceCard,
  LanguageRegionalCard,
  PersonaAssistantCard,
  GlobalHotkeysCard,
  DiagnosticsTelemetryCard,
  AboutUpdatesCard,
} from './general';
import type { GeneralSettings, HotkeyItem } from './general';

export type { HotkeyItem, GeneralSettings };

export const GeneralTab: React.FC = () => {
  const { identity, requestNameChange, refreshState, isBackendConnected } = useSeyalAi();
  const { setRecognitionLang } = useVoice();

  // Settings State hydrated from cache then synced with backend /api/settings/general
  const [settings, setSettings] = useState<GeneralSettings>(() => {
    try {
      const saved = localStorage.getItem('seyal_general_config');
      return saved ? { ...defaultGeneralSettings, ...JSON.parse(saved) } : defaultGeneralSettings;
    } catch {
      return defaultGeneralSettings;
    }
  });

  // Assistant Name state
  const [targetName, setTargetName] = useState('');
  const [nameChangeStatus, setNameChangeStatus] = useState<string | null>(null);
  const [pendingRename, setPendingRename] = useState<string | null>(null);
  const [isChangingName, setIsChangingName] = useState(false);

  // Updates & Logs state
  const [isCheckingUpdate, setIsCheckingUpdate] = useState(false);
  const [updateStatus, setUpdateStatus] = useState<string | null>(null);
  const [logsNotice, setLogsNotice] = useState<string | null>(null);

  // Keyboard Shortcuts state
  const [shortcuts, setShortcuts] = useState<HotkeyItem[]>(() => {
    try {
      const saved = localStorage.getItem('seyal_custom_shortcuts');
      return saved ? JSON.parse(saved) : DEFAULT_SHORTCUTS;
    } catch {
      return DEFAULT_SHORTCUTS;
    }
  });
  const [recordingId, setRecordingId] = useState<string | null>(null);
  const [shortcutToast, setShortcutToast] = useState<string | null>(null);

  // Live Diagnostics & Telemetry state
  const [isProbing, setIsProbing] = useState(false);
  const [probeResult, setProbeResult] = useState<string | null>(null);
  const [diagnosticsLatency, setDiagnosticsLatency] = useState<number | null>(null);
  const [processMemoryMb, setProcessMemoryMb] = useState<number | null>(null);
  const [dbSizeMb, setDbSizeMb] = useState<number | null>(null);
  const [cacheNotice, setCacheNotice] = useState<string | null>(null);

  // Updates & Channel state
  const [updateChannel, setUpdateChannelState] = useState<'stable' | 'beta'>('stable');
  const [autoDownloadUpdates, setAutoDownloadUpdatesState] = useState<boolean>(true);
  const [showChangelog, setShowChangelog] = useState<boolean>(false);
  const [appVersion, setAppVersion] = useState<string>('0.1.7');

  // Hydrate persisted general settings + live metrics from backend & Electron
  useEffect(() => {
    let cancelled = false;
    const probeStart = performance.now();

    settingsApi
      .getGeneralSettings()
      .then((resp) => {
        if (cancelled) return;
        const rtt = Math.max(1, Math.round(performance.now() - probeStart));
        setDiagnosticsLatency(rtt);
        if (typeof resp.processMemoryMb === 'number') setProcessMemoryMb(resp.processMemoryMb);
        if (typeof resp.dbSizeMb === 'number') setDbSizeMb(resp.dbSizeMb);

        setSettings((prev) => {
          const next: GeneralSettings = {
            ...prev,
            launchOnStartup: resp.launchOnStartup ?? prev.launchOnStartup,
            startMinimized: resp.startMinimized ?? prev.startMinimized,
            minimizeToTrayOnClose:
              resp.minimizeToTrayOnClose ?? resp.minimizeToTray ?? prev.minimizeToTrayOnClose,
            alwaysOnTop: resp.alwaysOnTop ?? prev.alwaysOnTop,
            hardwareAcceleration: resp.hardwareAcceleration ?? prev.hardwareAcceleration,
            theme:
              resp.theme === 'cyber-dark' || resp.theme === 'oled-black' || resp.theme === 'deep-slate'
                ? resp.theme
                : prev.theme,
            accentColor:
              resp.accentColor === 'cyan' ||
              resp.accentColor === 'emerald' ||
              resp.accentColor === 'violet' ||
              resp.accentColor === 'amber'
                ? resp.accentColor
                : prev.accentColor,
            uiDensity:
              resp.uiDensity === 'compact' ||
              resp.uiDensity === 'standard' ||
              resp.uiDensity === 'spacious'
                ? resp.uiDensity
                : prev.uiDensity,
            language:
              resp.language === 'en' ||
              resp.language === 'ta' ||
              resp.language === 'hi' ||
              resp.language === 'tanglish'
                ? resp.language
                : prev.language,
            timeFormat:
              resp.timeFormat === '12h' || resp.timeFormat === '24h'
                ? resp.timeFormat
                : prev.timeFormat,
            responseVerbosity:
              resp.responseVerbosity === 'concise' ||
              resp.responseVerbosity === 'balanced' ||
              resp.responseVerbosity === 'detailed'
                ? resp.responseVerbosity
                : prev.responseVerbosity,
            showThinkingSteps: resp.showThinkingSteps ?? prev.showThinkingSteps,
            soundChimeOnComplete: resp.soundChimeOnComplete ?? prev.soundChimeOnComplete,
          };
          applyAppearanceSettings({
            theme: next.theme,
            accentColor: next.accentColor,
            uiDensity: next.uiDensity,
            timeFormat: next.timeFormat,
          });
          try {
            localStorage.setItem('seyal_general_config', JSON.stringify(next));
          } catch {
            // ignore
          }
          return next;
        });

        if (resp.updateChannel === 'stable' || resp.updateChannel === 'beta') {
          setUpdateChannelState(resp.updateChannel);
        }
        if (typeof resp.autoDownloadUpdates === 'boolean') {
          setAutoDownloadUpdatesState(resp.autoDownloadUpdates);
        }
        if (resp.appVersion) setAppVersion(resp.appVersion);
        if (Array.isArray(resp.shortcuts) && resp.shortcuts.length > 0) {
          setShortcuts(resp.shortcuts as unknown as HotkeyItem[]);
        }
      })
      .catch(() => {});

    const electron = (window as any).electronAPI;
    if (electron?.getAutoLaunch) {
      electron
        .getAutoLaunch()
        .then((val: boolean) => {
          if (!cancelled) {
            setSettings((prev) => ({ ...prev, launchOnStartup: Boolean(val) }));
          }
        })
        .catch(() => {});
    }
    if (electron?.getAppVersion) {
      electron
        .getAppVersion()
        .then((v: string) => {
          if (!cancelled && v) setAppVersion(v);
        })
        .catch(() => {});
    }

    return () => {
      cancelled = true;
    };
  }, []);

  const updateSetting = <K extends keyof GeneralSettings>(key: K, val: GeneralSettings[K]) => {
    setSettings((prev) => {
      const updated = { ...prev, [key]: val };
      try {
        localStorage.setItem('seyal_general_config', JSON.stringify(updated));
      } catch (e) {
        console.error('Failed to save general settings:', e);
      }
      applyAppearanceSettings({
        theme: updated.theme,
        accentColor: updated.accentColor,
        uiDensity: updated.uiDensity,
        timeFormat: updated.timeFormat,
      });
      return updated;
    });

    // Persist every field to backend /api/settings/general
    void settingsApi.updateGeneralSettings({ [key]: val } as any).catch(() => {});

    // Sync voice recognition language immediately when primary language changes
    if (key === 'language') {
      const langMap: Record<string, string> = {
        en: 'en-IN',
        ta: 'ta-IN',
        tanglish: 'auto',
        hi: 'hi-IN',
      };
      const mapped = langMap[String(val)] || 'auto';
      setRecognitionLang(mapped);
      void api.updateVoiceConfig({ language: mapped }).catch(() => {});
    }

    // Native Electron Side-Effects
    const electron = (window as any).electronAPI;
    if (electron) {
      if (key === 'alwaysOnTop' && electron.setAlwaysOnTop) {
        void electron.setAlwaysOnTop(val);
      } else if (key === 'launchOnStartup' && electron.setAutoLaunch) {
        void electron.setAutoLaunch(val);
      } else if (key === 'minimizeToTrayOnClose' && electron.setMinimizeToTray) {
        void electron.setMinimizeToTray(val);
      }
    }
  };

  const setUpdateChannel = (channel: 'stable' | 'beta') => {
    setUpdateChannelState(channel);
    void settingsApi.updateGeneralSettings({ updateChannel: channel }).catch(() => {});
  };

  const setAutoDownloadUpdates = (val: boolean) => {
    setAutoDownloadUpdatesState(val);
    void settingsApi.updateGeneralSettings({ autoDownloadUpdates: val }).catch(() => {});
  };

  const handleNameChangeRequest = async (requestedName?: string) => {
    const finalName = (requestedName || targetName).trim();
    if (!finalName) return;
    setIsChangingName(true);
    setNameChangeStatus(null);
    setPendingRename(null);

    try {
      const prompt = await requestNameChange(finalName);
      setPendingRename(finalName);
      setNameChangeStatus(
        prompt || `Confirm renaming assistant callsign to "${finalName}"?`
      );
      setTargetName('');
    } catch (err: any) {
      setNameChangeStatus(`Failed: ${err?.response?.data?.detail || err.message}`);
    } finally {
      setIsChangingName(false);
    }
  };

  const handleConfirmRename = async (confirmed: boolean) => {
    setIsChangingName(true);
    try {
      const res = await api.confirmPendingAction(confirmed);
      setPendingRename(null);
      setNameChangeStatus(
        res?.message ||
          (confirmed ? 'Assistant persona renamed successfully.' : 'Rename cancelled.')
      );
      await refreshState();
      setTimeout(() => setNameChangeStatus(null), 5000);
    } catch (err: any) {
      setNameChangeStatus(`Confirmation failed: ${err?.response?.data?.detail || err.message}`);
    } finally {
      setIsChangingName(false);
    }
  };

  const handleUpdateShortcut = useCallback((id: string, newKeys: string[]) => {
    setShortcuts((prev) => {
      const updated = prev.map((sc) => (sc.id === id ? { ...sc, keys: newKeys } : sc));
      try {
        localStorage.setItem('seyal_custom_shortcuts', JSON.stringify(updated));
      } catch {
        // ignore
      }
      void settingsApi.updateGeneralSettings({ shortcuts: updated as any }).catch(() => {});
      return updated;
    });
    setShortcutToast(`Shortcut saved: ${newKeys.join(' + ')}`);
    setTimeout(() => setShortcutToast(null), 3500);
  }, []);

  const handleResetShortcuts = () => {
    setShortcuts(DEFAULT_SHORTCUTS);
    localStorage.removeItem('seyal_custom_shortcuts');
    void settingsApi.updateGeneralSettings({ shortcuts: DEFAULT_SHORTCUTS as any }).catch(() => {});
    setShortcutToast('All shortcuts restored to factory defaults.');
    setTimeout(() => setShortcutToast(null), 3500);
  };

  const handleCheckUpdate = async () => {
    setIsCheckingUpdate(true);
    setUpdateStatus(null);
    try {
      const electron = (window as any).electronAPI;
      if (electron?.checkForUpdates) {
        const res = await electron.checkForUpdates();
        if (res?.error) {
          setUpdateStatus(
            `Update check notice: ${res.error} (Installed v${res.currentVersion || appVersion})`
          );
        } else if (res?.updateAvailable) {
          setUpdateStatus(`Update available: v${res.latestVersion} (Current v${res.currentVersion})`);
        } else {
          setUpdateStatus(`You are up to date (v${res?.currentVersion || appVersion}).`);
        }
      } else {
        const health = await systemApi.getHealth();
        setUpdateStatus(`Running Seyal AI API v${health.version || appVersion} (Web/Dev mode).`);
      }
    } catch (err: any) {
      setUpdateStatus(`Update check failed: ${err?.message || 'Backend unreachable'}`);
    } finally {
      setIsCheckingUpdate(false);
      setTimeout(() => setUpdateStatus(null), 6000);
    }
  };

  const handleRunProbe = async () => {
    setIsProbing(true);
    setProbeResult(null);
    const start = performance.now();
    try {
      const [health, ready, gen] = await Promise.all([
        systemApi.getHealth(),
        systemApi.getReady(),
        settingsApi.getGeneralSettings(),
      ]);
      const latency = Math.max(1, Math.round(performance.now() - start));
      setDiagnosticsLatency(latency);
      if (typeof gen.processMemoryMb === 'number') setProcessMemoryMb(gen.processMemoryMb);
      if (typeof gen.dbSizeMb === 'number') setDbSizeMb(gen.dbSizeMb);
      const subsystemCount = Object.keys(ready?.subsystems || {}).length;
      setProbeResult(
        `Backend ${health.status} (v${health.version}) • Live HTTP round-trip: ${latency}ms • ${subsystemCount} subsystems verified.`
      );
    } catch (err: any) {
      setProbeResult(`Diagnostics probe failed: ${err?.message || 'Backend unreachable'}`);
    } finally {
      setIsProbing(false);
      setTimeout(() => setProbeResult(null), 6000);
    }
  };

  const handleClearCaches = async () => {
    try {
      sessionStorage.clear();
      const cleaned = await systemApi.cleanStorage('logs');
      setCacheNotice(
        `Temporary caches cleared and logs rotated (${cleaned.freedMb} MB reclaimed).`
      );
    } catch {
      setCacheNotice('Browser session cache cleared.');
    }
    setTimeout(() => setCacheNotice(null), 4000);
  };

  const handleExportHealthReport = () => {
    const report = {
      application: 'Seyal AI Desktop',
      version: appVersion,
      backend_status: isBackendConnected ? 'online' : 'offline',
      rpc_latency_ms: diagnosticsLatency,
      process_memory_mb: processMemoryMb,
      sqlite_db_mb: dbSizeMb,
      system_theme: settings.theme,
      accent_color: settings.accentColor,
      ui_density: settings.uiDensity,
      language: settings.language,
      time_format: settings.timeFormat,
      update_channel: updateChannel,
      export_timestamp: new Date().toISOString(),
      active_callsign: identity?.assistant_name || 'Seyal AI',
      keyboard_shortcuts: shortcuts,
    };
    const blob = new Blob([JSON.stringify(report, null, 2)], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `seyal-diagnostics-report-${Date.now()}.json`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const handleOpenLogs = async () => {
    const electron = (window as any).electronAPI;
    if (electron?.openLogsFolder) {
      try {
        await electron.openLogsFolder();
        setLogsNotice('Opened logs directory in Windows Explorer.');
      } catch {
        setLogsNotice('Logs located at: ~/.seyal_ai/logs');
      }
    } else {
      setLogsNotice('Logs folder path: ~/.seyal_ai/logs (or %USERPROFILE%/.seyal_ai/logs)');
    }
    setTimeout(() => setLogsNotice(null), 5000);
  };

  const handleRestoreDefaults = () => {
    setSettings(defaultGeneralSettings);
    setUpdateChannelState('stable');
    setAutoDownloadUpdatesState(true);
    localStorage.removeItem('seyal_general_config');
    applyAppearanceSettings({
      theme: defaultGeneralSettings.theme,
      accentColor: defaultGeneralSettings.accentColor,
      uiDensity: defaultGeneralSettings.uiDensity,
      timeFormat: defaultGeneralSettings.timeFormat,
    });
    void settingsApi
      .updateGeneralSettings({
        ...defaultGeneralSettings,
        updateChannel: 'stable',
        autoDownloadUpdates: true,
      } as any)
      .catch(() => {});

    const electron = (window as any).electronAPI;
    if (electron?.setAlwaysOnTop) void electron.setAlwaysOnTop(false);
    if (electron?.setAutoLaunch) void electron.setAutoLaunch(false);
    if (electron?.setMinimizeToTray) void electron.setMinimizeToTray(true);
  };

  const renderToggle = (checked: boolean, onChange: (val: boolean) => void) => (
    <button
      type="button"
      onClick={() => onChange(!checked)}
      className={`w-11 h-6 flex items-center rounded-full p-1 transition-all cursor-pointer shrink-0 ${
        checked
          ? 'bg-cyan-500 justify-end shadow-sm shadow-cyan-500/50'
          : 'bg-slate-700/80 justify-start hover:bg-slate-600'
      }`}
    >
      <span className="w-4 h-4 rounded-full bg-white shadow-md transition-all" />
    </button>
  );

  return (
    <div className="flex-1 flex flex-col h-full overflow-y-auto custom-scrollbar animate-fadeIn">
      {/* Sticky Header */}
      <div className="px-8 py-5 border-b border-cyan-500/20 shrink-0 sticky top-0 bg-[#080e1d]/95 backdrop-blur-md z-40 flex items-center justify-between gap-4">
        <div className="flex items-center gap-2.5">
          <div className="p-2 rounded-xl bg-cyan-500/10 border border-cyan-500/30 text-cyan-400 shadow-sm">
            <Settings className="w-5 h-5" />
          </div>
          <div>
            <h2 className="text-base font-bold text-slate-100 flex items-center gap-2">
              <span>General Settings</span>
            </h2>
            <p className="text-xs text-slate-400">
              Desktop runtime behavior, appearance, keyboard shortcuts, and assistant identity
            </p>
          </div>
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={handleRestoreDefaults}
            className="text-xs px-3 py-1.5 rounded-lg border border-slate-700 hover:border-slate-600 text-slate-400 hover:text-slate-200 bg-slate-900/60 transition-all flex items-center gap-1.5 cursor-pointer"
            title="Reset general settings to defaults"
          >
            <RefreshCw className="w-3.5 h-3.5" />
            Restore Defaults
          </button>
        </div>
      </div>

      {/* Main Form Content */}
      <div className="p-8 max-w-4xl space-y-6">
        <SystemBehaviorCard
          settings={settings}
          updateSetting={updateSetting}
          renderToggle={renderToggle}
        />

        <AppearanceCard settings={settings} updateSetting={updateSetting} />

        <LanguageRegionalCard settings={settings} updateSetting={updateSetting} />

        <PersonaAssistantCard
          assistantName={identity?.assistant_name || 'Seyal AI'}
          targetName={targetName}
          setTargetName={setTargetName}
          isChangingName={isChangingName}
          nameChangeStatus={nameChangeStatus}
          pendingRename={pendingRename}
          onNameChangeRequest={handleNameChangeRequest}
          onConfirmRename={handleConfirmRename}
          settings={settings}
          updateSetting={updateSetting}
          renderToggle={renderToggle}
        />

        <GlobalHotkeysCard
          shortcuts={shortcuts}
          recordingId={recordingId}
          setRecordingId={setRecordingId}
          shortcutToast={shortcutToast}
          setShortcutToast={setShortcutToast}
          onUpdateShortcut={handleUpdateShortcut}
          onResetShortcuts={handleResetShortcuts}
        />

        <DiagnosticsTelemetryCard
          isBackendConnected={isBackendConnected}
          diagnosticsLatency={diagnosticsLatency}
          processMemoryMb={processMemoryMb}
          dbSizeMb={dbSizeMb}
          isProbing={isProbing}
          onRunProbe={handleRunProbe}
          onOpenLogs={handleOpenLogs}
          onClearCaches={handleClearCaches}
          probeResult={probeResult}
          cacheNotice={cacheNotice}
          logsNotice={logsNotice}
        />

        <AboutUpdatesCard
          appVersion={appVersion}
          onExportHealthReport={handleExportHealthReport}
          isCheckingUpdate={isCheckingUpdate}
          onCheckUpdate={handleCheckUpdate}
          updateChannel={updateChannel}
          setUpdateChannel={setUpdateChannel}
          autoDownloadUpdates={autoDownloadUpdates}
          setAutoDownloadUpdates={setAutoDownloadUpdates}
          updateStatus={updateStatus}
          showChangelog={showChangelog}
          setShowChangelog={setShowChangelog}
          renderToggle={renderToggle}
        />
      </div>
    </div>
  );
};

export default GeneralTab;
