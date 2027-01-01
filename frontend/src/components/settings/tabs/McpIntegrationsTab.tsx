import React, { useState, useEffect, useRef, useCallback } from 'react';
import { api } from '../../../services/api';
import type { McpServerConfig } from './mcp_integrations';
import {
  DEFAULT_MCP_SERVERS,
  McpHeaderHUD,
  AddCustomServerModal,
  McpServerCard,
  McpAboutCard,
} from './mcp_integrations';

function normalizeServer(raw: any): McpServerConfig {
  return {
    id: String(raw.id || ''),
    name: String(raw.name || 'Unnamed MCP Server'),
    description: String(raw.description || ''),
    icon: raw.icon || '🔌',
    command: String(raw.command || ''),
    transport: raw.transport === 'sse' ? 'sse' : 'stdio',
    env: raw.env || raw.envVars || {},
    enabled: Boolean(raw.enabled),
    status: raw.status || 'disconnected',
    pingMs: typeof raw.ping_ms === 'number' ? raw.ping_ms : (raw.pingMs || 0),
    tools: Array.isArray(raw.tools) ? raw.tools : [],
    last_error: raw.last_error || null,
  };
}

function parseEnvText(envText: string): Record<string, string> {
  const result: Record<string, string> = {};
  for (const rawLine of envText.split('\n')) {
    const line = rawLine.trim();
    if (!line || line.startsWith('#')) continue;
    const eqIdx = line.indexOf('=');
    if (eqIdx > 0) {
      const k = line.slice(0, eqIdx).trim();
      const v = line.slice(eqIdx + 1).trim();
      if (k) result[k] = v;
    }
  }
  return result;
}

