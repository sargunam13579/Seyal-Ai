import React, { useEffect, useRef, useState } from 'react';
import { CheckCircle2 } from 'lucide-react';
import { settingsApi } from '../../../services/api/settings';
import type { BackendModelSettingsResponse } from '../../../services/api/settings';
import {
  DEFAULT_PROVIDERS,
  AiModelsHeaderHUD,
  PrimaryModelDispatcherCard,
  ModelProvidersListCard,
  SamplingHyperparametersCard,
} from './ai_models';
import type { ModelProviderConfig } from './ai_models';

function mergeBackendProviders(resp: BackendModelSettingsResponse): ModelProviderConfig[] {
  const byId = new Map(resp.providers.map((p) => [p.id, p]));
  return DEFAULT_PROVIDERS.map((def) => {
    const live = byId.get(def.id);
    if (!live) return def;
    const models =
      live.selectedModel && !def.models.some((m) => m.id === live.selectedModel)
        ? [{ id: live.selectedModel, name: live.selectedModel, tag: 'Configured' }, ...def.models]
        : def.models;
    return {
      ...def,
      apiKey: def.category === 'local' ? def.apiKey : live.maskedKey || '',
      baseUrl: live.baseUrl || def.baseUrl,
      selectedModel: live.selectedModel || def.selectedModel,
      models,
      status: live.status,
    };
  });
}

