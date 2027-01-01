import { apiClient } from './client';

export interface RemoteClientInfo {
  ip: string;
  user_agent: string;
  last_seen: string;
}

export interface RemoteCommandEntry {
  command: string;
  reply: string;
  success: boolean;
  elapsed_ms: number;
  time: string;
}

export interface PhoneRemoteStatusResponse {
  running: boolean;
  lan_ip: string;
  port: number;
  url: string;
  auth_url: string;
  pin: string;
  qr_data_uri: string;
  connected_count: number;
  connected_clients: RemoteClientInfo[];
  recent_commands: RemoteCommandEntry[];
  started_at: number | null;
}

export const remoteApi = {
  async getRemoteStatus(): Promise<PhoneRemoteStatusResponse> {
    const res = await apiClient.get('/remote/status', { timeout: 8000 });
    return res.data;
  },

  async startRemoteServer(port?: number): Promise<PhoneRemoteStatusResponse> {
    const res = await apiClient.post('/remote/start', port ? { port } : {}, { timeout: 15000 });
    return res.data;
  },

  async stopRemoteServer(): Promise<PhoneRemoteStatusResponse> {
    const res = await apiClient.post('/remote/stop', {}, { timeout: 10000 });
    return res.data;
  },

  async rotateRemoteKey(): Promise<PhoneRemoteStatusResponse> {
    const res = await apiClient.post('/remote/rotate-key', {}, { timeout: 8000 });
    return res.data;
  },
};
