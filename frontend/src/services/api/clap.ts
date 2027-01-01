import { apiClient } from './client';

export interface ClapDaemonStatus {
  running: boolean;
  enabled: boolean;
  auto_start_disabled: boolean;
  sensitivity: 'low' | 'medium' | 'high';
  required_claps: number;
  cooldown_sec: number;
  action: 'focus_window' | 'wake_alert_only';
  trigger_count: number;
  last_trigger_ts: number | null;
  last_error: string | null;
  sample_rate: number;
}

export const clapApi = {
  async getStatus(): Promise<ClapDaemonStatus> {
    const res = await apiClient.get('/clap/status', { timeout: 8000 });
    return res.data;
  },

  async start(): Promise<ClapDaemonStatus> {
    const res = await apiClient.post('/clap/start', {}, { timeout: 8000 });
    return res.data;
  },

  async stop(): Promise<ClapDaemonStatus> {
    const res = await apiClient.post('/clap/stop', {}, { timeout: 8000 });
    return res.data;
  },

  async updateConfig(updates: {
    sensitivity?: 'low' | 'medium' | 'high';
    required_claps?: number;
    cooldown_sec?: number;
    action?: 'focus_window' | 'wake_alert_only';
  }): Promise<ClapDaemonStatus> {
    const res = await apiClient.post('/clap/config', updates, { timeout: 8000 });
    return res.data;
  },

  async testTrigger(): Promise<{ triggered: boolean; status: ClapDaemonStatus }> {
    const res = await apiClient.post('/clap/test', {}, { timeout: 8000 });
    return res.data;
  },
};