export const AiModelsTab: React.FC = () => {
  const [providers, setProviders] = useState<ModelProviderConfig[]>(DEFAULT_PROVIDERS);
  const [activePrimaryProvider, setActivePrimaryProvider] = useState<string>('gemini');
  const [activePrimaryModel, setActivePrimaryModel] = useState<string>('gemini-2.5-flash');
  const [temperature, setTemperature] = useState<number>(0.7);
  const [maxTokens, setMaxTokens] = useState<number>(4096);
  const [reasoningEffort, setReasoningEffort] = useState<'low' | 'medium' | 'high'>('medium');
  const [visibleKeyId, setVisibleKeyId] = useState<string | null>(null);
  const [testingId, setTestingId] = useState<string | null>(null);
  const [savingProviderId, setSavingProviderId] = useState<string | null>(null);
  const [toastMsg, setToastMsg] = useState<string | null>(null);
  const paramDebounceRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const showToast = (msg: string) => {
    setToastMsg(msg);
    setTimeout(() => setToastMsg(null), 4000);
  };

  const applyResponse = (resp: BackendModelSettingsResponse) => {
    setProviders(mergeBackendProviders(resp));
    setActivePrimaryProvider(resp.activePrimaryProvider);
    setActivePrimaryModel(resp.activePrimaryModel);
    setTemperature(resp.temperature);
    setMaxTokens(resp.maxTokens);
    setReasoningEffort(resp.reasoningEffort);
  };

  useEffect(() => {
    // Scrub any legacy plaintext API keys that older builds placed in localStorage
    try {
      localStorage.removeItem('seyal_ai_models_config');
    } catch {
      // ignore storage restrictions
    }

    let cancelled = false;
    settingsApi
      .getModelSettings()
      .then((resp) => {
        if (!cancelled) applyResponse(resp);
      })
      .catch((err) => {
        console.warn('Could not load live AI model settings:', err);
      });
    return () => {
      cancelled = true;
      if (paramDebounceRef.current) clearTimeout(paramDebounceRef.current);
    };
  }, []);

  const handleSaveApiKey = async (providerId: string, keyVal: string) => {
    setSavingProviderId(providerId);
    try {
      const resp = await settingsApi.updateModelSettings({ providerId, apiKey: keyVal });
      applyResponse(resp);
      showToast(`Saved encrypted API key for ${providerId} in SecretVault`);
    } catch (err: any) {
      showToast(`Failed to store API key: ${err?.response?.data?.detail || err.message}`);
    } finally {
      setSavingProviderId(null);
    }
  };

  const handleClearApiKey = async (providerId: string) => {
    setSavingProviderId(providerId);
    try {
      const resp = await settingsApi.updateModelSettings({ providerId, apiKey: '' });
      applyResponse(resp);
      showToast(`Removed stored API key for ${providerId}`);
    } catch (err: any) {
      showToast(`Failed to remove API key: ${err?.response?.data?.detail || err.message}`);
    } finally {
      setSavingProviderId(null);
    }
  };

  const handleSaveBaseUrl = async (providerId: string, baseUrl: string) => {
    setSavingProviderId(providerId);
    try {
      const resp = await settingsApi.updateModelSettings({ providerId, baseUrl });
      applyResponse(resp);
      showToast(`Updated ${providerId} endpoint to ${baseUrl}`);
    } catch (err: any) {
      showToast(`Failed to update endpoint: ${err?.response?.data?.detail || err.message}`);
    } finally {
      setSavingProviderId(null);
    }
  };

  const handleSelectModel = (providerId: string, modelId: string) => {
    setProviders((prev) =>
      prev.map((p) => (p.id === providerId ? { ...p, selectedModel: modelId } : p))
    );
    if (providerId === activePrimaryProvider) {
      setActivePrimaryModel(modelId);
    }
    void settingsApi
      .updateModelSettings({ providerId, selectedModel: modelId })
      .then((resp) => {
        applyResponse(resp);
        showToast(`Switched ${providerId} model to ${modelId}`);
      })
      .catch((err) => {
        showToast(`Failed to update model: ${err?.response?.data?.detail || err.message}`);
      });
  };

  const handleTestConnection = async (providerId: string) => {
    setTestingId(providerId);
    try {
      const result = await settingsApi.testModelProvider(providerId);
      setProviders((prev) =>
        prev.map((p) =>
          p.id === providerId
            ? { ...p, status: result.status, pingMs: result.pingMs ?? undefined }
            : p
        )
      );
      showToast(
        result.ok
          ? `${providerId} verified (${result.pingMs}ms): ${result.detail}`
          : `${providerId} check failed: ${result.detail}`
      );
    } catch (err: any) {
      showToast(`Connection probe failed: ${err?.response?.data?.detail || err.message}`);
    } finally {
      setTestingId(null);
    }
  };

  const handleSelectPrimaryProvider = (provId: string) => {
    const prov = providers.find((p) => p.id === provId);
    setActivePrimaryProvider(provId);
    if (prov) setActivePrimaryModel(prov.selectedModel);
    void settingsApi
      .updateModelSettings({
        activePrimaryProvider: provId,
        activePrimaryModel: prov?.selectedModel,
      })
      .then((resp) => {
        applyResponse(resp);
        showToast(`Active dispatcher switched to ${prov?.name || provId}`);
      })
      .catch((err) => {
        showToast(`Failed to switch provider: ${err?.response?.data?.detail || err.message}`);
      });
  };

  const debouncedSaveParams = (payload: { temperature?: number; maxTokens?: number }) => {
    if (paramDebounceRef.current) clearTimeout(paramDebounceRef.current);
    paramDebounceRef.current = setTimeout(() => {
      void settingsApi.updateModelSettings(payload).catch(() => {});
    }, 250);
  };

  const handleSetTemperature = (val: number) => {
    setTemperature(val);
    debouncedSaveParams({ temperature: val });
  };

  const handleSetMaxTokens = (val: number) => {
    setMaxTokens(val);
    debouncedSaveParams({ maxTokens: val });
  };

  const handleSetReasoningEffort = (val: 'low' | 'medium' | 'high') => {
    setReasoningEffort(val);
    void settingsApi.updateModelSettings({ reasoningEffort: val }).catch(() => {});
  };

  const handleResetDefaults = () => {
    if (!confirm('Reset AI Model routing defaults to Gemini 2.5 Flash?')) return;
    void settingsApi
      .updateModelSettings({
        activePrimaryProvider: 'gemini',
        activePrimaryModel: 'gemini-2.5-flash',
        temperature: 0.7,
        maxTokens: 4096,
        reasoningEffort: 'medium',
      })
      .then((resp) => {
        applyResponse(resp);
        showToast('Reset AI Model configuration to standard defaults');
      })
      .catch((err) => {
        showToast(`Reset failed: ${err?.response?.data?.detail || err.message}`);
      });
  };

  return (
    <div className="flex-1 flex flex-col h-full overflow-y-auto custom-scrollbar animate-fadeIn">
      <AiModelsHeaderHUD
        activePrimaryModel={activePrimaryModel}
        temperature={temperature}
        maxTokens={maxTokens}
        onResetDefaults={handleResetDefaults}
      />

      {toastMsg && (
        <div className="mx-6 sm:mx-8 mt-4 bg-cyan-950/80 border border-cyan-500/40 text-cyan-300 text-xs px-4 py-2.5 rounded-lg flex items-center gap-2.5 shadow-lg shadow-cyan-950/50 animate-in fade-in">
          <CheckCircle2 className="w-4 h-4 text-cyan-400 shrink-0" />
          <span className="font-medium">{toastMsg}</span>
        </div>
      )}

      <div className="p-6 sm:p-8 space-y-6 w-full max-w-5xl mx-auto">
        <PrimaryModelDispatcherCard
          activePrimaryProvider={activePrimaryProvider}
          providers={providers}
          onSelectPrimaryProvider={handleSelectPrimaryProvider}
        />

        <ModelProvidersListCard
          providers={providers}
          activePrimaryProvider={activePrimaryProvider}
          visibleKeyId={visibleKeyId}
          testingId={testingId}
          savingProviderId={savingProviderId}
          onSaveApiKey={(id, val) => void handleSaveApiKey(id, val)}
          onClearApiKey={(id) => void handleClearApiKey(id)}
          onSaveBaseUrl={(id, url) => void handleSaveBaseUrl(id, url)}
          onSelectModel={handleSelectModel}
          onTestConnection={(id) => void handleTestConnection(id)}
          setVisibleKeyId={setVisibleKeyId}
        />

        <SamplingHyperparametersCard
          temperature={temperature}
          maxTokens={maxTokens}
          reasoningEffort={reasoningEffort}
          setTemperature={handleSetTemperature}
          setMaxTokens={handleSetMaxTokens}
          setReasoningEffort={handleSetReasoningEffort}
        />
      </div>
    </div>
  );
};
