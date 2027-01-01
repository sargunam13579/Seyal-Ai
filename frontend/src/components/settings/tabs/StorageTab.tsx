import React, { useState, useEffect, useCallback, useRef } from 'react';
import { CheckCircle2, AlertCircle } from 'lucide-react';
import { api } from '../../../services/api';
import { settingsApi } from '../../../services/api/settings';
import {
  defaultStorageSettings,
  StorageHeaderHUD,
  StorageDistributionBar,
  CacheQuotaThresholdCard,
  DataRetentionPolicyCard,
  GranularCachePruningCard,
  RuntimeDirectoryCard,
} from './storage';
import type { StorageSettings } from './storage';

export const StorageTab: React.FC = () => {
  const [storageSettings, setStorageSettings] = useState<StorageSettings>(() => {
    try {
      const saved = localStorage.getItem('seyal_storage_config');
      return saved ? { ...defaultStorageSettings, ...JSON.parse(saved) } : defaultStorageSettings;
    } catch {
      return defaultStorageSettings;
    }
  });

  // Real live storage sizes
  const [visionSize, setVisionSize] = useState<number>(0);
  const [vectorSize, setVectorSize] = useState<number>(0);
  const [audioSize, setAudioSize] = useState<number>(0);
  const [logsSize, setLogsSize] = useState<number>(0);
  const [visionBytes, setVisionBytes] = useState<number>(0);
  const [audioBytes, setAudioBytes] = useState<number>(0);
  const [storagePath, setStoragePath] = useState<string>('~/.seyal_ai');

  const [toast, setToast] = useState<{ type: 'success' | 'error'; message: string } | null>(null);
  const [isCleaningStorage, setIsCleaningStorage] = useState(false);
  const [isRecalculating, setIsRecalculating] = useState(false);
  const [copiedPath, setCopiedPath] = useState(false);

  const toastTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const copiedTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const quotaDebounceRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const totalUsedMb = (visionSize + vectorSize + audioSize + logsSize).toFixed(1);
  const reclaimableMb = (visionSize + audioSize + (logsSize > 1 ? logsSize - 1 : 0)).toFixed(1);

  const showToast = useCallback((message: string, type: 'success' | 'error' = 'success') => {
    setToast({ type, message });
    if (toastTimerRef.current) clearTimeout(toastTimerRef.current);
    toastTimerRef.current = setTimeout(() => setToast(null), 3500);
  }, []);

  const loadLiveStats = useCallback(async () => {
    try {
      const stats: any = await api.getStorageStats();
      if (stats) {
        setVisionSize(stats.visionSize || 0);
        setVectorSize(stats.vectorSize || 0);
        setAudioSize(stats.audioSize || 0);
        setLogsSize(stats.logsSize || 0);
        setVisionBytes(stats.visionBytes || 0);
        setAudioBytes(stats.audioBytes || 0);
        if (stats.storagePath) setStoragePath(stats.storagePath);
      }
    } catch (e) {
      console.warn('Notice loading storage stats:', e);
    }
  }, []);

  useEffect(() => {
    let active = true;
    const init = async () => {
      await loadLiveStats();
      try {
        const resp = await settingsApi.getStoragePolicy();
        if (active && resp) {
          const merged = { ...defaultStorageSettings, ...resp };
          setStorageSettings(merged);
          try {
            localStorage.setItem('seyal_storage_config', JSON.stringify(merged));
          } catch {
            // ignore
          }
        }
      } catch (err) {
        console.warn('Could not load backend storage policy:', err);
      }
    };
    void init();

    return () => {
      active = false;
      if (toastTimerRef.current) clearTimeout(toastTimerRef.current);
      if (copiedTimerRef.current) clearTimeout(copiedTimerRef.current);
      if (quotaDebounceRef.current) clearTimeout(quotaDebounceRef.current);
    };
  }, [loadLiveStats]);

  const persistPolicyKey = useCallback(
    async <K extends keyof StorageSettings>(key: K, val: StorageSettings[K]) => {
      try {
        const res = await settingsApi.updateStoragePolicy({ [key]: val } as any);
        if (res?.prunedFiles && res.prunedFiles > 0) {
          await loadLiveStats();
          showToast(`Storage policy updated & pruned ${res.prunedFiles} cache file(s).`);
        }
      } catch (err: any) {
        const detail = err?.response?.data?.detail || err?.message || 'Failed to save storage policy';
        showToast(String(detail), 'error');
      }
    },
    [loadLiveStats, showToast]
  );

  const updateStorageSetting = <K extends keyof StorageSettings>(key: K, val: StorageSettings[K]) => {
    setStorageSettings((prev) => {
      const updated = { ...prev, [key]: val };
      try {
        localStorage.setItem('seyal_storage_config', JSON.stringify(updated));
      } catch {
        // ignore
      }
      return updated;
    });

    if (key === 'maxCacheLimitMb') {
      if (quotaDebounceRef.current) clearTimeout(quotaDebounceRef.current);
      quotaDebounceRef.current = setTimeout(() => {
        void persistPolicyKey(key, val);
      }, 250);
      return;
    }

    void persistPolicyKey(key, val);
  };

  const handleRecalculate = async () => {
    setIsRecalculating(true);
    await loadLiveStats();
    setIsRecalculating(false);
    showToast('Disk footprint recalculated across all database indices and caches.');
  };

  const handleCopyPath = async () => {
    try {
      await navigator.clipboard.writeText(storagePath);
      setCopiedPath(true);
      if (copiedTimerRef.current) clearTimeout(copiedTimerRef.current);
      copiedTimerRef.current = setTimeout(() => setCopiedPath(false), 2000);
      showToast('Storage folder path copied to clipboard');
    } catch {
      showToast('Clipboard access unavailable in this context', 'error');
    }
  };

  const handleCleanTempStorage = async (type: 'vision' | 'audio' | 'logs' | 'vacuum' | 'all') => {
    setIsCleaningStorage(true);
    try {
      const res: any = await api.cleanStorage(type);
      await loadLiveStats();
      if (type === 'vision') {
        showToast(`Cleared ${res.freedMb} MB of temporary screen OCR & vision snapshots`);
      } else if (type === 'audio') {
        showToast(`Purged ${res.freedMb} MB of audio waveform synthesis cache`);
      } else if (type === 'logs') {
        showToast(`Truncated ${res.freedMb} MB of legacy task telemetry traces`);
      } else if (type === 'vacuum') {
        if (res.vacuumed) {
          showToast('Executed SQLite VACUUM & compacted local database tables');
        } else {
          showToast('SQLite VACUUM could not run (database busy or unavailable)', 'error');
        }
      } else {
        showToast(
          res.vacuumed
            ? `Deep Clean Executed: Reclaimed ${res.freedMb} MB & compacted database`
            : `Deep Clean Executed: Reclaimed ${res.freedMb} MB of disk space`
        );
      }
    } catch (e: any) {
      showToast(`Clean failed: ${e?.response?.data?.detail || e.message}`, 'error');
    } finally {
      setIsCleaningStorage(false);
    }
  };

  // Percentages for visual bar (real disk footprint only, zero hardcoded fallback)
  const totalNum = parseFloat(totalUsedMb);
  const pVision = totalNum > 0 ? ((visionSize / totalNum) * 100).toFixed(0) : '0';
  const pVector = totalNum > 0 ? ((vectorSize / totalNum) * 100).toFixed(0) : '0';
  const pAudio = totalNum > 0 ? ((audioSize / totalNum) * 100).toFixed(0) : '0';
  const pLogs = totalNum > 0 ? ((logsSize / totalNum) * 100).toFixed(0) : '0';

  return (
    <div className="flex-1 flex flex-col h-full overflow-y-auto custom-scrollbar animate-fadeIn">
      {/* Sticky Cyber Header */}
      <StorageHeaderHUD
        storageSettings={storageSettings}
        totalUsedMb={totalUsedMb}
        reclaimableMb={reclaimableMb}
        isRecalculating={isRecalculating}
        isCleaningStorage={isCleaningStorage}
        onRecalculate={() => void handleRecalculate()}
        onCleanAll={() => void handleCleanTempStorage('all')}
      />

      {/* Toast Notification Banner */}
      {toast && (
        <div
          className={`mx-6 sm:mx-8 mt-4 text-xs px-4 py-2.5 rounded-lg flex items-center gap-2.5 shadow-lg border animate-in fade-in ${
            toast.type === 'error'
              ? 'bg-rose-950/80 border-rose-500/40 text-rose-200 shadow-rose-950/50'
              : 'bg-teal-950/80 border-teal-500/40 text-teal-200 shadow-teal-950/50'
          }`}
        >
          {toast.type === 'error' ? (
            <AlertCircle className="w-4 h-4 text-rose-400 shrink-0" />
          ) : (
            <CheckCircle2 className="w-4 h-4 text-teal-400 shrink-0" />
          )}
          <span className="font-medium">{toast.message}</span>
        </div>
      )}

      {/* Main Content Body */}
      <div className="p-6 sm:p-8 space-y-6 w-full max-w-5xl mx-auto">
        {/* 1. MULTI-COLOR VISUAL STORAGE ALLOCATION BAR */}
        <StorageDistributionBar
          totalUsedMb={totalUsedMb}
          maxCacheLimitMb={storageSettings.maxCacheLimitMb}
          visionSize={visionSize}
          vectorSize={vectorSize}
          audioSize={audioSize}
          logsSize={logsSize}
          pVision={pVision}
          pVector={pVector}
          pAudio={pAudio}
          pLogs={pLogs}
        />

        {/* 2. MAX STORAGE CACHE LIMIT THRESHOLD SLIDER */}
        <CacheQuotaThresholdCard
          maxCacheLimitMb={storageSettings.maxCacheLimitMb}
          onUpdateLimit={(val) => updateStorageSetting('maxCacheLimitMb', val)}
        />

        {/* 3. AUTOMATED DATA RETENTION POLICY */}
        <DataRetentionPolicyCard
          storageSettings={storageSettings}
          onUpdateSetting={updateStorageSetting}
        />

        {/* 4. GRANULAR MANUAL CACHE OPTIMIZATION */}
        <GranularCachePruningCard
          visionSize={visionSize}
          audioSize={audioSize}
          logsSize={logsSize}
          visionBytes={visionBytes}
          audioBytes={audioBytes}
          isCleaningStorage={isCleaningStorage}
          onCleanTempStorage={(type) => void handleCleanTempStorage(type)}
        />

        {/* 5. EXPLORER PATH VIEWER */}
        <RuntimeDirectoryCard
          storagePath={storagePath}
          copiedPath={copiedPath}
          onCopyPath={() => void handleCopyPath()}
        />
      </div>
    </div>
  );
};
