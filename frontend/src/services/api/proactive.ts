import { apiClient } from './client';

export interface ProactiveAlertItem {
  id: string;
  title: string;
  message: string;
  category: string;
  priority: string;
  created_at: number;
  acked: boolean;
  metadata?: Record<string, unknown>;
}

export interface ProactiveCheckinConfig {
  smart_checkins_enabled: boolean;
  silence_threshold_min: number;
  cooldown_min: number;
  quiet_hours_start: number;
  quiet_hours_end: number;
  snooze_until_ts: number | null;
  is_snoozed: boolean;
  in_quiet_hours: boolean;
}

export interface ProactiveStatusResponse {
  daemon_running: boolean;
  poll_interval_sec: number;
  last_check_ts: number | null;
  unread_alerts_count: number;
  total_alerts_cached: number;
  pending_reminders_count: number;
  reminders_triggered: number;
  battery_alerts_sent: number;
  ram_alerts_sent?: number;
  smart_checkins_enabled?: boolean;
  checkins_sent?: number;
  last_checkin_ts?: number | null;
  silence_minutes?: number;
  snooze_until_ts?: number | null;
  in_quiet_hours?: boolean;
  config?: ProactiveCheckinConfig;
}

export const proactiveApi = {
  async getProactiveStatus(): Promise<ProactiveStatusResponse> {
    const res = await apiClient.get('/proactive/status', { timeout: 8000 });
    return res.data;
  },

  async getProactiveAlerts(includeAcked = false): Promise<{ alerts: ProactiveAlertItem[]; count: number }> {
    const res = await apiClient.get('/proactive/alerts', {
      params: { include_acked: includeAcked },
      timeout: 8000,
    });
    return res.data;
  },

  async ackProactiveAlerts(alertIds?: string[]): Promise<{ acked_count: number; remaining: number }> {
    const res = await apiClient.post(
      '/proactive/alerts/ack',
      { alert_ids: alertIds ?? null },
      { timeout: 8000 }
    );
    return res.data;
  },

  async triggerProactiveCheckNow(): Promise<{ checked_at: number; new_alerts_count: number; new_alerts: ProactiveAlertItem[] }> {
    const res = await apiClient.post('/proactive/check-now', {}, { timeout: 10000 });
    return res.data;
  },

  async getProactiveConfig(): Promise<ProactiveCheckinConfig> {
    const res = await apiClient.get('/proactive/config', { timeout: 8000 });
    return res.data;
  },

  async updateProactiveConfig(
    updates: Partial<Pick<
      ProactiveCheckinConfig,
      'smart_checkins_enabled' | 'silence_threshold_min' | 'cooldown_min' | 'quiet_hours_start' | 'quiet_hours_end'
    >> & { clear_snooze?: boolean }
  ): Promise<ProactiveCheckinConfig> {
    const res = await apiClient.post('/proactive/config', updates, { timeout: 8000 });
    return res.data;
  },

  async snoozeProactiveCheckins(minutes = 60): Promise<ProactiveCheckinConfig> {
    const res = await apiClient.post('/proactive/snooze', { minutes }, { timeout: 8000 });
    return res.data;
  },

  async triggerSmartCheckinNow(): Promise<{ alert: ProactiveAlertItem | null; checked_at: number; status: ProactiveStatusResponse }> {
    const res = await apiClient.post('/proactive/checkin-now', {}, { timeout: 10000 });
    return res.data;
  },

  async recordProactiveActivity(source = 'frontend'): Promise<{ last_user_activity_ts: number }> {
    const res = await apiClient.post('/proactive/activity', { source }, { timeout: 5000 });
    return res.data;
  },
};
