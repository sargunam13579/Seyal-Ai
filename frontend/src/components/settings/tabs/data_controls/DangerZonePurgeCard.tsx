import React, { useState } from 'react';
import { AlertTriangle, Trash2, Sparkles } from 'lucide-react';

interface DangerZonePurgeCardProps {
  onClearSession: () => void;
  onWipeKnowledge: () => void;
  onFactoryReset: () => void;
}

export const DangerZonePurgeCard: React.FC<DangerZonePurgeCardProps> = ({
  onClearSession,
  onWipeKnowledge,
  onFactoryReset,
}) => {
  const [confirmWipe, setConfirmWipe] = useState(false);
  const [confirmResetStep, setConfirmResetStep] = useState(false);
  const [resetPhrase, setResetPhrase] = useState('');

  return (
    <>
      {/* 3. DANGER ZONE (GRANULAR OPTIONS) */}
      <div className="p-5 rounded-2xl bg-rose-950/20 border border-rose-500/30 shadow-sm space-y-4">
        <div className="flex items-center justify-between border-b border-rose-500/20 pb-3">
          <div className="flex items-center gap-2.5">
            <div className="p-1.5 rounded-lg bg-rose-500/20 text-rose-300 border border-rose-500/30">
              <AlertTriangle className="w-4 h-4" />
            </div>
            <div>
              <h3 className="text-sm font-semibold text-rose-200">Danger Zone (Selective & Nuclear Purges)</h3>
              <p className="text-[11px] text-slate-400">Irreversible deletion of local database tables and stored preferences</p>
            </div>
          </div>
        </div>

        <div className="space-y-3">
          {/* Clear Active RAM Session */}
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 p-3.5 rounded-xl bg-slate-950/60 border border-rose-500/20 text-xs">
            <div className="space-y-0.5">
              <div className="font-semibold text-slate-200">Clear Active In-RAM Session</div>
              <p className="text-[11px] text-slate-400">Clears the temporary session context in RAM, preserving explicit long-term memory and settings.</p>
            </div>
            <button
              type="button"
              onClick={onClearSession}
              className="px-3.5 py-1.5 rounded-lg bg-rose-600/20 hover:bg-rose-600/35 border border-rose-500/40 text-rose-300 font-semibold transition-all cursor-pointer self-start sm:self-auto shrink-0"
            >
              Clear Session
            </button>
          </div>

          {/* Clear Knowledge Vault Only */}
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 p-3.5 rounded-xl bg-slate-950/60 border border-rose-500/20 text-xs">
            <div className="space-y-0.5">
              <div className="font-semibold text-slate-200">Wipe User Knowledge Vault & Rules</div>
              <p className="text-[11px] text-slate-400">Deletes all saved facts, reminders, and standing autonomous watchers.</p>
            </div>
            {confirmWipe ? (
              <div className="inline-flex items-center gap-1.5 self-start sm:self-auto shrink-0">
                <span className="text-[11px] text-rose-300 font-medium">Confirm wipe?</span>
                <button
                  type="button"
                  onClick={() => {
                    setConfirmWipe(false);
                    onWipeKnowledge();
                  }}
                  className="px-3 py-1 rounded-lg bg-rose-600 hover:bg-rose-500 text-white font-semibold cursor-pointer"
                >
                  Wipe Now
                </button>
                <button
                  type="button"
                  onClick={() => setConfirmWipe(false)}
                  className="px-2.5 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-300 cursor-pointer"
                >
                  Cancel
                </button>
              </div>
            ) : (
              <button
                type="button"
                onClick={() => setConfirmWipe(true)}
                className="px-3.5 py-1.5 rounded-lg bg-rose-600/20 hover:bg-rose-600/35 border border-rose-500/40 text-rose-300 font-semibold transition-all cursor-pointer self-start sm:self-auto shrink-0"
              >
                Wipe Knowledge
              </button>
            )}
          </div>

          {/* Complete Nuclear Reset */}
          <div className="p-4 rounded-xl bg-gradient-to-r from-rose-950/50 to-slate-950/70 border border-rose-500/50 text-xs space-y-3">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
              <div className="space-y-0.5">
                <div className="font-bold text-rose-200 flex items-center gap-1.5">
                  <Trash2 className="w-3.5 h-3.5 text-rose-400" />
                  <span>Factory Nuclear Wipe (Reset Everything)</span>
                </div>
                <p className="text-[11px] text-slate-400">
                  Irreversibly resets local SQLite database, clears vector memories, settings overrides, and runtime state.
                </p>
              </div>
              {!confirmResetStep && (
                <button
                  type="button"
                  onClick={() => {
                    setResetPhrase('');
                    setConfirmResetStep(true);
                  }}
                  className="px-4 py-2 rounded-xl bg-rose-600 hover:bg-rose-500 text-white font-bold transition-all shadow-md shadow-rose-950/60 cursor-pointer self-start sm:self-auto shrink-0"
                >
                  Factory Reset
                </button>
              )}
            </div>

            {confirmResetStep && (
              <div className="pt-3 border-t border-rose-500/30 flex flex-wrap items-center gap-2">
                <span className="text-[11px] text-rose-200 font-semibold">
                  Type <code className="px-1 py-0.5 rounded bg-rose-950 border border-rose-500/40 font-mono">RESET</code> to confirm:
                </span>
                <input
                  type="text"
                  value={resetPhrase}
                  onChange={(e) => setResetPhrase(e.target.value)}
                  placeholder="RESET"
                  className="w-28 px-2.5 py-1 rounded-lg bg-slate-950 border border-rose-500/50 text-xs text-rose-200 font-mono focus:outline-none"
                />
                <button
                  type="button"
                  disabled={resetPhrase.trim().toUpperCase() !== 'RESET'}
                  onClick={() => {
                    setConfirmResetStep(false);
                    setResetPhrase('');
                    onFactoryReset();
                  }}
                  className="px-3 py-1 rounded-lg bg-rose-600 hover:bg-rose-500 disabled:opacity-40 text-white font-bold cursor-pointer"
                >
                  Confirm Nuclear Wipe
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setConfirmResetStep(false);
                    setResetPhrase('');
                  }}
                  className="px-2.5 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-300 cursor-pointer"
                >
                  Cancel
                </button>
              </div>
            )}
          </div>
        </div>
      </div>

      {/* 4. PRIVACY GUARANTEE NOTICE */}
      <div className="p-4 rounded-xl bg-slate-900/40 border border-slate-800/80 text-[11px] text-slate-400 flex items-start gap-3">
        <Sparkles className="w-4 h-4 text-cyan-400 shrink-0 mt-0.5" />
        <div>
          <p className="font-semibold text-slate-300">End-to-End Local Isolation Guarantee</p>
          <p className="text-slate-400 mt-0.5">
            Seyal AI operates on your hardware. Unlike centralized cloud assistants, your prompt tokens and screen captures remain quarantined within your local device boundary.
          </p>
        </div>
      </div>
    </>
  );
};
