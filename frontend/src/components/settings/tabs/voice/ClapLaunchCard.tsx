import React, { useEffect, useState } from 'react';
import { Hand, Power, ShieldCheck, Sparkles, AlertTriangle } from 'lucide-react';
import { api } from '../../../../services/api';
import type { ClapDaemonStatus } from '../../../../services/api/clap';

const SENSITIVITIES: Array<'low' | 'medium' | 'high'> = ['low', 'medium', 'high'];

export const ClapLaunchCard: React.FC = () => {
  const [status, setStatus] = useState<ClapDaemonStatus | null>(null);
  const [busy, setBusy] = useState(false);
  const [localError, setLocalError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    void (async () => {
      try {
        const data = await api.getClapStatus();
        if (active) setStatus(data);
      } catch {
        // Backend may be offline during initial settings render
      }
    })();
    return () => {
      active = false;
    };
  }, []);

  const handleToggle = async () => {
    if (busy) return;
    setBusy(true);
    setLocalError(null);
    try {
      const next = status?.running ? await api.stopClapDaemon() : await api.startClapDaemon();
      setStatus(next);
      if (next.last_error) setLocalError(next.last_error);
    } catch {
      setLocalError('Could not toggle Clap-to-Launch right now.');
    } finally {
      setBusy(false);
    }
  };

  const handleSensitivity = async (sensitivity: 'low' | 'medium' | 'high') => {
    if (busy) return;
    setBusy(true);
    setLocalError(null);
    try {
      const next = await api.updateClapConfig({ sensitivity });
      setStatus(next);
    } catch {
      setLocalError('Could not update sensitivity.');
    } finally {
      setBusy(false);
    }
  };

  const handleTest = async () => {
    if (busy) return;
    setBusy(true);
    setLocalError(null);
    try {
      const res = await api.testClapTrigger();
      setStatus(res.status);
    } catch {
      setLocalError('Could not fire test clap wake.');
    } finally {
      setBusy(false);
    }
  };

  const isRunning = Boolean(status?.running);
  const sensitivity = status?.sensitivity ?? 'medium';

  return (
    <section
      aria-label="Opt-in Clap-to-Launch"
      className="w-full rounded-2xl border border-cyan-500/25 bg-[#020f17]/85 backdrop-blur-xl p-5 space-y-4"
    >
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <div className="w-9 h-9 rounded-xl border border-cyan-400/35 bg-cyan-500/10 flex items-center justify-center">
            <Hand className="w-4 h-4 text-cyan-300" />
          </div>
          <div>
            <div className="flex items-center gap-2 flex-wrap">
              <h3 className="text-sm font-semibold text-slate-100">Clap-to-Launch</h3>
              <span className="text-[10px] font-mono uppercase tracking-wider px-2 py-0.5 rounded border border-cyan-500/30 bg-cyan-500/10 text-cyan-300">
                Opt-in · Off by default
              </span>
            </div>
            <p className="text-xs text-slate-400 mt-0.5">
              Double-clap to bring Seyal AI to focus with a quick wake alert.
            </p>
          </div>
        </div>

        <button
          type="button"
          disabled={busy}
          onClick={() => void handleToggle()}
          className={`flex items-center gap-2 px-3.5 py-2 rounded-xl border text-xs font-medium transition-colors cursor-pointer disabled:opacity-50 ${
            isRunning
              ? 'border-emerald-400/55 bg-emerald-950/45 text-emerald-200 hover:bg-emerald-900/50'
              : 'border-cyan-400/40 bg-cyan-950/35 text-cyan-200 hover:bg-cyan-500/20'
          }`}
        >
          <Power className="w-3.5 h-3.5" />
          {isRunning ? 'Listening (Turn Off)' : 'Turn On'}
        </button>
      </div>

      <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
        <div className="flex items-center gap-2">
          <span className="text-[11px] font-mono uppercase tracking-wider text-slate-400">
            Sensitivity
          </span>
          <div className="inline-flex rounded-lg border border-cyan-500/20 bg-slate-950/60 p-0.5">
            {SENSITIVITIES.map((level) => (
              <button
                key={level}
                type="button"
                disabled={busy}
                onClick={() => void handleSensitivity(level)}
                className={`px-2.5 py-1 rounded-md text-[11px] uppercase font-mono transition-colors cursor-pointer ${
                  sensitivity === level
                    ? 'bg-cyan-500/25 text-cyan-100 border border-cyan-400/40'
                    : 'text-slate-400 hover:text-cyan-200 border border-transparent'
                }`}
              >
                {level}
              </button>
            ))}
          </div>
        </div>

        <div className="flex items-center gap-3">
          <span className="text-[11px] font-mono text-slate-400">
            Triggers: <span className="text-cyan-200">{status?.trigger_count ?? 0}</span>
          </span>
          <button
            type="button"
            disabled={busy}
            onClick={() => void handleTest()}
            className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-cyan-500/30 bg-cyan-950/30 text-cyan-200 text-xs hover:bg-cyan-500/15 transition-colors cursor-pointer disabled:opacity-50"
          >
            <Sparkles className="w-3.5 h-3.5" />
            Test Wake
          </button>
        </div>
      </div>

      {localError && (
        <div className="flex items-center gap-2 px-3 py-2 rounded-lg border border-amber-500/35 bg-amber-950/35 text-amber-200 text-xs">
          <AlertTriangle className="w-3.5 h-3.5 shrink-0" />
          <span>{localError}</span>
        </div>
      )}

      <div className="flex items-center gap-2 text-[11px] text-slate-400/90 border-t border-cyan-500/10 pt-3">
        <ShieldCheck className="w-3.5 h-3.5 text-emerald-400/80 shrink-0" />
        <span>
          Only runs when you turn it on. Never adds Windows startup entries and stops immediately when closed.
        </span>
      </div>
    </section>
  );
};
