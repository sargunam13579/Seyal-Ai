import React, { useState, useRef, useEffect, useCallback } from 'react';
import {
  Bell,
  Play,
  RotateCcw,
} from 'lucide-react';
import { api } from '../../../services/api';
import { settingsApi } from '../../../services/api/settings';
import {
  defaultNotifSettings,
  playChimePreset,
  formatNotificationTimestamp,
  isWithinQuietHours,
  MasterSoundCard,
  BannerDisplayCard,
  EventChannelsCard,
  QuietHoursCard,
  WebhooksMobileCard,
  NotificationAuditLogCard,
} from './notifications';
import type { NotificationSettings, NotificationHistoryItem } from './notifications';

export type { NotificationSettings };

function mapHistoryItems(rawItems: any[]): NotificationHistoryItem[] {
  return rawItems.map((item: any, idx: number) => ({
    id: String(item.id || `hist_${idx}`),
    title: String(item.title || 'System Notification'),
    detail: String(item.detail || ''),
    timestamp: formatNotificationTimestamp(item.timestamp),
    status: (
      ['success', 'warning', 'error', 'info'].includes(item.status) ? item.status : 'info'
    ) as NotificationHistoryItem['status'],
    suppressed: Boolean(item.suppressed),
    suppressed_reason: item.suppressed_reason || undefined,
  }));
}

const DEBOUNCED_KEYS = new Set<keyof NotificationSettings>([
  'soundVolume',
  'toastDurationSeconds',
  'quietHoursStart',
  'quietHoursEnd',
]);

