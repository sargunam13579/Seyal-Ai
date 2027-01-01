export interface NotificationSettings {
  desktopNotifications: boolean;
  soundAlerts: boolean;
  soundVolume: number;
  soundPreset: 'cyber-crystal' | 'soft-glass' | 'scifi-pulse' | 'arcade-blip';
  bannerPosition: 'top-right' | 'bottom-right' | 'top-center';
  toastDurationSeconds: number;
  taskCompleted: boolean;
  needsApproval: boolean;
  taskFailed: boolean;
  milestoneSteps: boolean;
  doNotDisturb: boolean;
  quietHoursEnabled: boolean;
  quietHoursStart: string;
  quietHoursEnd: string;
  autoMuteScreenControl: boolean;
  fullScreenSuppress: boolean;
  webhookEnabled: boolean;
  webhookUrl: string;
  dailySummary: boolean;
  mobilePushEnabled: boolean;
}

export const defaultNotifSettings: NotificationSettings = {
  desktopNotifications: true,
  soundAlerts: true,
  soundVolume: 80,
  soundPreset: 'cyber-crystal',
  bannerPosition: 'top-right',
  toastDurationSeconds: 5,
  taskCompleted: true,
  needsApproval: true,
  taskFailed: true,
  milestoneSteps: false,
  doNotDisturb: false,
  quietHoursEnabled: true,
  quietHoursStart: '22:00',
  quietHoursEnd: '08:00',
  autoMuteScreenControl: true,
  fullScreenSuppress: true,
  webhookEnabled: false,
  webhookUrl: '',
  dailySummary: true,
  mobilePushEnabled: true,
};

export interface NotificationHistoryItem {
  id: string;
  title: string;
  detail: string;
  timestamp: string;
  status: 'success' | 'warning' | 'error' | 'info';
  suppressed?: boolean;
  suppressed_reason?: string;
}

export const SOUND_PRESETS = [
  {
    id: 'cyber-crystal',
    name: 'Cyber Crystal',
    tag: 'Signature Synth Dual-Tone',
    desc: 'Harmonic sine frequencies (587Hz & 880Hz)',
  },
  {
    id: 'soft-glass',
    name: 'Soft Glass Ping',
    tag: 'Warm Calm Workspace',
    desc: 'Gentle triangle warm tone (440Hz & 659Hz)',
  },
  {
    id: 'scifi-pulse',
    name: 'Sci-Fi Pulse',
    tag: 'Futuristic Sweep',
    desc: 'Ascending sweep with smooth resonance',
  },
  {
    id: 'arcade-blip',
    name: 'Arcade Blip',
    tag: 'Retro 8-Bit Arpeggio',
    desc: 'Triad harmonic square chime (523Hz, 659Hz, 784Hz)',
  },
];

export const formatNotificationTimestamp = (raw?: string | number | null): string => {
  if (raw === null || raw === undefined || raw === '') return 'Recent';
  if (typeof raw === 'string' && /^\d{1,2}:\d{2}(:\d{2})?$/.test(raw.trim())) {
    return raw.trim().slice(0, 5);
  }
  const d = new Date(raw);
  if (Number.isNaN(d.getTime())) {
    return String(raw);
  }
  return d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
};

export const isWithinQuietHours = (
  settings: Pick<NotificationSettings, 'quietHoursEnabled' | 'quietHoursStart' | 'quietHoursEnd'>,
  nowDate: Date = new Date()
): boolean => {
  if (!settings.quietHoursEnabled) return false;
  const parseMins = (hhmm: string): number | null => {
    const parts = String(hhmm || '').split(':');
    if (parts.length < 2) return null;
    const h = Number(parts[0]);
    const m = Number(parts[1]);
    if (Number.isNaN(h) || Number.isNaN(m)) return null;
    return h * 60 + m;
  };
  const startMins = parseMins(settings.quietHoursStart);
  const endMins = parseMins(settings.quietHoursEnd);
  if (startMins === null || endMins === null || startMins === endMins) return false;

  const curMins = nowDate.getHours() * 60 + nowDate.getMinutes();
  if (startMins < endMins) {
    return curMins >= startMins && curMins < endMins;
  }
  return curMins >= startMins || curMins < endMins;
};

