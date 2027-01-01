import React from 'react';
import { Plus, X } from 'lucide-react';

interface AddCustomServerModalProps {
  isOpen: boolean;
  isSaving: boolean;
  newName: string;
  newCommand: string;
  newDesc: string;
  newTransport: 'stdio' | 'sse';
  newEnvText: string;
  onNameChange: (val: string) => void;
  onCommandChange: (val: string) => void;
  onDescChange: (val: string) => void;
  onTransportChange: (val: 'stdio' | 'sse') => void;
  onEnvTextChange: (val: string) => void;
  onClose: () => void;
  onSubmit: () => void;
}

export const AddCustomServerModal: React.FC<AddCustomServerModalProps> = ({
  isOpen,
  isSaving,
  newName,
  newCommand,
  newDesc,
  newTransport,
  newEnvText,
  onNameChange,
  onCommandChange,
  onDescChange,
  onTransportChange,
  onEnvTextChange,
  onClose,
  onSubmit,
}) => {
  if (!isOpen) return null;

  const handleCommandInput = (val: string) => {
    onCommandChange(val);
    const trimmed = val.trim().toLowerCase();
    if (trimmed.startsWith('http://') || trimmed.startsWith('https://')) {
      onTransportChange('sse');
    }
  };

  return (
    <div className="p-5 rounded-2xl bg-slate-900/90 border-2 border-cyan-500/50 shadow-xl shadow-cyan-950/40 space-y-3.5 animate-in fade-in">
      <div className="flex items-center justify-between border-b border-slate-800 pb-2.5">
        <span className="text-xs font-bold text-cyan-300 flex items-center gap-2">
          <Plus className="w-4 h-4 text-cyan-400" />
          Register New Model Context Protocol (MCP) Server
        </span>
        <button
          type="button"
          onClick={onClose}
          className="text-slate-400 hover:text-slate-200 cursor-pointer"
        >
          <X className="w-4 h-4" />
        </button>
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        <div>
          <label className="text-[11px] font-semibold text-slate-300 block mb-1">
            Server Name / Title
          </label>
          <input
            type="text"
            placeholder="e.g. Notion MCP, Jira Connector, Local Python Tools"
            value={newName}
            onChange={(e) => onNameChange(e.target.value)}
            className="w-full bg-slate-950 border border-slate-700/80 rounded-xl px-3 py-1.5 text-xs text-slate-100 placeholder-slate-600 focus:border-cyan-500 focus:outline-none"
          />
        </div>

        <div>
          <label className="text-[11px] font-semibold text-slate-300 block mb-1">
            Transport Type
          </label>
          <div className="grid grid-cols-2 gap-2">
            {(['stdio', 'sse'] as const).map((t) => (
              <button
                key={t}
                type="button"
                onClick={() => onTransportChange(t)}
                className={`py-1.5 rounded-xl text-xs font-mono font-semibold border transition-all cursor-pointer ${
                  newTransport === t
                    ? 'bg-cyan-500/20 border-cyan-500/50 text-cyan-300'
                    : 'bg-slate-950 border-slate-700/80 text-slate-400 hover:text-slate-200'
                }`}
              >
                {t === 'stdio' ? 'Stdio (Local CLI)' : 'HTTP / SSE URL'}
              </button>
            ))}
          </div>
        </div>

        <div className="sm:col-span-2">
          <label className="text-[11px] font-semibold text-slate-300 block mb-1">
            {newTransport === 'sse' ? 'MCP HTTP / SSE Endpoint URL' : 'Launch Command (stdio)'}
          </label>
          <input
            type="text"
            placeholder={
              newTransport === 'sse'
                ? 'e.g. http://127.0.0.1:3001/mcp'
                : 'e.g. npx -y @modelcontextprotocol/server-notion'
            }
            value={newCommand}
            onChange={(e) => handleCommandInput(e.target.value)}
            className="w-full bg-slate-950 border border-slate-700/80 rounded-xl px-3 py-1.5 text-xs text-slate-100 font-mono placeholder-slate-600 focus:border-cyan-500 focus:outline-none"
          />
        </div>

        <div className="sm:col-span-2">
          <label className="text-[11px] font-semibold text-slate-300 block mb-1">
            Description / Purpose
          </label>
          <input
            type="text"
            placeholder="Describe tools and capabilities provided by this server..."
            value={newDesc}
            onChange={(e) => onDescChange(e.target.value)}
            className="w-full bg-slate-950 border border-slate-700/80 rounded-xl px-3 py-1.5 text-xs text-slate-100 placeholder-slate-600 focus:border-cyan-500 focus:outline-none"
          />
        </div>

        <div className="sm:col-span-2">
          <label className="text-[11px] font-semibold text-slate-300 block mb-1">
            Environment Variables (Optional, one KEY=VALUE per line)
          </label>
          <textarea
            rows={2}
            placeholder={'BRAVE_API_KEY=your_key\nGITHUB_PERSONAL_ACCESS_TOKEN=ghp_...'}
            value={newEnvText}
            onChange={(e) => onEnvTextChange(e.target.value)}
            className="w-full bg-slate-950 border border-slate-700/80 rounded-xl px-3 py-1.5 text-xs text-slate-100 font-mono placeholder-slate-600 focus:border-cyan-500 focus:outline-none"
          />
        </div>
      </div>

      <div className="flex justify-end gap-2 pt-2 border-t border-slate-800">
        <button
          type="button"
          onClick={onClose}
          disabled={isSaving}
          className="px-3.5 py-1.5 rounded-lg border border-slate-700 text-xs text-slate-400 hover:bg-slate-800 transition-colors cursor-pointer"
        >
          Cancel
        </button>
        <button
          type="button"
          onClick={onSubmit}
          disabled={isSaving || !newName.trim() || !newCommand.trim()}
          className="px-4 py-1.5 rounded-lg bg-gradient-to-r from-cyan-600 to-blue-600 hover:from-cyan-500 hover:to-blue-500 text-white text-xs font-bold transition-all disabled:opacity-50 cursor-pointer"
        >
          {isSaving ? 'Connecting...' : 'Connect Server'}
        </button>
      </div>
    </div>
  );
};
