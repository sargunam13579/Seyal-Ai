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

export interface ProactiveStatusResponse {
  daemon_running: boolean;
  poll_interval_sec: number;
  last_check_ts: number | null;
  unread_alerts_count: number;
  total_alerts_cached: number;
  pending_reminders_count: number;
  reminders_triggered: number;
  battery_alerts_sent: number;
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
};
