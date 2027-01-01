import React, { useEffect, useState, useCallback } from 'react';
import { X, QrCode, Power, RefreshCw, Copy, Check, Smartphone, Wifi } from 'lucide-react';
import { api } from '../../../services/api';
import type { PhoneRemoteStatusResponse } from '../../../services/api/remote';

interface PhoneRemoteModalProps {
  isOpen: boolean;
  onClose: () => void;
  onStatusChange?: (running: boolean) => void;
}

export const PhoneRemoteModal: React.FC<PhoneRemoteModalProps> = ({
  isOpen,
  onClose,
  onStatusChange,
}) => {
  const [status, setStatus] = useState<PhoneRemoteStatusResponse | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [copiedUrl, setCopiedUrl] = useState(false);

  const loadStatus = useCallback(async () => {
    if (typeof api.getRemoteStatus !== 'function') return;
    try {
      const res = await api.getRemoteStatus();
      setStatus(res);
      onStatusChange?.(Boolean(res?.running));
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to reach remote server status.');
    }
  }, [onStatusChange]);

  useEffect(() => {
    if (!isOpen) return;
    void loadStatus();
    const timer = window.setInterval(() => void loadStatus(), 4000);
    return () => window.clearInterval(timer);
  }, [isOpen, loadStatus]);

  useEffect(() => {
    if (!isOpen) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.stopPropagation();
        onClose();
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [isOpen, onClose]);

  if (!isOpen) return null;

  const handleToggle = async () => {
    setBusy(true);
    setError(null);
    try {
      const res = status?.running
        ? await api.stopRemoteServer()
        : await api.startRemoteServer();
      setStatus(res);
      onStatusChange?.(Boolean(res?.running));
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Action failed.');
    } finally {
      setBusy(false);
    }
  };

  const handleRotate = async () => {
    setBusy(true);
    setError(null);
    try {
      const res = await api.rotateRemoteKey();
      setStatus(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not rotate key.');
    } finally {
      setBusy(false);
    }
  };

  const handleCopyUrl = async () => {
    if (!status?.url) return;
    try {
      await navigator.clipboard.writeText(status.url);
      setCopiedUrl(true);
      window.setTimeout(() => setCopiedUrl(false), 1800);
    } catch {
      // ignore clipboard errors
    }
  };

  const running = Boolean(status?.running);

  return (
    <div
      role="dialog"
      aria-label="Seyal AI Phone Remote Control"
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 backdrop-blur-md p-4"
      onClick={onClose}
    >
      <div
        className="cockpit-panel w-full max-w-md overflow-hidden"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Header */}
        <header className="flex items-center justify-between px-4 py-2.5 border-b border-cyan-500/25 bg-cyan-950/25">
          <div className="flex items-center gap-2">
            <QrCode className="w-4 h-4 text-cyan-300" />
            <h2 className="font-display text-xs tracking-[0.2em] uppercase text-cyan-100">
              Phone Remote
            </h2>
            <span
              className={`font-mono text-[9px] px-1.5 py-0.5 rounded-[2px] border uppercase tracking-wider ${
                running
                  ? 'border-emerald-400/50 bg-emerald-950/40 text-emerald-300'
                  : 'border-slate-600 bg-slate-900/60 text-slate-400'
              }`}
            >
              {running ? 'ONLINE' : 'OFFLINE'}
            </span>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close phone remote modal"
            className="p-1 rounded hover:bg-slate-800 text-slate-400 hover:text-cyan-200 cursor-pointer"
          >
            <X className="w-4 h-4" />
          </button>
        </header>

        <div className="p-4 flex flex-col gap-3.5">
          {error && (
            <div className="px-3 py-1.5 rounded border border-rose-500/40 bg-rose-950/30 font-mono text-[10px] text-rose-200">
              {error}
            </div>
          )}

          {/* Start / Stop + Rotate controls */}
          <div className="flex items-center gap-2">
            <button
              type="button"
              disabled={busy}
              onClick={() => void handleToggle()}
              className={`flex-1 flex items-center justify-center gap-2 py-2 px-3 rounded border font-display text-[10px] tracking-[0.16em] uppercase transition-all cursor-pointer disabled:opacity-50 ${
                running
                  ? 'border-rose-400/60 bg-rose-500/18 text-rose-200 hover:bg-rose-500/28'
                  : 'border-emerald-400/60 bg-emerald-500/18 text-emerald-200 hover:bg-emerald-500/28'
              }`}
            >
              <Power className="w-3.5 h-3.5" />
              {running ? 'Stop Remote Server' : 'Start Remote Server'}
            </button>
            {running && (
              <button
                type="button"
                disabled={busy}
                onClick={() => void handleRotate()}
                className="flex items-center gap-1.5 py-2 px-2.5 rounded border border-cyan-500/35 bg-cyan-500/10 hover:bg-cyan-500/20 font-mono text-[9px] uppercase text-cyan-200 cursor-pointer disabled:opacity-50"
                title="Generate new access key & PIN"
              >
                <RefreshCw className="w-3.5 h-3.5" />
                Rotate
              </button>
            )}
          </div>

          {/* QR Code + Credentials */}
          {running && status?.qr_data_uri ? (
            <div className="flex flex-col items-center gap-3 p-3 rounded border border-cyan-500/25 bg-[#000a10]">
              <img
                src={status.qr_data_uri}
                alt="Seyal AI Phone Remote QR"
                className="w-44 h-44 rounded border border-cyan-500/35 bg-[#010d14] p-1.5"
              />
              <div className="w-full grid grid-cols-2 gap-2">
                <div className="p-2 rounded border border-cyan-500/20 bg-cyan-950/15">
                  <div className="font-mono text-[8px] uppercase text-cyan-400/70">6-Digit PIN</div>
                  <div className="font-mono text-base font-bold tracking-[0.22em] text-cyan-100 mt-0.5">
                    {status.pin}
                  </div>
                </div>
                <div className="p-2 rounded border border-cyan-500/20 bg-cyan-950/15 flex flex-col justify-between">
                  <div className="font-mono text-[8px] uppercase text-cyan-400/70">Connected</div>
                  <div className="flex items-center gap-1.5 font-mono text-xs text-emerald-300 mt-0.5">
                    <Smartphone className="w-3.5 h-3.5" />
                    {status.connected_count} device{status.connected_count === 1 ? '' : 's'}
                  </div>
                </div>
              </div>
              <div className="w-full flex items-center gap-2 px-2.5 py-1.5 rounded border border-cyan-500/25 bg-[#01131e]">
                <span className="flex-1 font-mono text-[10px] text-cyan-200 truncate">
                  {status.url}
                </span>
                <button
                  type="button"
                  onClick={() => void handleCopyUrl()}
                  className="p-1 rounded hover:bg-cyan-500/20 text-cyan-300 cursor-pointer"
                  title="Copy LAN URL"
                >
                  {copiedUrl ? <Check className="w-3.5 h-3.5 text-emerald-300" /> : <Copy className="w-3.5 h-3.5" />}
                </button>
              </div>
            </div>
          ) : (
            <div className="p-5 rounded border border-dashed border-cyan-500/25 bg-[#000a10] text-center space-y-1.5">
              <QrCode className="w-8 h-8 text-cyan-400/50 mx-auto" />
              <div className="font-mono text-[10px] text-cyan-200/80">
                Start the server to generate your private QR code &amp; PIN.
              </div>
            </div>
          )}

          {/* Recent Remote Commands */}
          {running && status?.recent_commands && status.recent_commands.length > 0 && (
            <div className="border-t border-cyan-500/15 pt-2.5">
              <div className="font-mono text-[9px] tracking-[0.16em] uppercase text-cyan-400/80 mb-1.5">
                Recent Remote Commands
              </div>
              <ul className="space-y-1 max-h-24 overflow-y-auto">
                {status.recent_commands.slice(0, 4).map((cmd, i) => (
                  <li key={`${cmd.time}-${i}`} className="font-mono text-[10px] text-slate-300 truncate">
                    <span className="text-slate-500 mr-1.5">{cmd.time}</span>
                    <span className="text-cyan-200">{cmd.command}</span>
                  </li>
                ))}
              </ul>
            </div>
          )}

          {/* Wi-Fi Hint */}
          <div className="flex items-start gap-2 font-mono text-[9px] text-slate-400 leading-relaxed">
            <Wifi className="w-3.5 h-3.5 text-cyan-400/75 shrink-0 mt-0.5" />
            <span>
              Connect your phone to the same Wi-Fi and scan the QR code. Allow Windows Firewall
              Private Network access if prompted.
            </span>
          </div>
        </div>
      </div>
    </div>
  );
};