export const playChimePreset = (presetId: string, vol = 0.8) => {
  if (vol <= 0) return;
  try {
    const AudioCtx = window.AudioContext || (window as any).webkitAudioContext;
    if (!AudioCtx) return;
    const ctx = new AudioCtx();
    const now = ctx.currentTime;
    const safeVol = Math.max(0.01, Math.min(1, vol));

    if (presetId === 'cyber-crystal') {
      const osc1 = ctx.createOscillator();
      const gain1 = ctx.createGain();
      osc1.type = 'sine';
      osc1.frequency.setValueAtTime(587.33, now);
      gain1.gain.setValueAtTime(safeVol * 0.25, now);
      gain1.gain.exponentialRampToValueAtTime(0.001, now + 0.25);
      osc1.connect(gain1);
      gain1.connect(ctx.destination);
      osc1.start(now);
      osc1.stop(now + 0.25);

      const osc2 = ctx.createOscillator();
      const gain2 = ctx.createGain();
      osc2.type = 'sine';
      osc2.frequency.setValueAtTime(880, now + 0.08);
      gain2.gain.setValueAtTime(safeVol * 0.35, now + 0.08);
      gain2.gain.exponentialRampToValueAtTime(0.001, now + 0.45);
      osc2.connect(gain2);
      gain2.connect(ctx.destination);
      osc2.start(now + 0.08);
      osc2.stop(now + 0.45);
    } else if (presetId === 'soft-glass') {
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = 'triangle';
      osc.frequency.setValueAtTime(440, now);
      osc.frequency.exponentialRampToValueAtTime(659.25, now + 0.15);
      gain.gain.setValueAtTime(safeVol * 0.4, now);
      gain.gain.exponentialRampToValueAtTime(0.001, now + 0.5);
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start(now);
      osc.stop(now + 0.5);
    } else if (presetId === 'scifi-pulse') {
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = 'sawtooth';
      osc.frequency.setValueAtTime(320, now);
      osc.frequency.exponentialRampToValueAtTime(1100, now + 0.2);
      gain.gain.setValueAtTime(safeVol * 0.2, now);
      gain.gain.exponentialRampToValueAtTime(0.001, now + 0.35);
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start(now);
      osc.stop(now + 0.35);
    } else {
      [523.25, 659.25, 783.99].forEach((freq, idx) => {
        const osc = ctx.createOscillator();
        const gain = ctx.createGain();
        osc.type = 'square';
        osc.frequency.setValueAtTime(freq, now + idx * 0.07);
        gain.gain.setValueAtTime(safeVol * 0.15, now + idx * 0.07);
        gain.gain.exponentialRampToValueAtTime(0.001, now + idx * 0.07 + 0.12);
        osc.connect(gain);
        gain.connect(ctx.destination);
        osc.start(now + idx * 0.07);
        osc.stop(now + idx * 0.07 + 0.12);
      });
    }

    // Close AudioContext after chime finishes so repeated chimes never exhaust Chromium's context cap
    window.setTimeout(() => {
      void ctx.close().catch(() => {});
    }, 700);
  } catch (e) {
    console.warn('Web Audio chime not available:', e);
  }
};

export const triggerConfiguredNotification = (
  eventType: 'taskCompleted' | 'taskFailed' | 'needsApproval' | 'milestoneSteps',
  title: string,
  detail: string
): void => {
  if (typeof window === 'undefined') return;
  let cfg: NotificationSettings = defaultNotifSettings;
  try {
    const raw = localStorage.getItem('seyal_notification_config');
    if (raw) cfg = { ...defaultNotifSettings, ...JSON.parse(raw) };
  } catch {
    // use defaults
  }

  if (!cfg[eventType]) return;
  if (cfg.doNotDisturb || isWithinQuietHours(cfg)) return;

  if (cfg.soundAlerts) {
    playChimePreset(cfg.soundPreset, (cfg.soundVolume ?? 80) / 100);
  }

  if (
    cfg.desktopNotifications &&
    'Notification' in window &&
    Notification.permission === 'granted'
  ) {
    try {
      new Notification(title, {
        body: detail,
        icon: '/app-logo.png',
      });
    } catch {
      // ignore
    }
  }
};
