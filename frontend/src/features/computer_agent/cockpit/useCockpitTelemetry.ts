import { useEffect, useRef, useState } from 'react';
import { api } from '../../../services/api';

export interface CockpitWindowItem {
  title: string;
  process_name?: string;
  hwnd?: number;
}

export interface CockpitReminderItem {
  id: string;
  title: string;
  target_time?: string;
  notes?: string;
}

export interface CockpitTelemetryState {
  cpuPercent: number;
  ramPercent: number;
  diskPercent: number;
  batteryPercent: number;
  batteryPlugged: boolean;
  netKbps: number;
  netHistory: number[];
  openWindows: CockpitWindowItem[];
  pendingReminders: CockpitReminderItem[];
  daemonRunning: boolean;
  unreadAlertsCount: number;
  isLive: boolean;
}

const DEFAULT_TELEMETRY: CockpitTelemetryState = {
  cpuPercent: 0,
  ramPercent: 0,
  diskPercent: 0,
  batteryPercent: 100,
  batteryPlugged: true,
  netKbps: 0,
  netHistory: Array(24).fill(0),
  openWindows: [],
  pendingReminders: [],
  daemonRunning: false,
  unreadAlertsCount: 0,
  isLive: false,
};

function sanitizeWindowTitle(raw: string): string {
  return raw.replace(/\s+/g, ' ').trim();
}

function dedupeWindows(rawList: unknown): CockpitWindowItem[] {
  if (!Array.isArray(rawList)) return [];
  const seen = new Set<string>();
  const out: CockpitWindowItem[] = [];
  for (const item of rawList) {
    if (!item || typeof item !== 'object') continue;
    const obj = item as Record<string, unknown>;
    const title = sanitizeWindowTitle(String(obj.title || obj.app_name || ''));
    if (!title || title.length < 2) continue;
    const key = title.toLowerCase();
    if (seen.has(key)) continue;
    seen.add(key);
    out.push({
      title,
      process_name: typeof obj.process_name === 'string' ? obj.process_name : undefined,
      hwnd: typeof obj.hwnd === 'number' ? obj.hwnd : undefined,
    });
    if (out.length >= 6) break;
  }
  return out;
}

export function useCockpitTelemetry(): CockpitTelemetryState {
  const [state, setState] = useState<CockpitTelemetryState>(DEFAULT_TELEMETRY);
  const mountedRef = useRef<boolean>(true);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  // High-frequency live hardware & open windows polling (3s)
  useEffect(() => {
    if (typeof api.getLiveTelemetry !== 'function') return;

    let inFlight = false;
    const pollLive = async () => {
      if (!mountedRef.current || inFlight) return;
      inFlight = true;
      try {
        const data = await api.getLiveTelemetry();
        if (!mountedRef.current || !data || typeof data !== 'object') return;
        const sys = (data.system_info || {}) as Record<string, Record<string, unknown>>;
        const cpu = Number(sys.cpu?.current_percent ?? 0);
        const ram = Number(sys.ram?.used_percent ?? 0);
        const disk = Number(sys.disk?.used_percent ?? 0);
        const battPct = sys.battery ? Number(sys.battery.percent ?? 100) : 100;
        const battPlugged = sys.battery ? Boolean(sys.battery.power_plugged ?? true) : true;
        const netKbps = Math.max(0, Number(sys.network?.kbps ?? 0));
        const openWindows = dedupeWindows(data.open_windows);

        setState((prev) => ({
          ...prev,
          cpuPercent: Number.isFinite(cpu) ? Math.min(100, Math.max(0, Math.round(cpu))) : prev.cpuPercent,
          ramPercent: Number.isFinite(ram) ? Math.min(100, Math.max(0, Math.round(ram))) : prev.ramPercent,
          diskPercent: Number.isFinite(disk) ? Math.min(100, Math.max(0, Math.round(disk))) : prev.diskPercent,
          batteryPercent: Number.isFinite(battPct) ? Math.min(100, Math.max(0, Math.round(battPct))) : prev.batteryPercent,
          batteryPlugged: battPlugged,
          netKbps: Number.isFinite(netKbps) ? Number(netKbps.toFixed(1)) : 0,
          netHistory: [...prev.netHistory.slice(1), Number.isFinite(netKbps) ? netKbps : 0],
          openWindows,
          isLive: true,
        }));
      } catch {
        if (mountedRef.current) {
          setState((prev) => ({ ...prev, isLive: false }));
        }
      } finally {
        inFlight = false;
      }
    };

    void pollLive();
    const timer = window.setInterval(() => void pollLive(), 3000);
    return () => window.clearInterval(timer);
  }, []);

  // Proactive daemon & reminders polling (12s)
  useEffect(() => {
    const hasProactive = typeof api.getProactiveStatus === 'function';
    const hasHub = typeof api.getUserHub === 'function';
    if (!hasProactive && !hasHub) return;

    let inFlight = false;
    const pollTasks = async () => {
      if (!mountedRef.current || inFlight) return;
      inFlight = true;
      try {
        const [proRes, hubRes] = await Promise.allSettled([
          hasProactive ? api.getProactiveStatus() : Promise.resolve(null),
          hasHub ? api.getUserHub() : Promise.resolve(null),
        ]);

        if (!mountedRef.current) return;
        setState((prev) => {
          let daemonRunning = prev.daemonRunning;
          let unreadAlertsCount = prev.unreadAlertsCount;
          let pendingReminders = prev.pendingReminders;

          if (proRes.status === 'fulfilled' && proRes.value) {
            daemonRunning = Boolean(proRes.value.daemon_running);
            unreadAlertsCount = Number(proRes.value.unread_alerts_count ?? 0);
          }

          if (hubRes.status === 'fulfilled' && hubRes.value && typeof hubRes.value === 'object') {
            const hubObj = hubRes.value as { one_time_reminders?: unknown };
            const rawRems = Array.isArray(hubObj.one_time_reminders)
              ? hubObj.one_time_reminders
              : [];
            pendingReminders = rawRems
              .filter((r): r is Record<string, unknown> => Boolean(r && typeof r === 'object' && r.title))
              .slice(0, 5)
              .map((r, i) => ({
                id: String(r.id || `rem-${i}`),
                title: String(r.title),
                target_time: typeof r.target_time === 'string' ? r.target_time : undefined,
                notes: typeof r.notes === 'string' ? r.notes : undefined,
              }));
          }

          return {
            ...prev,
            daemonRunning,
            unreadAlertsCount,
            pendingReminders,
          };
        });
      } finally {
        inFlight = false;
      }
    };

    void pollTasks();
    const timer = window.setInterval(() => void pollTasks(), 12000);
    return () => window.clearInterval(timer);
  }, []);

  return state;
}
