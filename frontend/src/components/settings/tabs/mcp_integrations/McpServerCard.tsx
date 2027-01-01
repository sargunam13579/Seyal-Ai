import React, { useState } from 'react';
import { Trash2, AlertCircle } from 'lucide-react';
import type { McpServerConfig } from './types';

interface McpServerCardProps {
  server: McpServerConfig;
  isTesting: boolean;
  isToggling: boolean;
  onTestPing: (id: string) => void;
  onToggleServer: (id: string, currentEnabled: boolean) => void;
  onDeleteServer: (id: string) => void;
}

export const McpServerCard: React.FC<McpServerCardProps> = ({
  server,
  isTesting,
  isToggling,
  onTestPing,
  onToggleServer,
  onDeleteServer,
}) => {
  const [confirmDelete, setConfirmDelete] = useState(false);

  const renderStatusBadge = () => {
    if (isToggling) {
      return (
        <span className="text-[9px] px-2 py-0.5 rounded font-mono font-bold uppercase bg-cyan-500/20 text-cyan-300 border border-cyan-500/30 animate-pulse">
          {server.enabled ? 'STOPPING...' : 'CONNECTING...'}
        </span>
      );
    }
    if (server.status === 'connected') {
      return (
        <span className="text-[9px] px-2 py-0.5 rounded font-mono font-bold uppercase bg-emerald-500/20 text-emerald-300 border border-emerald-500/30">
          CONNECTED
        </span>
      );
    }
    if (server.status === 'error') {
      return (
        <span className="text-[9px] px-2 py-0.5 rounded font-mono font-bold uppercase bg-rose-500/20 text-rose-300 border border-rose-500/30">
          ERROR
        </span>
      );
    }
    if (server.enabled) {
      return (
        <span className="text-[9px] px-2 py-0.5 rounded font-mono font-bold uppercase bg-amber-500/20 text-amber-300 border border-amber-500/30">
          DISCONNECTED
        </span>
      );
    }
    return (
      <span className="text-[9px] px-2 py-0.5 rounded font-mono font-bold uppercase bg-slate-800 text-slate-400">
        DISABLED
      </span>
    );
  };

  return (
    <div
      className={`p-4 sm:p-5 rounded-2xl border transition-all ${
        server.status === 'error'
          ? 'bg-slate-900/80 border-rose-500/40 shadow-sm'
          : server.status === 'connected'
            ? 'bg-slate-900/80 border-emerald-500/40 shadow-sm'
            : server.enabled
              ? 'bg-slate-900/80 border-cyan-500/40 shadow-sm'
              : 'bg-slate-900/40 border-slate-800/60 opacity-80'
      }`}
    >
      {/* Header Row */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pb-3 border-b border-slate-800/80">
        <div className="flex items-center gap-3">
          <span className="text-2xl">{server.icon || '🔌'}</span>
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h4 className="text-sm font-bold text-slate-100">{server.name}</h4>
              {renderStatusBadge()}
              <span className="text-[9px] font-mono uppercase px-1.5 py-0.5 rounded bg-slate-800/90 text-slate-400 border border-slate-700/60">
                {server.transport || 'stdio'}
              </span>
              {typeof server.pingMs === 'number' && server.pingMs > 0 && server.status === 'connected' && (
                <span className="text-[9px] font-mono text-cyan-300 bg-cyan-950/60 px-1.5 py-0.5 rounded border border-cyan-500/20">
                  {server.pingMs}ms
                </span>
              )}
            </div>
            <p className="text-[11px] text-slate-400 mt-0.5">{server.description}</p>
          </div>
        </div>

        {/* Actions */}
        <div className="flex items-center gap-2.5 shrink-0 self-end sm:self-auto">
          {server.enabled && (
            <button
              type="button"
              disabled={isTesting || isToggling}
              onClick={() => onTestPing(server.id)}
              className="px-3 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-300 hover:text-white text-xs font-medium transition-all cursor-pointer disabled:opacity-50"
            >
              {isTesting ? 'Pinging...' : 'Ping Test'}
            </button>
          )}

          <button
            type="button"
            disabled={isToggling}
            onClick={() => onToggleServer(server.id, server.enabled)}
            className={`w-11 h-6 flex items-center rounded-full p-1 transition-colors cursor-pointer shrink-0 disabled:opacity-50 ${
              server.enabled ? 'bg-cyan-500 justify-end shadow-sm shadow-cyan-500/50' : 'bg-slate-700 justify-start'
            }`}
          >
            <span className="w-4 h-4 rounded-full bg-white shadow-md transition-all" />
          </button>

          {confirmDelete ? (
            <div className="flex items-center gap-1">
              <button
                type="button"
                onClick={() => {
                  setConfirmDelete(false);
                  onDeleteServer(server.id);
                }}
                className="px-2 py-0.5 rounded bg-rose-600 hover:bg-rose-500 text-[10px] font-bold text-white cursor-pointer"
              >
                Delete
              </button>
              <button
                type="button"
                onClick={() => setConfirmDelete(false)}
                className="px-2 py-0.5 rounded bg-slate-800 hover:bg-slate-700 text-[10px] text-slate-300 cursor-pointer"
              >
                Cancel
              </button>
            </div>
          ) : (
            <button
              type="button"
              onClick={() => setConfirmDelete(true)}
              className="p-1 rounded-lg hover:bg-rose-500/20 text-slate-500 hover:text-rose-300 transition-colors cursor-pointer"
              title="Remove MCP server"
            >
              <Trash2 className="w-4 h-4" />
            </button>
          )}
        </div>
      </div>

      {/* Sub-body: Command, Error Diagnostic, & Discovered Tools */}
      <div className="pt-3 space-y-2">
        <div className="flex items-center gap-2 text-xs">
          <span className="text-[10px] text-slate-500 font-mono">
            {server.transport === 'sse' ? 'ENDPOINT:' : 'COMMAND:'}
          </span>
          <span className="text-[11px] text-cyan-300 font-mono bg-slate-950 px-2 py-0.5 rounded border border-slate-800 truncate">
            {server.command}
          </span>
        </div>

        {server.last_error && (
          <div className="p-2.5 rounded-lg bg-rose-950/40 border border-rose-500/30 text-[11px] text-rose-200 font-mono flex items-start gap-2">
            <AlertCircle className="w-3.5 h-3.5 text-rose-400 shrink-0 mt-0.5" />
            <span className="break-all">{server.last_error}</span>
          </div>
        )}

        {/* Discovered Tools Badges */}
        <div className="space-y-1">
          <span className="text-[10px] text-slate-400 font-semibold block">
            Discovered Tools ({server.tools?.length || 0}):
          </span>
          {server.tools && server.tools.length > 0 ? (
            <div className="flex flex-wrap gap-1.5">
              {server.tools.map((tName) => (
                <span
                  key={tName}
                  className="px-2 py-0.5 rounded text-[10px] font-mono bg-slate-950/80 border border-slate-800 text-slate-300"
                >
                  ⚡ {tName}
                </span>
              ))}
            </div>
          ) : (
            <span className="text-[10px] text-slate-500 font-mono">
              {server.status === 'connected'
                ? 'Server connected with 0 exported tools.'
                : 'Enable and connect server to discover tools.'}
            </span>
          )}
        </div>
      </div>
    </div>
  );
};