export const McpIntegrationsTab: React.FC = () => {
  const [servers, setServers] = useState<McpServerConfig[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [isAddingServer, setIsAddingServer] = useState(false);
  const [isSavingServer, setIsSavingServer] = useState(false);
  const [isResetting, setIsResetting] = useState(false);
  const [newName, setNewName] = useState('');
  const [newCommand, setNewCommand] = useState('');
  const [newDesc, setNewDesc] = useState('');
  const [newTransport, setNewTransport] = useState<'stdio' | 'sse'>('stdio');
  const [newEnvText, setNewEnvText] = useState('');
  const [testingId, setTestingId] = useState<string | null>(null);
  const [togglingId, setTogglingId] = useState<string | null>(null);
  const [toast, setToast] = useState<{ type: 'success' | 'error' | 'info'; message: string } | null>(null);

  const toastTimerRef = useRef<number | null>(null);

  const showToast = useCallback(
    (message: string, type: 'success' | 'error' | 'info' = 'info', durationMs = 4000) => {
      if (toastTimerRef.current !== null) {
        window.clearTimeout(toastTimerRef.current);
      }
      setToast({ type, message });
      toastTimerRef.current = window.setTimeout(() => {
        setToast(null);
        toastTimerRef.current = null;
      }, durationMs);
    },
    []
  );

  useEffect(() => {
    let active = true;
    (async () => {
      try {
        const data = await api.getMcpServers();
        if (active && Array.isArray(data)) {
          setServers(data.map(normalizeServer));
        }
      } catch (e: any) {
        console.warn('Failed to fetch MCP servers from backend:', e);
        if (active) {
          setServers(DEFAULT_MCP_SERVERS);
          showToast('Could not reach backend MCP registry; showing offline presets.', 'error');
        }
      } finally {
        if (active) setIsLoading(false);
      }
    })();

    return () => {
      active = false;
      if (toastTimerRef.current !== null) window.clearTimeout(toastTimerRef.current);
    };
  }, [showToast]);

  const handleToggleServer = async (serverId: string, currentEnabled: boolean) => {
    const nextState = !currentEnabled;
    setTogglingId(serverId);
    try {
      const updatedRaw = await api.toggleMcpServer(serverId, nextState);
      if (updatedRaw) {
        const updated = normalizeServer(updatedRaw);
        setServers((prev) => prev.map((s) => (s.id === serverId ? updated : s)));
        if (nextState) {
          if (updated.status === 'connected') {
            showToast(
              `Connected "${updated.name}" (${updated.tools.length} tools, ${updated.pingMs}ms)`,
              'success'
            );
          } else {
            showToast(
              `Enabled "${updated.name}", but connection failed: ${updated.last_error || 'Server unavailable'}`,
              'error',
              5500
            );
          }
        } else {
          showToast(`Disconnected "${updated.name}"`, 'info');
        }
      }
    } catch (err: any) {
      showToast(
        `Failed to toggle server: ${err?.response?.data?.detail || err?.message || err}`,
        'error'
      );
    } finally {
      setTogglingId(null);
    }
  };

  const handleTestPing = async (serverId: string) => {
    setTestingId(serverId);
    try {
      const res = await api.pingMcpServer(serverId);
      if (res?.server) {
        const updated = normalizeServer(res.server);
        setServers((prev) => prev.map((s) => (s.id === serverId ? updated : s)));
      } else {
        setServers((prev) =>
          prev.map((s) =>
            s.id === serverId
              ? {
                  ...s,
                  status: res?.success ? 'connected' : 'error',
                  pingMs: res?.success ? res.ping_ms : 0,
                  tools: Array.isArray(res?.tools) ? res.tools : s.tools,
                  last_error: res?.success ? null : res?.error || 'Ping failed',
                }
              : s
          )
        );
      }

      if (res?.success) {
        showToast(`MCP Ping successful! Server responsive (${res.ping_ms}ms)`, 'success');
      } else {
        showToast(
          `MCP ping failed: ${res?.error || 'Server offline or timed out.'}`,
          'error',
          5000
        );
      }
    } catch (err: any) {
      showToast(`Ping failed: ${err?.response?.data?.detail || err?.message || err}`, 'error');
    } finally {
      setTestingId(null);
    }
  };

  const handleAddCustomServer = async () => {
    if (!newName.trim() || !newCommand.trim()) return;
    const cmdTrimmed = newCommand.trim();
    const effectiveTransport: 'stdio' | 'sse' =
      cmdTrimmed.toLowerCase().startsWith('http://') || cmdTrimmed.toLowerCase().startsWith('https://')
        ? 'sse'
        : newTransport;

    const payload = {
      id: `custom_${Date.now()}`,
      name: newName.trim(),
      description: newDesc.trim() || 'Custom user-registered MCP server plugin.',
      icon: '🔌',
      command: cmdTrimmed,
      transport: effectiveTransport,
      env: parseEnvText(newEnvText),
      enabled: true,
      status: 'disconnected',
      tools: [],
    };

    setIsSavingServer(true);
    try {
      const savedRaw = await api.saveMcpServer(payload);
      const saved = normalizeServer(savedRaw || payload);
      setServers((prev) => [...prev, saved]);
      setNewName('');
      setNewCommand('');
      setNewDesc('');
      setNewTransport('stdio');
      setNewEnvText('');
      setIsAddingServer(false);
      if (saved.status === 'connected') {
        showToast(
          `Connected "${saved.name}" (${saved.tools.length} tools discovered)`,
          'success'
        );
      } else {
        showToast(
          `Saved "${saved.name}", but initial connection failed: ${saved.last_error || 'Check command or URL'}`,
          'error',
          5500
        );
      }
    } catch (err: any) {
      showToast(
        `Failed to save server: ${err?.response?.data?.detail || err?.message || err}`,
        'error'
      );
    } finally {
      setIsSavingServer(false);
    }
  };

  const handleDeleteServer = async (serverId: string) => {
    try {
      await api.deleteMcpServer(serverId);
      setServers((prev) => prev.filter((s) => s.id !== serverId));
      showToast('MCP server stopped and removed.', 'success');
    } catch (err: any) {
      showToast(
        `Failed to delete server: ${err?.response?.data?.detail || err?.message || err}`,
        'error'
      );
    }
  };

  const handleResetDefaults = async () => {
    setIsResetting(true);
    try {
      const defaults = await api.resetMcpServers();
      setServers(defaults.map(normalizeServer));
      showToast('MCP configurations reset to factory presets.', 'success');
    } catch (err: any) {
      showToast(
        `Failed to reset servers: ${err?.response?.data?.detail || err?.message || err}`,
        'error'
      );
    } finally {
      setIsResetting(false);
    }
  };

  return (
    <div className="flex-1 flex flex-col h-full overflow-y-auto custom-scrollbar animate-fadeIn">
      <McpHeaderHUD
        servers={servers}
        toast={toast}
        isResetting={isResetting}
        onResetDefaults={handleResetDefaults}
        onOpenAddModal={() => setIsAddingServer(true)}
      />

      {/* Main Content Body */}
      <div className="p-6 sm:p-8 space-y-6 w-full max-w-5xl mx-auto">
        <AddCustomServerModal
          isOpen={isAddingServer}
          isSaving={isSavingServer}
          newName={newName}
          newCommand={newCommand}
          newDesc={newDesc}
          newTransport={newTransport}
          newEnvText={newEnvText}
          onNameChange={setNewName}
          onCommandChange={setNewCommand}
          onDescChange={setNewDesc}
          onTransportChange={setNewTransport}
          onEnvTextChange={setNewEnvText}
          onClose={() => setIsAddingServer(false)}
          onSubmit={handleAddCustomServer}
        />

        {isLoading ? (
          <div className="p-8 text-center text-xs font-mono text-slate-400">
            Loading configured MCP servers...
          </div>
        ) : servers.length === 0 ? (
          <div className="p-8 rounded-2xl border border-slate-800 bg-slate-900/50 text-center space-y-2">
            <p className="text-sm font-semibold text-slate-200">No MCP servers configured</p>
            <p className="text-xs text-slate-400">
              Click &quot;Add Custom MCP&quot; to register a local stdio or remote HTTP/SSE MCP server, or click &quot;Reset&quot; to restore presets.
            </p>
          </div>
        ) : (
          <div className="space-y-3.5">
            {servers.map((server) => (
              <McpServerCard
                key={server.id}
                server={server}
                isTesting={testingId === server.id}
                isToggling={togglingId === server.id}
                onTestPing={handleTestPing}
                onToggleServer={handleToggleServer}
                onDeleteServer={handleDeleteServer}
              />
            ))}
          </div>
        )}

        <McpAboutCard />
      </div>
    </div>
  );
};
