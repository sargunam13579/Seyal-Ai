import React, { useEffect, useState, useRef, useCallback } from 'react';
import { Check, AlertTriangle } from 'lucide-react';
import { api } from '../../../services/api';
import { settingsApi } from '../../../services/api/settings';
import { useSeyalAi } from '../../../context/SeyalAiContext';
import {
  defaultDataControlSettings,
  DataControlsHeaderHUD,
  ExportDataArchivesCard,
  ModelTrainingTelemetryCard,
  DangerZonePurgeCard,
} from './data_controls';
import type { DataControlSettings } from './data_controls';

export const DataControlsTab: React.FC = () => {
  const { resetChatContext } = useSeyalAi();
  const [dataControlSettings, setDataControlSettings] = useState<DataControlSettings>(() => {
    try {
      const saved = localStorage.getItem('seyal_datacontrols_config');
      return saved ? { ...defaultDataControlSettings, ...JSON.parse(saved) } : defaultDataControlSettings;
    } catch {
      return defaultDataControlSettings;
    }
  });

  const [toast, setToast] = useState<{ type: 'success' | 'error'; message: string } | null>(null);
  const [isExportingData, setIsExportingData] = useState(false);
  const [exportTypeLoading, setExportTypeLoading] = useState<string | null>(null);

  const toastTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const reloadTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const showToast = useCallback((message: string, type: 'success' | 'error' = 'success') => {
    setToast({ type, message });
    if (toastTimerRef.current) clearTimeout(toastTimerRef.current);
    toastTimerRef.current = setTimeout(() => setToast(null), 3500);
  }, []);

  useEffect(() => {
    let cancelled = false;
    settingsApi
      .getDataControlsSettings()
      .then((resp) => {
        if (cancelled || !resp) return;
        const merged = { ...defaultDataControlSettings, ...resp };
        setDataControlSettings(merged);
        try {
          localStorage.setItem('seyal_datacontrols_config', JSON.stringify(merged));
        } catch {
          // ignore
        }
      })
      .catch((err) => console.warn('Could not load backend data control settings:', err));
    return () => {
      cancelled = true;
      if (toastTimerRef.current) clearTimeout(toastTimerRef.current);
      if (reloadTimerRef.current) clearTimeout(reloadTimerRef.current);
    };
  }, []);

  const updateDataControlSetting = <K extends keyof DataControlSettings>(
    key: K,
    val: DataControlSettings[K]
  ) => {
    const prevVal = dataControlSettings[key];
    setDataControlSettings((prev) => {
      const updated = { ...prev, [key]: val };
      try {
        localStorage.setItem('seyal_datacontrols_config', JSON.stringify(updated));
      } catch {
        // ignore
      }
      return updated;
    });
    void settingsApi
      .updateDataControlsSettings({ [key]: val } as any)
      .catch((err: any) => {
        setDataControlSettings((prev) => ({ ...prev, [key]: prevVal }));
        showToast(
          `Failed to save privacy setting: ${err?.response?.data?.detail || err.message}`,
          'error'
        );
      });
  };

  const triggerJsonDownload = (payload: unknown, filename: string) => {
    const blob = new Blob([JSON.stringify(payload, null, 2)], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = filename;
    a.click();
    URL.revokeObjectURL(url);
  };

  const handleExportTasks = async () => {
    setIsExportingData(true);
    setExportTypeLoading('tasks');
    try {
      const tasks = await api.listTasks();
      triggerJsonDownload(tasks, `seyal_tasks_audit_${new Date().toISOString().slice(0, 10)}.json`);
      showToast('Task audit log export completed successfully!');
    } catch (err: any) {
      showToast(`Export failed: ${err?.response?.data?.detail || err.message}`, 'error');
    } finally {
      setIsExportingData(false);
      setExportTypeLoading(null);
    }
  };

  const handleExportKnowledge = async () => {
    setIsExportingData(true);
    setExportTypeLoading('knowledge');
    try {
      const hub = await api.getUserHub();
      triggerJsonDownload(hub, `seyal_knowledge_vault_${new Date().toISOString().slice(0, 10)}.json`);
      showToast('User Knowledge & Rules vault exported!');
    } catch (err: any) {
      showToast(`Export failed: ${err?.response?.data?.detail || err.message}`, 'error');
    } finally {
      setIsExportingData(false);
      setExportTypeLoading(null);
    }
  };

  const handleExportMasterArchive = async () => {
    setIsExportingData(true);
    setExportTypeLoading('master');
    try {
      const [tasks, hub, general, dataControls] = await Promise.all([
        api.listTasks().catch(() => ({ tasks: [] })),
        api.getUserHub().catch(() => ({})),
        settingsApi.getGeneralSettings().catch(() => null),
        settingsApi.getDataControlsSettings().catch(() => dataControlSettings),
      ]);

      const masterPayload = {
        app: 'Seyal AI Desktop',
        export_date: new Date().toISOString(),
        app_version: general?.appVersion || '0.1.7',
        session_retention: 'ephemeral_in_ram_only',
        data_controls: dataControls,
        agent_tasks: tasks?.tasks || tasks || [],
        user_hub: hub,
      };

      triggerJsonDownload(
        masterPayload,
        `seyal_complete_data_archive_${new Date().toISOString().slice(0, 10)}.json`
      );
      showToast('Complete Master Data Archive downloaded successfully!');
    } catch (err: any) {
      showToast(`Master export failed: ${err?.response?.data?.detail || err.message}`, 'error');
    } finally {
      setIsExportingData(false);
      setExportTypeLoading(null);
    }
  };

  const handleResetDefaults = async () => {
    try {
      const saved = await settingsApi.updateDataControlsSettings(defaultDataControlSettings);
      const merged = { ...defaultDataControlSettings, ...saved };
      setDataControlSettings(merged);
      try {
        localStorage.setItem('seyal_datacontrols_config', JSON.stringify(merged));
      } catch {
        // ignore
      }
      showToast('Data controls reset to factory defaults');
    } catch (err: any) {
      showToast(`Reset failed: ${err?.response?.data?.detail || err.message}`, 'error');
    }
  };

  return (
    <div className="flex-1 flex flex-col h-full overflow-y-auto custom-scrollbar animate-fadeIn">
      <DataControlsHeaderHUD
        dataControlSettings={dataControlSettings}
        isExportingData={isExportingData}
        exportTypeLoading={exportTypeLoading}
        onResetDefaults={() => void handleResetDefaults()}
        onExportMasterArchive={() => void handleExportMasterArchive()}
      />

      {toast && (
        <div
          className={`mx-6 sm:mx-8 mt-4 text-xs px-4 py-2.5 rounded-lg flex items-center gap-2.5 shadow-lg border animate-in fade-in ${
            toast.type === 'error'
              ? 'bg-rose-950/80 border-rose-500/40 text-rose-200 shadow-rose-950/50'
              : 'bg-blue-950/80 border-blue-500/40 text-blue-200 shadow-blue-950/50'
          }`}
        >
          {toast.type === 'error' ? (
            <AlertTriangle className="w-4 h-4 text-rose-400 shrink-0" />
          ) : (
            <Check className="w-4 h-4 text-blue-400 shrink-0" />
          )}
          <span className="font-medium">{toast.message}</span>
        </div>
      )}

      <div className="p-6 sm:p-8 space-y-6 w-full max-w-5xl mx-auto">
        <ExportDataArchivesCard
          isExportingData={isExportingData}
          exportTypeLoading={exportTypeLoading}
          onExportTasks={() => void handleExportTasks()}
          onExportKnowledge={() => void handleExportKnowledge()}
        />

        <ModelTrainingTelemetryCard
          dataControlSettings={dataControlSettings}
          onUpdateSetting={updateDataControlSetting}
        />

        <DangerZonePurgeCard
          onClearSession={async () => {
            try {
              await resetChatContext();
              showToast('Temporary in-RAM session cleared.');
            } catch (e: any) {
              showToast(`Session clear failed: ${e?.message || e}`, 'error');
            }
          }}
          onWipeKnowledge={async () => {
            try {
              await api.wipeUserKnowledge();
              showToast('Wiped User Knowledge Vault & standing rules.');
            } catch (e: any) {
              showToast(`Wipe failed: ${e?.response?.data?.detail || e.message}`, 'error');
            }
          }}
          onFactoryReset={async () => {
            try {
              await api.factoryReset();
              localStorage.clear();
              showToast('Factory Nuclear Wipe executed. Reloading clean workspace...');
              reloadTimerRef.current = setTimeout(() => window.location.reload(), 1500);
            } catch (e: any) {
              showToast(`Factory reset failed: ${e?.response?.data?.detail || e.message}`, 'error');
            }
          }}
        />
      </div>
    </div>
  );
};
