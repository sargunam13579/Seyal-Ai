import React, { useEffect, useRef, useState, useCallback } from 'react';
import { Lock, ShieldAlert } from 'lucide-react';
import { settingsApi } from '../../services/api/settings';

export const SECURITY_UPDATED_EVENT = 'seyal:security-updated';

interface SecurityPolicySnapshot {
  locked: boolean;
  pinLockEnabled: boolean;
  pinConfigured: boolean;
  autoLockMinutes: number;
}

export const AppLockGate: React.FC = () => {
  const [policy, setPolicy] = useState<SecurityPolicySnapshot>({
    locked: false,
    pinLockEnabled: false,
    pinConfigured: false,
    autoLockMinutes: 15,
  });
  const [unlockInput, setUnlockInput] = useState('');
  const [unlockError, setUnlockError] = useState<string | null>(null);
  const [isUnlocking, setIsUnlocking] = useState(false);

  const policyRef = useRef<SecurityPolicySnapshot>(policy);
  const idleTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => {
    policyRef.current = policy;
  }, [policy]);

  const refreshSecurityPolicy = useCallback(async () => {
    try {
      const resp = await settingsApi.getSecuritySettings();
      if (!resp) return;
      const next: SecurityPolicySnapshot = {
        locked: Boolean(resp.locked),
        pinLockEnabled: Boolean(resp.pinLockEnabled),
        pinConfigured: Boolean(resp.pinConfigured),
        autoLockMinutes: typeof resp.autoLockMinutes === 'number' ? resp.autoLockMinutes : 15,
      };
      policyRef.current = next;
      setPolicy(next);
    } catch {
      // Backend may still be booting
    }
  }, []);

  const engageLock = useCallback(async () => {
    if (!policyRef.current.pinConfigured || policyRef.current.locked) return;
    try {
      const res = await settingsApi.lockApp();
      if (res.locked) {
        const next = { ...policyRef.current, locked: true };
        policyRef.current = next;
        setPolicy(next);
        setUnlockInput('');
        setUnlockError(null);
      }
    } catch {
      // ignore if PIN not configured
    }
  }, []);

  // Hydrate lock & auto-lock policy on startup and whenever SecurityLoginTab updates it
  useEffect(() => {
    void refreshSecurityPolicy();

    const handleSecurityUpdated = (e: Event) => {
      const detail = (e as CustomEvent<Partial<SecurityPolicySnapshot>>).detail;
      if (detail && typeof detail === 'object') {
        setPolicy((prev) => {
          const next = { ...prev, ...detail };
          policyRef.current = next;
          return next;
        });
      } else {
        void refreshSecurityPolicy();
      }
    };

    window.addEventListener(SECURITY_UPDATED_EVENT, handleSecurityUpdated);
    return () => {
      window.removeEventListener(SECURITY_UPDATED_EVENT, handleSecurityUpdated);
    };
  }, [refreshSecurityPolicy]);

  // Global Ctrl+Shift+L lock shortcut
  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.ctrlKey && e.shiftKey && !e.altKey && e.key.toLowerCase() === 'l') {
        if (policyRef.current.pinConfigured && !policyRef.current.locked) {
          e.preventDefault();
          void engageLock();
        }
      }
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => {
      window.removeEventListener('keydown', handleKeyDown);
    };
  }, [engageLock]);

  // Real Inactivity Auto-Lock timer
  useEffect(() => {
    if (idleTimerRef.current) {
      clearTimeout(idleTimerRef.current);
      idleTimerRef.current = null;
    }

    if (
      policy.locked ||
      !policy.pinLockEnabled ||
      !policy.pinConfigured ||
      policy.autoLockMinutes <= 0
    ) {
      return;
    }

    const timeoutMs = policy.autoLockMinutes * 60 * 1000;
    const resetTimer = () => {
      if (idleTimerRef.current) clearTimeout(idleTimerRef.current);
      idleTimerRef.current = setTimeout(() => {
        void engageLock();
      }, timeoutMs);
    };

    resetTimer();
    const events: Array<keyof WindowEventMap> = ['mousemove', 'keydown', 'pointerdown', 'wheel'];
    events.forEach((evt) => window.addEventListener(evt, resetTimer, { passive: true }));
    return () => {
      if (idleTimerRef.current) clearTimeout(idleTimerRef.current);
      events.forEach((evt) => window.removeEventListener(evt, resetTimer));
    };
  }, [policy.locked, policy.pinLockEnabled, policy.pinConfigured, policy.autoLockMinutes, engageLock]);

  const handleUnlockSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const val = unlockInput.trim();
    if (!val) return;
    setIsUnlocking(true);
    setUnlockError(null);
    try {
      const payload = val.startsWith('seyal-') ? { recoveryKey: val } : { pin: val };
      const res = await settingsApi.unlockApp(payload);
      if (res.verified) {
        const next = { ...policyRef.current, locked: false };
        policyRef.current = next;
        setPolicy(next);
        setUnlockInput('');
        window.dispatchEvent(
          new CustomEvent(SECURITY_UPDATED_EVENT, { detail: { locked: false } })
        );
      }
    } catch (err: any) {
      setUnlockError(err?.response?.data?.detail || 'Invalid PIN or recovery key.');
    } finally {
      setIsUnlocking(false);
    }
  };

  if (!policy.locked) return null;

  return (
    <div className="fixed inset-0 z-[100] bg-slate-950/95 backdrop-blur-md flex items-center justify-center p-4">
      <form
        onSubmit={(e) => void handleUnlockSubmit(e)}
        className="w-full max-w-sm rounded-2xl bg-slate-900 border border-cyan-500/40 p-6 space-y-4 shadow-2xl"
      >
        <div className="flex items-center gap-3">
          <div className="p-2.5 rounded-xl bg-cyan-500/10 border border-cyan-500/30 text-cyan-300">
            <Lock className="w-5 h-5" />
          </div>
          <div>
            <h3 className="text-sm font-bold text-slate-100">Seyal AI Locked</h3>
            <p className="text-xs text-slate-400">Enter your Master PIN or Vault Recovery Key</p>
          </div>
        </div>

        <input
          type="password"
          value={unlockInput}
          onChange={(e) => setUnlockInput(e.target.value)}
          placeholder="PIN or seyal-xxxx-xxxx-xxxx-xxxx"
          autoFocus
          className="w-full bg-slate-950 border border-slate-700 focus:border-cyan-500 rounded-xl px-3.5 py-2.5 text-sm text-slate-100 font-mono focus:outline-none"
        />

        {unlockError && (
          <div className="flex items-center gap-2 text-xs text-rose-400 bg-rose-950/40 border border-rose-500/30 rounded-lg px-3 py-2">
            <ShieldAlert className="w-4 h-4 shrink-0" />
            <span>{unlockError}</span>
          </div>
        )}

        <button
          type="submit"
          disabled={isUnlocking || !unlockInput.trim()}
          className="w-full py-2.5 rounded-xl bg-cyan-600 hover:bg-cyan-500 disabled:opacity-50 text-white text-xs font-semibold transition-all cursor-pointer"
        >
          {isUnlocking ? 'Verifying...' : 'Unlock Seyal AI'}
        </button>
      </form>
    </div>
  );
};