export const NotificationsTab: React.FC = () => {
  const [notifSettings, setNotifSettings] = useState<NotificationSettings>(() => {
    try {
      const saved = localStorage.getItem('seyal_notification_config');
      return saved ? { ...defaultNotifSettings, ...JSON.parse(saved) } : defaultNotifSettings;
    } catch {
      return defaultNotifSettings;
    }
  });

  const [browserPerm, setBrowserPerm] = useState<string>(() => {
    return typeof window !== 'undefined' && 'Notification' in window ? Notification.permission : 'default';
  });

  const [showTestToast, setShowTestToast] = useState(false);
  const [testToastSubtitle, setTestToastSubtitle] = useState<string>('');
  const [webhookInput, setWebhookInput] = useState(() => notifSettings.webhookUrl || '');
  const [webhookSaved, setWebhookSaved] = useState(false);
  const [isTestingWebhook, setIsTestingWebhook] = useState(false);
  const [webhookStatusText, setWebhookStatusText] = useState<string | null>(null);
  const [historyItems, setHistoryItems] = useState<NotificationHistoryItem[]>([]);

  const testToastTimerRef = useRef<number | null>(null);
  const webhookStatusTimerRef = useRef<number | null>(null);
  const debounceTimersRef = useRef<Record<string, number>>({});

  // Load persisted notification preferences & history from backend on mount
  useEffect(() => {
    let cancelled = false;

    settingsApi
      .getNotificationSettings()
      .then((resp) => {
        if (cancelled || !resp) return;
        const merged = { ...defaultNotifSettings, ...resp } as NotificationSettings;
        setNotifSettings(merged);
        setWebhookInput(merged.webhookUrl || '');
        try {
          localStorage.setItem('seyal_notification_config', JSON.stringify(merged));
        } catch {
          // ignore
        }
      })
      .catch((err) => console.warn('Could not load notification preferences:', err));

    settingsApi
      .getNotificationHistory(50)
      .then((res) => {
        if (cancelled) return;
        const items = Array.isArray(res?.items) ? res.items : [];
        setHistoryItems(mapHistoryItems(items));
      })
      .catch((err) => console.warn('Could not load notification history:', err));

    return () => {
      cancelled = true;
      if (testToastTimerRef.current !== null) window.clearTimeout(testToastTimerRef.current);
      if (webhookStatusTimerRef.current !== null) window.clearTimeout(webhookStatusTimerRef.current);
      Object.values(debounceTimersRef.current).forEach((id) => window.clearTimeout(id));
    };
  }, []);

  const persistSettingPatch = useCallback((patch: Partial<NotificationSettings>) => {
    void settingsApi.updateNotificationSettings(patch).catch((err) => {
      console.warn('Failed to persist notification setting to backend:', err);
    });
  }, []);

  const updateNotifSetting = <K extends keyof NotificationSettings>(
    key: K,
    value: NotificationSettings[K]
  ) => {
    setNotifSettings((prev) => {
      const updated = { ...prev, [key]: value };
      try {
        localStorage.setItem('seyal_notification_config', JSON.stringify(updated));
      } catch (e) {
        console.error('Failed to save notification settings', e);
      }
      return updated;
    });

    if (DEBOUNCED_KEYS.has(key)) {
      const existing = debounceTimersRef.current[String(key)];
      if (existing) window.clearTimeout(existing);
      debounceTimersRef.current[String(key)] = window.setTimeout(() => {
        persistSettingPatch({ [key]: value } as Partial<NotificationSettings>);
        delete debounceTimersRef.current[String(key)];
      }, 250);
    } else {
      persistSettingPatch({ [key]: value } as Partial<NotificationSettings>);
    }
  };

  const handleRequestDesktopPermission = async () => {
    if (typeof window !== 'undefined' && 'Notification' in window) {
      try {
        const perm = await Notification.requestPermission();
        setBrowserPerm(perm);
      } catch (e) {
        console.error('Error requesting notification permission', e);
      }
    }
  };

  const handleSendTestNotification = () => {
    const inQuietHours = isWithinQuietHours(notifSettings);
    const mutedByShield = notifSettings.doNotDisturb || inQuietHours;

    // 1. Play auditory chime synthesizer (respects 0% volume, DND, and Quiet Hours)
    if (notifSettings.soundAlerts && !mutedByShield) {
      playChimePreset(notifSettings.soundPreset, (notifSettings.soundVolume ?? 80) / 100);
    }

    // 2. Fire native desktop notification if granted & not suppressed
    if (
      notifSettings.desktopNotifications &&
      !mutedByShield &&
      typeof window !== 'undefined' &&
      'Notification' in window &&
      Notification.permission === 'granted'
    ) {
      try {
        new Notification('⚡ Seyal AI Sovereign Alert', {
          body: `Autonomous agent test alert triggered (${notifSettings.soundPreset} theme active).`,
          icon: '/app-logo.png',
        });
      } catch (e) {
        console.warn('Native desktop notification failed:', e);
      }
    }

    // 3. Record test notification in persistent backend history
    void settingsApi
      .broadcastNotification({
        title: 'Seyal AI Test Alert',
        detail: `Autonomous agent test alert triggered (${notifSettings.soundPreset} sound preset).`,
        status: 'info',
        webhook_url:
          notifSettings.webhookEnabled && notifSettings.webhookUrl ? notifSettings.webhookUrl : null,
      })
      .then(() => settingsApi.getNotificationHistory(50))
      .then((res) => {
        const items = Array.isArray(res?.items) ? res.items : [];
        setHistoryItems(mapHistoryItems(items));
      })
      .catch((err) => console.warn('Could not record test notification:', err));

    // 4. Show floating in-app live preview toast positioned according to bannerPosition
    setTestToastSubtitle(
      mutedByShield
        ? notifSettings.doNotDisturb
          ? 'Do Not Disturb is ON — sound & desktop popup were muted, audit event recorded.'
          : `Quiet Hours (${notifSettings.quietHoursStart}–${notifSettings.quietHoursEnd}) active — sound & popup muted.`
        : `Autonomous task alerts, auditory chimes (${notifSettings.soundPreset} @ ${notifSettings.soundVolume ?? 80}%), and banner cadence are active.`
    );
    setShowTestToast(true);
    if (testToastTimerRef.current !== null) window.clearTimeout(testToastTimerRef.current);
    testToastTimerRef.current = window.setTimeout(() => {
      setShowTestToast(false);
      testToastTimerRef.current = null;
    }, (notifSettings.toastDurationSeconds ?? 5) * 1000);
  };

  const handleTestWebhook = async () => {
    const url = webhookInput.trim();
    if (!url) {
      setWebhookStatusText('Please enter a webhook URL first.');
      return;
    }
    setIsTestingWebhook(true);
    setWebhookStatusText('Dispatching test webhook payload...');
    try {
      const res = await api.testWebhook(url);
      if (res.success) {
        setWebhookStatusText(`✅ Delivered! HTTP ${res.statusCode} (${res.latencyMs}ms)`);
      } else {
        setWebhookStatusText(`❌ Delivery failed: ${res.error || res.message}`);
      }
    } catch (e: any) {
      setWebhookStatusText(`❌ Error: ${e?.response?.data?.detail || e?.message || e}`);
    } finally {
      setIsTestingWebhook(false);
      if (webhookStatusTimerRef.current !== null) window.clearTimeout(webhookStatusTimerRef.current);
      webhookStatusTimerRef.current = window.setTimeout(() => {
        setWebhookStatusText(null);
        webhookStatusTimerRef.current = null;
      }, 6000);
    }
  };

  const handleClearHistory = async () => {
    setHistoryItems([]);
    localStorage.removeItem('seyal_notif_history');
    try {
      await settingsApi.clearNotificationHistory();
    } catch (err) {
      console.warn('Failed to clear backend notification history:', err);
    }
  };

  const handleRestoreDefaults = () => {
    setNotifSettings(defaultNotifSettings);
    try {
      localStorage.setItem('seyal_notification_config', JSON.stringify(defaultNotifSettings));
    } catch {
      // ignore
    }
    setWebhookInput('');
    void settingsApi.updateNotificationSettings(defaultNotifSettings).catch((err) => {
      console.warn('Failed to restore default notification settings:', err);
    });
  };

  const renderNotifToggle = (checked: boolean, onChange: (val: boolean) => void) => (
    <button
      type="button"
      onClick={() => onChange(!checked)}
      className={`w-11 h-6 flex items-center rounded-full p-1 transition-all cursor-pointer shrink-0 ${
        checked
          ? 'bg-cyan-500 justify-end shadow-sm shadow-cyan-500/50'
          : 'bg-slate-700/80 justify-start hover:bg-slate-600'
      }`}
    >
      <span className="w-4 h-4 rounded-full bg-white shadow-md transition-all" />
    </button>
  );

  const toastPositionClasses =
    notifSettings.bannerPosition === 'bottom-right'
      ? 'bottom-6 right-6'
      : notifSettings.bannerPosition === 'top-center'
        ? 'top-20 left-1/2 -translate-x-1/2'
        : 'top-20 right-6';

  return (
    <div className="flex-1 flex flex-col h-full overflow-y-auto custom-scrollbar animate-fadeIn">
      {/* Positioned Floating Live Preview Toast */}
      {showTestToast && (
        <div
          className={`fixed ${toastPositionClasses} z-50 max-w-md w-[calc(100%-2rem)] p-4 rounded-xl bg-[#0b1b36]/95 backdrop-blur-md border-2 border-cyan-400 text-white shadow-[0_8px_30px_rgba(0,240,255,0.4)] ring-2 ring-cyan-400/40 flex items-center justify-between gap-4 animate-fadeIn`}
        >
          <div className="flex items-center gap-3">
            <div className="w-8 h-8 rounded-full bg-cyan-400 text-slate-950 flex items-center justify-center font-bold text-sm shrink-0 shadow-md">
              ✓
            </div>
            <div>
              <div className="text-xs font-bold text-white flex items-center gap-2">
                <span>Seyal AI Notification Preview</span>
                <span className="text-[10px] px-2 py-0.5 rounded bg-cyan-500/20 text-cyan-300 border border-cyan-400/40 font-mono">
                  {notifSettings.bannerPosition.toUpperCase()}
                </span>
              </div>
              <div className="text-[11px] text-cyan-100/90 mt-0.5">{testToastSubtitle}</div>
            </div>
          </div>
          <button
            type="button"
            onClick={() => setShowTestToast(false)}
            className="px-2.5 py-1 rounded-lg bg-cyan-950/60 hover:bg-cyan-900 border border-cyan-500/40 text-xs text-cyan-200 cursor-pointer shrink-0"
          >
            Dismiss
          </button>
        </div>
      )}

      {/* Top Sticky Header */}
      <div className="px-8 py-5 border-b border-cyan-500/20 shrink-0 sticky top-0 bg-[#080e1d]/95 backdrop-blur-md z-40 flex flex-wrap items-center justify-between gap-4">
        <div>
          <div className="flex items-center gap-2.5">
            <div className="p-2 rounded-xl bg-cyan-500/10 border border-cyan-500/30 text-cyan-300">
              <Bell className="w-5 h-5" />
            </div>
            <div>
              <h2 className="text-base font-bold text-slate-100 flex items-center gap-2">
                <span>Notifications & System Alert Soundscapes</span>
              </h2>
              <p className="text-xs text-slate-400">
                Auditory earcon chimes, desktop toast banners, remote webhook relays, and focus shields
              </p>
            </div>
          </div>
        </div>

        {/* Top Right Actions */}
        <div className="flex flex-wrap items-center gap-2.5">
          <button
            type="button"
            onClick={handleRestoreDefaults}
            className="text-xs px-3 py-1.5 rounded-lg border border-slate-700 hover:border-slate-600 text-slate-400 hover:text-slate-200 bg-slate-900/60 transition-all flex items-center gap-1.5 cursor-pointer"
            title="Restore default notification preferences"
          >
            <RotateCcw className="w-3.5 h-3.5" />
            Restore Defaults
          </button>

          <button
            type="button"
            onClick={handleSendTestNotification}
            className="px-4 py-2 rounded-xl bg-gradient-to-r from-cyan-600 via-blue-600 to-cyan-500 hover:from-cyan-500 hover:to-blue-400 text-white font-semibold text-xs flex items-center gap-2 shadow-lg shadow-cyan-950/40 border border-cyan-400/40 transition-all cursor-pointer active:scale-95 shrink-0"
            title="Trigger live desktop notification and chime preview"
          >
            <Play className="w-3.5 h-3.5 fill-current text-white" />
            <span>Send Test Notification</span>
          </button>
        </div>
      </div>

      {/* Content Area */}
      <div className="p-8 sm:p-10 space-y-6 w-full max-w-5xl">
        {/* 1. Master Controls & Auditory Sound Themes */}
        <MasterSoundCard
          notifSettings={notifSettings}
          updateNotifSetting={updateNotifSetting}
          browserPerm={browserPerm}
          onRequestDesktopPermission={handleRequestDesktopPermission}
          onPlayPreset={(presetId, vol) => playChimePreset(presetId, vol)}
          renderNotifToggle={renderNotifToggle}
        />

        {/* 2. Banner Position & Display Cadence */}
        <BannerDisplayCard
          notifSettings={notifSettings}
          updateNotifSetting={updateNotifSetting}
        />

        {/* 3. Task-Specific Event Triggers */}
        <EventChannelsCard
          notifSettings={notifSettings}
          updateNotifSetting={updateNotifSetting}
          renderNotifToggle={renderNotifToggle}
        />

        {/* 4. Smart Focus, Vision Shield & Quiet Hours */}
        <QuietHoursCard
          notifSettings={notifSettings}
          updateNotifSetting={updateNotifSetting}
          renderNotifToggle={renderNotifToggle}
        />

        {/* 5. Remote Webhook & Mobile Channels */}
        <WebhooksMobileCard
          notifSettings={notifSettings}
          updateNotifSetting={updateNotifSetting}
          webhookInput={webhookInput}
          setWebhookInput={setWebhookInput}
          webhookSaved={webhookSaved}
          setWebhookSaved={setWebhookSaved}
          isTestingWebhook={isTestingWebhook}
          onTestWebhook={handleTestWebhook}
          webhookStatusText={webhookStatusText}
          renderNotifToggle={renderNotifToggle}
        />

        {/* 6. Recent Notification History Feed */}
        <NotificationAuditLogCard
          historyItems={historyItems}
          onClearHistory={handleClearHistory}
        />
      </div>
    </div>
  );
};

export default NotificationsTab;
