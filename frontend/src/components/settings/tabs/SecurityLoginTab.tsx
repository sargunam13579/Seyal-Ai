import React, { useEffect, useState, useRef, useCallback } from 'react';
import { Check, ShieldAlert } from 'lucide-react';
import { settingsApi } from '../../../services/api/settings';
import { SECURITY_UPDATED_EVENT } from '../../security/AppLockGate';
import {
  defaultSecuritySettings,
  SecurityLoginHeaderHUD,
  DeviceAccessControlCard,
  HardwareKeystoreCard,
  EmergencyVaultRecoveryCard,
  ActiveSessionsDeviceCard,
} from './security';
import type { SecuritySettings, PairedDeviceItem } from './security';

export const SecurityLoginTab: React.FC = () => {
  const [securitySettings, setSecuritySettings] = useState<SecuritySettings>(defaultSecuritySettings);
  const [pinConfigured, setPinConfigured] = useState(false);
  const [pinChangeInput, setPinChangeInput] = useState('');
  const [showPin, setShowPin] = useState(false);
  const [showRecoveryKey, setShowRecoveryKey] = useState(false);
  const [copiedRecovery, setCopiedRecovery] = useState(false);
  const [toast, setToast] = useState<{ type: 'success' | 'error'; message: string } | null>(null);
  const [pairedDevices, setPairedDevices] = useState<PairedDeviceItem[]>([]);
  const [loadingDevices, setLoadingDevices] = useState(false);
  const [revokingId, setRevokingId] = useState<string | null>(null);

  const toastTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const copiedTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const showToast = useCallback((message: string, type: 'success' | 'error' = 'success') => {
    setToast({ type, message });
    if (toastTimerRef.current) clearTimeout(toastTimerRef.current);
    toastTimerRef.current = setTimeout(() => setToast(null), 4000);
  }, []);

  const broadcastSecurityUpdate = useCallback((detail: Record<string, unknown>) => {
    window.dispatchEvent(new CustomEvent(SECURITY_UPDATED_EVENT, { detail }));
  }, []);

  const loadPairedDevices = async () => {
    setLoadingDevices(true);
    try {
      const res = await settingsApi.listPairedDevices();
      setPairedDevices(Array.isArray(res?.devices) ? res.devices : []);
    } catch (err) {
      console.warn('Could not fetch paired devices:', err);
    } finally {
      setLoadingDevices(false);
    }
  };

  useEffect(() => {
    // Remove legacy plaintext PIN/recovery key entries from browser localStorage
    try {
      localStorage.removeItem('seyal_security_config');
    } catch {
      // ignore
    }

    let cancelled = false;
    settingsApi
      .getSecuritySettings()
      .then((resp) => {
        if (cancelled) return;
        setSecuritySettings((prev) => ({
          ...prev,
          pinLockEnabled: resp.pinLockEnabled,
          biometricsEnabled: resp.biometricsEnabled,
          autoLockMinutes: resp.autoLockMinutes,
          localVaultEncrypted: resp.localVaultEncrypted,
          clearClipboardOnLock: resp.clearClipboardOnLock,
          antiBruteForceLockout: resp.antiBruteForceLockout,
          maxFailedAttempts: resp.maxFailedAttempts,
          recoveryKey: resp.recoveryKeyMasked,
        }));
        setPinConfigured(Boolean(resp.pinConfigured));
        broadcastSecurityUpdate({
          locked: Boolean(resp.locked),
          pinLockEnabled: Boolean(resp.pinLockEnabled),
          pinConfigured: Boolean(resp.pinConfigured),
          autoLockMinutes: resp.autoLockMinutes,
        });
      })
      .catch((err) => {
        console.warn('Could not load backend security settings:', err);
      });

    void settingsApi
      .listPairedDevices()
      .then((res) => {
        if (!cancelled) {
          setPairedDevices(Array.isArray(res?.devices) ? res.devices : []);
        }
      })
      .catch(() => {});

    return () => {
      cancelled = true;
      if (toastTimerRef.current) clearTimeout(toastTimerRef.current);
      if (copiedTimerRef.current) clearTimeout(copiedTimerRef.current);
    };
  }, [broadcastSecurityUpdate]);

  const updateSecuritySetting = <K extends keyof SecuritySettings>(
    key: K,
    val: SecuritySettings[K]
  ) => {
    const prevVal = securitySettings[key];
    setSecuritySettings((prev) => ({ ...prev, [key]: val }));
    if (key === 'pinCode' || key === 'recoveryKey') return;

    void settingsApi
      .updateSecuritySettings({ [key]: val } as any)
      .then((resp) => {
        broadcastSecurityUpdate({
          pinLockEnabled: resp.pinLockEnabled,
          pinConfigured: resp.pinConfigured,
          autoLockMinutes: resp.autoLockMinutes,
          locked: resp.locked,
        });
      })
      .catch((err) => {
        setSecuritySettings((prev) => ({ ...prev, [key]: prevVal }));
        showToast(
          `Failed to save security setting: ${err?.response?.data?.detail || err.message}`,
          'error'
        );
      });
  };

  const handleUpdatePin = async () => {
    const cleaned = pinChangeInput.trim();
    if (cleaned.length >= 4 && cleaned.length <= 6 && /^\d+$/.test(cleaned)) {
      try {
        await settingsApi.setSecurityPin(cleaned);
        setPinChangeInput('');
        setPinConfigured(true);
        setSecuritySettings((prev) => ({ ...prev, pinLockEnabled: true }));
        broadcastSecurityUpdate({ pinConfigured: true, pinLockEnabled: true });
        showToast('Master Passcode PIN hashed & saved in encrypted SecretVault');
      } catch (err: any) {
        showToast(`PIN update failed: ${err?.response?.data?.detail || err.message}`, 'error');
      }
    } else {
      showToast('PIN must be 4 to 6 numeric digits', 'error');
    }
  };

  const handleToggleRevealRecoveryKey = async (nextShow: boolean) => {
    if (!nextShow) {
      setShowRecoveryKey(false);
      return;
    }
    try {
      const { recoveryKey } = await settingsApi.revealRecoveryKey();
      setSecuritySettings((prev) => ({ ...prev, recoveryKey }));
      setShowRecoveryKey(true);
    } catch (err: any) {
      showToast(
        `Could not load recovery key: ${err?.response?.data?.detail || err.message}`,
        'error'
      );
    }
  };

  const handleCopyRecoveryKey = async () => {
    try {
      const { recoveryKey } = await settingsApi.revealRecoveryKey();
      await navigator.clipboard.writeText(recoveryKey);
      setCopiedRecovery(true);
      if (copiedTimerRef.current) clearTimeout(copiedTimerRef.current);
      copiedTimerRef.current = setTimeout(() => setCopiedRecovery(false), 2000);
      showToast('Vault Recovery Key copied to clipboard');
    } catch (err: any) {
      showToast(
        `Could not copy recovery key: ${err?.response?.data?.detail || err.message}`,
        'error'
      );
    }
  };

  const handleLockNow = async () => {
    try {
      const res = await settingsApi.lockApp();
      broadcastSecurityUpdate({ locked: Boolean(res.locked) });
      showToast(
        res.clipboardCleared
          ? 'Application locked & clipboard cleared.'
          : 'Application locked.'
      );
    } catch (err: any) {
      showToast(
        err?.response?.data?.detail || 'Set a 4-6 digit Master PIN before locking.',
        'error'
      );
    }
  };

  const handleDisconnectDevice = async (deviceId: string) => {
    setRevokingId(deviceId);
    try {
      await settingsApi.revokePairedDevice(deviceId);
      setPairedDevices((prev) => prev.filter((d) => d.device_id !== deviceId));
      showToast(`Revoked and disconnected device '${deviceId}'`);
    } catch (err: any) {
      showToast(
        `Failed to disconnect device: ${err?.response?.data?.detail || err.message}`,
        'error'
      );
    } finally {
      setRevokingId(null);
    }
  };

  const handleRevokeAllOther = async () => {
    if (pairedDevices.length === 0) return;
    setRevokingId('__all__');
    try {
      await Promise.all(pairedDevices.map((d) => settingsApi.revokePairedDevice(d.device_id)));
      setPairedDevices([]);
      showToast('All paired companion devices revoked');
    } catch (err: any) {
      showToast(
        `Failed to revoke devices: ${err?.response?.data?.detail || err.message}`,
        'error'
      );
      await loadPairedDevices();
    } finally {
      setRevokingId(null);
    }
  };

  const handleResetDefaults = async () => {
    try {
      const resp = await settingsApi.updateSecuritySettings({
        pinLockEnabled: false,
        biometricsEnabled: false,
        autoLockMinutes: 15,
        localVaultEncrypted: true,
        clearClipboardOnLock: true,
        antiBruteForceLockout: true,
        maxFailedAttempts: 5,
      });
      setSecuritySettings((prev) => ({
        ...prev,
        pinLockEnabled: resp.pinLockEnabled,
        biometricsEnabled: resp.biometricsEnabled,
        autoLockMinutes: resp.autoLockMinutes,
        localVaultEncrypted: resp.localVaultEncrypted,
        clearClipboardOnLock: resp.clearClipboardOnLock,
        antiBruteForceLockout: resp.antiBruteForceLockout,
        maxFailedAttempts: resp.maxFailedAttempts,
      }));
      setPinConfigured(Boolean(resp.pinConfigured));
      broadcastSecurityUpdate({
        pinLockEnabled: resp.pinLockEnabled,
        pinConfigured: resp.pinConfigured,
        autoLockMinutes: resp.autoLockMinutes,
        locked: resp.locked,
      });
      showToast('Security preferences reset to defaults');
    } catch (err: any) {
      showToast(`Reset failed: ${err?.response?.data?.detail || err.message}`, 'error');
    }
  };

  return (
    <div className="flex-1 flex flex-col h-full overflow-y-auto custom-scrollbar animate-fadeIn relative">
      <SecurityLoginHeaderHUD
        securitySettings={securitySettings}
        activeSessionsCount={1 + pairedDevices.length}
        onResetDefaults={() => void handleResetDefaults()}
        onLockNow={() => void handleLockNow()}
      />

      {toast && (
        <div
          className={`mx-6 sm:mx-8 mt-4 text-xs px-4 py-2.5 rounded-lg flex items-center gap-2.5 shadow-lg border animate-in fade-in ${
            toast.type === 'error'
              ? 'bg-rose-950/80 border-rose-500/40 text-rose-200 shadow-rose-950/50'
              : 'bg-cyan-950/80 border-cyan-500/40 text-cyan-300 shadow-cyan-950/50'
          }`}
        >
          {toast.type === 'error' ? (
            <ShieldAlert className="w-4 h-4 text-rose-400 shrink-0" />
          ) : (
            <Check className="w-4 h-4 text-cyan-400 shrink-0" />
          )}
          <span className="font-medium">{toast.message}</span>
        </div>
      )}

      <div className="p-6 sm:p-8 space-y-6 w-full max-w-5xl mx-auto">
        <DeviceAccessControlCard
          securitySettings={securitySettings}
          pinConfigured={pinConfigured}
          pinChangeInput={pinChangeInput}
          showPin={showPin}
          setPinChangeInput={setPinChangeInput}
          setShowPin={setShowPin}
          onUpdatePin={() => void handleUpdatePin()}
          onUpdateSetting={updateSecuritySetting}
        />

        <HardwareKeystoreCard />

        <EmergencyVaultRecoveryCard
          recoveryKey={securitySettings.recoveryKey}
          showRecoveryKey={showRecoveryKey}
          copiedRecovery={copiedRecovery}
          setShowRecoveryKey={(next) => void handleToggleRevealRecoveryKey(next)}
          onCopyRecoveryKey={() => void handleCopyRecoveryKey()}
        />

        <ActiveSessionsDeviceCard
          pairedDevices={pairedDevices}
          loadingDevices={loadingDevices}
          revokingId={revokingId}
          onRefreshDevices={() => void loadPairedDevices()}
          onRevokeAllOther={() => void handleRevokeAllOther()}
          onDisconnectDevice={(id) => void handleDisconnectDevice(id)}
        />
      </div>
    </div>
  );
};
