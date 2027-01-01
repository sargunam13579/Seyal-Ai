import React, { useState } from 'react';
import {
  Network,
  Sparkles,
  CheckCircle2,
  AlertTriangle,
  Plus,
  RotateCcw,
  Server,
  Zap,
} from 'lucide-react';
import type { McpServerConfig } from './types';

interface McpHeaderHUDProps {
  servers: McpServerConfig[];
  toast: { type: 'success' | 'error' | 'info'; message: string } | null;
  isResetting: boolean;
  onResetDefaults: () => void;
  onOpenAddModal: () => void;
}

export const McpHeaderHUD: React.FC<McpHeaderHUDProps> = ({
  servers,
  toast,
  isResetting,
  onResetDefaults,
  onOpenAddModal,
}) => {
  const [confirmReset, setConfirmReset] = useState(false);

  const connectedServersCount = servers.filter((s) => s.status === 'connected').length;
  const totalDiscoveredTools = servers
    .filter((s) => s.status === 'connected')
    .reduce((acc, curr) => acc + (curr.tools?.length || 0), 0);

  return (
    <>
      <div className="px-6 sm:px-8 py-4 border-b border-cyan-500/20 shrink-0 sticky top-0 bg-[#080e1d]/95 backdrop-blur-md z-40 shadow-lg shadow-black/40">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <div className="p-2.5 rounded-xl bg-cyan-500/10 border border-cyan-500/30 text-cyan-400 shadow-sm shadow-cyan-500/20">
              <Network className="w-5 h-5 text-cyan-400" />
            </div>
            <div>
              <h2 className="text-base font-bold text-slate-100 flex items-center gap-2">
                MCP & Plugin Integrations
                <span className="px-2 py-0.5 text-[10px] uppercase font-mono tracking-wider font-semibold rounded-full bg-cyan-500/10 text-cyan-400 border border-cyan-500/30">
                  Model Context Protocol
                </span>
              </h2>
              <p className="text-xs text-slate-400">
                Connect external tool servers, web search, GitHub repos, databases, and enterprise extensions.
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2 self-start sm:self-auto">
            {confirmReset ? (
              <div className="flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-rose-950/60 border border-rose-500/40">
                <span className="text-[11px] text-rose-200 font-medium">Reset all?</span>
                <button
                  type="button"
                  disabled={isResetting}
                  onClick={() => {
                    setConfirmReset(false);
                    onResetDefaults();
                  }}
                  className="px-2 py-0.5 rounded bg-rose-600 hover:bg-rose-500 text-[11px] font-bold text-white cursor-pointer disabled:opacity-50"
                >
                  Confirm
                </button>
                <button
                  type="button"
                  onClick={() => setConfirmReset(false)}
                  className="px-2 py-0.5 rounded bg-slate-800 hover:bg-slate-700 text-[11px] text-slate-300 cursor-pointer"
                >
                  Cancel
                </button>
              </div>
            ) : (
              <button
                type="button"
                disabled={isResetting}
                onClick={() => setConfirmReset(true)}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-900/80 hover:bg-slate-800 border border-slate-700/60 text-xs font-medium text-slate-300 transition-all cursor-pointer disabled:opacity-50"
                title="Reset MCP servers to factory presets"
              >
                <RotateCcw className={`w-3.5 h-3.5 text-slate-400 ${isResetting ? 'animate-spin' : ''}`} />
                <span>{isResetting ? 'Resetting...' : 'Reset'}</span>
              </button>
            )}
            <button
              type="button"
              onClick={onOpenAddModal}
              className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg bg-gradient-to-r from-cyan-600 to-blue-600 hover:from-cyan-500 hover:to-blue-500 text-xs font-bold text-white shadow-md shadow-cyan-950/50 border border-cyan-400/40 transition-all cursor-pointer"
            >
              <Plus className="w-3.5 h-3.5" />
              <span>Add Custom MCP</span>
            </button>
          </div>
        </div>

        {/* Top HUD Metrics Bar */}
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5 mt-3 pt-3 border-t border-slate-800/80 text-[11px]">
          <div className="px-3 py-2 rounded-lg bg-slate-900/60 border border-slate-800 flex items-center justify-between">
            <span className="text-slate-400 flex items-center gap-1.5">
              <Server className="w-3.5 h-3.5 text-cyan-400" />
              Connected:
            </span>
            <span className="font-semibold text-cyan-300 font-mono">
              {connectedServersCount} / {servers.length} Live
            </span>
          </div>

          <div className="px-3 py-2 rounded-lg bg-slate-900/60 border border-slate-800 flex items-center justify-between">
            <span className="text-slate-400 flex items-center gap-1.5">
              <Zap className="w-3.5 h-3.5 text-emerald-400" />
              Active Tools:
            </span>
            <span className="font-semibold text-emerald-300 font-mono">{totalDiscoveredTools} Tools</span>
          </div>

          <div className="px-3 py-2 rounded-lg bg-slate-900/60 border border-slate-800 flex items-center justify-between">
            <span className="text-slate-400 flex items-center gap-1.5">
              <Network className="w-3.5 h-3.5 text-indigo-400" />
              Transports:
            </span>
            <span className="font-semibold text-indigo-300 font-mono">Stdio + HTTP/SSE</span>
          </div>

          <div className="px-3 py-2 rounded-lg bg-slate-900/60 border border-slate-800 flex items-center justify-between">
            <span className="text-slate-400 flex items-center gap-1.5">
              <Sparkles className="w-3.5 h-3.5 text-amber-400" />
              Tool Sync:
            </span>
            <span className="font-semibold text-amber-300 font-mono">LIVE REGISTRY</span>
          </div>
        </div>
      </div>

      {/* Toast Notification Banner */}
      {toast && (
        <div
          className={`mx-6 sm:mx-8 mt-4 border text-xs px-4 py-2.5 rounded-lg flex items-center gap-2.5 shadow-lg animate-in fade-in ${
            toast.type === 'error'
              ? 'bg-rose-950/80 border-rose-500/40 text-rose-200 shadow-rose-950/40'
              : toast.type === 'success'
                ? 'bg-emerald-950/80 border-emerald-500/40 text-emerald-200 shadow-emerald-950/40'
                : 'bg-cyan-950/80 border-cyan-500/40 text-cyan-200 shadow-cyan-950/40'
          }`}
        >
          {toast.type === 'error' ? (
            <AlertTriangle className="w-4 h-4 text-rose-400 shrink-0" />
          ) : (
            <CheckCircle2
              className={`w-4 h-4 shrink-0 ${
                toast.type === 'success' ? 'text-emerald-400' : 'text-cyan-400'
              }`}
            />
          )}
          <span className="font-medium">{toast.message}</span>
        </div>
      )}
    </>
  );
};
