import React, { useState } from 'react';
import { Server, Eye, EyeOff, Save, Trash2 } from 'lucide-react';
import type { ModelProviderConfig } from './types';

interface ModelProvidersListCardProps {
  providers: ModelProviderConfig[];
  activePrimaryProvider: string;
  visibleKeyId: string | null;
  testingId: string | null;
  savingProviderId?: string | null;
  onSaveApiKey: (providerId: string, keyVal: string) => void;
  onClearApiKey: (providerId: string) => void;
  onSaveBaseUrl: (providerId: string, baseUrl: string) => void;
  onSelectModel: (providerId: string, modelId: string) => void;
  onTestConnection: (providerId: string) => void;
  setVisibleKeyId: (id: string | null) => void;
}

export const ModelProvidersListCard: React.FC<ModelProvidersListCardProps> = ({
  providers,
  activePrimaryProvider,
  visibleKeyId,
  testingId,
  savingProviderId = null,
  onSaveApiKey,
  onClearApiKey,
  onSaveBaseUrl,
  onSelectModel,
  onTestConnection,
  setVisibleKeyId,
}) => {
  const [keyDrafts, setKeyDrafts] = useState<Record<string, string>>({});
  const [urlDrafts, setUrlDrafts] = useState<Record<string, string>>({});

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between text-xs">
        <span className="font-semibold text-slate-200 flex items-center gap-2">
          <Server className="w-4 h-4 text-cyan-400" />
          Configured Model Providers (Cloud & Local)
        </span>
        <span className="text-slate-500">Bring Your Own Key (BYOK) or Run 100% Offline</span>
      </div>

      <div className="space-y-3.5">
        {providers.map((provider) => {
          const isSelectedProvider = provider.id === activePrimaryProvider;
          const isKeyVisible = visibleKeyId === provider.id;
          const hasStoredKey = Boolean(provider.apiKey && provider.category === 'cloud');
          const keyDraft = keyDrafts[provider.id] ?? '';
          const urlDraft = urlDrafts[provider.id] ?? provider.baseUrl ?? 'http://localhost:11434';

          const statusStyle =
            provider.status === 'connected'
              ? 'bg-emerald-500/15 text-emerald-300 border-emerald-500/40'
              : provider.status === 'offline'
              ? 'bg-amber-500/15 text-amber-300 border-amber-500/40'
              : 'bg-slate-800 text-slate-400 border-slate-700';

          const statusLabel =
            provider.status === 'connected'
              ? 'CONNECTED'
              : provider.status === 'offline'
              ? 'OFFLINE'
              : 'NOT CONFIGURED';

          return (
            <div
              key={provider.id}
              className={`p-4 sm:p-5 rounded-2xl border transition-all ${
                isSelectedProvider
                  ? 'bg-slate-900/90 border-cyan-500/50 shadow-md shadow-cyan-950/30'
                  : 'bg-slate-900/60 border-slate-800/80 hover:border-slate-700'
              }`}
            >
              {/* Provider Header */}
              <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pb-3 border-b border-slate-800/80">
                <div className="flex items-center gap-3">
                  <span className="text-2xl">{provider.icon}</span>
                  <div>
                    <div className="flex items-center gap-2 flex-wrap">
                      <h4 className="text-sm font-bold text-slate-100">{provider.name}</h4>
                      <span
                        className={`text-[9px] px-2 py-0.5 rounded font-mono font-bold uppercase border ${statusStyle}`}
                      >
                        {statusLabel}
                      </span>
                      {isSelectedProvider && (
                        <span className="text-[9px] px-2 py-0.5 rounded font-mono font-bold uppercase bg-indigo-500/20 text-indigo-300 border border-indigo-500/40">
                          ★ PRIMARY
                        </span>
                      )}
                    </div>
                    <p className="text-[11px] text-slate-400 mt-0.5">
                      {provider.category === 'local'
                        ? `Local server URL: ${provider.baseUrl || 'http://localhost:11434'} • Zero cloud tokens consumed`
                        : 'Encrypted at rest with AES-256-GCM SecretVault'}
                    </p>
                  </div>
                </div>

                {/* Status & Test Ping */}
                <div className="flex items-center gap-2 shrink-0 self-end sm:self-auto">
                  {provider.pingMs && (
                    <span className="text-[10px] font-mono text-emerald-400 bg-emerald-950/40 px-2 py-1 rounded-lg border border-emerald-500/30">
                      ⚡ {provider.pingMs}ms
                    </span>
                  )}
                  <button
                    type="button"
                    disabled={testingId === provider.id}
                    onClick={() => onTestConnection(provider.id)}
                    className="px-3 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-300 hover:text-white text-xs font-medium transition-all cursor-pointer"
                  >
                    {testingId === provider.id ? 'Testing...' : 'Test Connection'}
                  </button>
                </div>
              </div>

              {/* Body: Model Selector & API Key / Endpoint */}
              <div className="grid grid-cols-1 md:grid-cols-2 gap-4 pt-3.5">
                {/* Model Dropdown */}
                <div className="space-y-1.5">
                  <label className="text-[11px] font-semibold text-slate-300 block">
                    Active Model Checkpoint
                  </label>
                  <select
                    value={provider.selectedModel}
                    onChange={(e) => onSelectModel(provider.id, e.target.value)}
                    className="w-full bg-slate-950 border border-slate-700/80 rounded-xl px-3 py-1.5 text-xs text-slate-100 font-mono focus:border-cyan-500 focus:outline-none cursor-pointer"
                  >
                    {provider.models.map((m) => (
                      <option key={m.id} value={m.id}>
                        {m.name} — ({m.tag})
                      </option>
                    ))}
                  </select>
                </div>

                {/* API Key or Editable Local URL */}
                <div className="space-y-1.5">
                  <label className="text-[11px] font-semibold text-slate-300 flex items-center justify-between">
                    <span>
                      {provider.category === 'local'
                        ? 'Ollama Server Endpoint'
                        : 'Provider API Key (BYOK)'}
                    </span>
                    {provider.category === 'cloud' && hasStoredKey && (
                      <span className="text-[10px] font-mono text-emerald-400">
                        Saved: {provider.apiKey}
                      </span>
                    )}
                  </label>

                  {provider.category === 'local' ? (
                    <div className="flex items-center gap-2">
                      <input
                        type="text"
                        value={urlDraft}
                        onChange={(e) =>
                          setUrlDrafts((prev) => ({ ...prev, [provider.id]: e.target.value }))
                        }
                        placeholder="http://localhost:11434"
                        className="flex-1 bg-slate-950 border border-slate-700/80 rounded-xl px-3 py-1.5 text-xs text-slate-100 font-mono focus:border-cyan-500 focus:outline-none"
                      />
                      <button
                        type="button"
                        disabled={savingProviderId === provider.id || !urlDraft.trim()}
                        onClick={() => onSaveBaseUrl(provider.id, urlDraft.trim())}
                        className="px-3 py-1.5 rounded-xl bg-cyan-600/20 hover:bg-cyan-600/35 border border-cyan-500/40 text-cyan-200 text-xs font-semibold flex items-center gap-1 cursor-pointer disabled:opacity-40"
                      >
                        <Save className="w-3.5 h-3.5" />
                        <span>Save</span>
                      </button>
                    </div>
                  ) : (
                    <div className="flex items-center gap-2">
                      <div className="relative flex-1">
                        <input
                          type={isKeyVisible ? 'text' : 'password'}
                          value={keyDraft}
                          onChange={(e) =>
                            setKeyDrafts((prev) => ({ ...prev, [provider.id]: e.target.value }))
                          }
                          placeholder={
                            hasStoredKey
                              ? 'Enter new API key to replace saved key...'
                              : 'Paste API key (e.g. AIza... / sk-...)'
                          }
                          className="w-full bg-slate-950 border border-slate-700/80 rounded-xl pl-3 pr-8 py-1.5 text-xs text-slate-100 font-mono placeholder-slate-600 focus:border-cyan-500 focus:outline-none"
                        />
                        <button
                          type="button"
                          onClick={() => setVisibleKeyId(isKeyVisible ? null : provider.id)}
                          className="absolute right-2.5 top-1/2 -translate-y-1/2 text-slate-500 hover:text-slate-300 cursor-pointer"
                        >
                          {isKeyVisible ? (
                            <EyeOff className="w-3.5 h-3.5" />
                          ) : (
                            <Eye className="w-3.5 h-3.5" />
                          )}
                        </button>
                      </div>
                      <button
                        type="button"
                        disabled={savingProviderId === provider.id || !keyDraft.trim()}
                        onClick={() => {
                          onSaveApiKey(provider.id, keyDraft.trim());
                          setKeyDrafts((prev) => ({ ...prev, [provider.id]: '' }));
                        }}
                        className="px-3 py-1.5 rounded-xl bg-cyan-600/20 hover:bg-cyan-600/35 border border-cyan-500/40 text-cyan-200 text-xs font-semibold flex items-center gap-1 cursor-pointer disabled:opacity-40"
                      >
                        <Save className="w-3.5 h-3.5" />
                        <span>Save</span>
                      </button>
                      {hasStoredKey && (
                        <button
                          type="button"
                          disabled={savingProviderId === provider.id}
                          onClick={() => onClearApiKey(provider.id)}
                          title="Remove stored API key from SecretVault"
                          className="p-1.5 rounded-xl bg-rose-500/10 hover:bg-rose-500/20 border border-rose-500/30 text-rose-300 cursor-pointer disabled:opacity-40"
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                      )}
                    </div>
                  )}
                </div>
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
};
