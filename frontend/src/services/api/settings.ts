import { apiClient } from './client';

export interface BackendProviderStatus {
  id: string;
  configured: boolean;
  registered: boolean;
  status: 'connected' | 'not_configured' | 'offline';
  maskedKey: string;
  selectedModel: string;
  baseUrl?: string | null;
}

export interface BackendModelSettingsResponse {
  activePrimaryProvider: string;
  activePrimaryModel: string;
  temperature: number;
  maxTokens: number;
  reasoningEffort: 'low' | 'medium' | 'high';
  providers: BackendProviderStatus[];
}

export interface BackendSecuritySettingsResponse {
  pinLockEnabled: boolean;
  biometricsEnabled: boolean;
  autoLockMinutes: number;
  localVaultEncrypted: boolean;
  clearClipboardOnLock: boolean;
  antiBruteForceLockout: boolean;
  maxFailedAttempts: number;
  pinConfigured: boolean;
  locked: boolean;
  failedAttempts: number;
  recoveryKeyMasked: string;
}

export interface BackendGeneralSettingsResponse {
  launchOnStartup: boolean;
  startMinimized?: boolean;
  minimizeToTray: boolean;
  minimizeToTrayOnClose?: boolean;
  alwaysOnTop: boolean;
  hardwareAcceleration?: boolean;
  theme: 'cyber-dark' | 'oled-black' | 'deep-slate';
  accentColor?: 'cyan' | 'emerald' | 'violet' | 'amber';
  uiDensity?: 'compact' | 'standard' | 'spacious';
  language: string;
  timeFormat?: '12h' | '24h';
  responseVerbosity?: 'concise' | 'balanced' | 'detailed';
  showThinkingSteps?: boolean;
  soundChimeOnComplete?: boolean;
  updateChannel: 'stable' | 'beta';
  autoDownloadUpdates: boolean;
  shortcuts?: Record<string, any>[];
  appVersion: string;
  environment: string;
  dataDir: string;
  processMemoryMb?: number;
  dbSizeMb?: number;
}

export const settingsApi = {
  // AI Models
  async getModelSettings(): Promise<BackendModelSettingsResponse> {
    const { data } = await apiClient.get<BackendModelSettingsResponse>('/settings/models');
    return data;
  },

  async updateModelSettings(payload: {
    activePrimaryProvider?: string;
    activePrimaryModel?: string;
    temperature?: number;
    maxTokens?: number;
    reasoningEffort?: 'low' | 'medium' | 'high';
    providerId?: string;
    apiKey?: string;
    selectedModel?: string;
    baseUrl?: string;
  }): Promise<BackendModelSettingsResponse> {
    const { data } = await apiClient.put<BackendModelSettingsResponse>('/settings/models', payload);
    return data;
  },

  async testModelProvider(providerId: string): Promise<{
    provider: string;
    ok: boolean;
    status: 'connected' | 'not_configured' | 'offline';
    pingMs: number | null;
    detail: string;
  }> {
    const { data } = await apiClient.post(`/settings/models/${providerId}/test`);
    return data;
  },

  // Security & Local Vault Lock
  async getSecuritySettings(): Promise<BackendSecuritySettingsResponse> {
    const { data } = await apiClient.get<BackendSecuritySettingsResponse>('/settings/security');
    return data;
  },

  async updateSecuritySettings(payload: {
    pinLockEnabled?: boolean;
    biometricsEnabled?: boolean;
    autoLockMinutes?: number;
    localVaultEncrypted?: boolean;
    clearClipboardOnLock?: boolean;
    antiBruteForceLockout?: boolean;
    maxFailedAttempts?: number;
  }): Promise<BackendSecuritySettingsResponse> {
    const { data } = await apiClient.put<BackendSecuritySettingsResponse>('/settings/security', payload);
    return data;
  },

  async setSecurityPin(pin: string): Promise<{
    success: boolean;
    pinConfigured: boolean;
    pinLockEnabled: boolean;
  }> {
    const { data } = await apiClient.post('/settings/security/pin', { pin });
    return data;
  },

  async revealRecoveryKey(): Promise<{ recoveryKey: string }> {
    const { data } = await apiClient.get<{ recoveryKey: string }>('/settings/security/recovery-key');
    return data;
  },

  async lockApp(): Promise<{ locked: boolean; clipboardCleared: boolean }> {
    const { data } = await apiClient.post('/settings/security/lock');
    return data;
  },

  async unlockApp(payload: { pin?: string; recoveryKey?: string }): Promise<{
    locked: boolean;
    verified: boolean;
  }> {
    const { data } = await apiClient.post('/settings/security/unlock', payload);
    return data;
  },

  // General Desktop Settings
  async getGeneralSettings(): Promise<BackendGeneralSettingsResponse> {
    const { data } = await apiClient.get<BackendGeneralSettingsResponse>('/settings/general');
    return data;
  },

  async updateGeneralSettings(payload: Partial<BackendGeneralSettingsResponse>): Promise<BackendGeneralSettingsResponse> {
    const { data } = await apiClient.put<BackendGeneralSettingsResponse>('/settings/general', payload);
    return data;
  },

  // Computer Awareness & Control Tuning
  async getComputerControlSettings(): Promise<{
    cursorGlideSpeed: 'natural' | 'smooth' | 'instant';
    keystrokeDelayMs: number;
    autoPauseOnUserMouseMove: boolean;
    maskSensitiveInputFields: boolean;
    somGroundingTags: boolean;
    autoUpdateAwareness: boolean;
    blacklistedApps: string[];
  }> {
    const { data } = await apiClient.get('/settings/computer-control');
    return data;
  },

  async updateComputerControlSettings(payload: {
    cursorGlideSpeed?: 'natural' | 'smooth' | 'instant';
    keystrokeDelayMs?: number;
    autoPauseOnUserMouseMove?: boolean;
    maskSensitiveInputFields?: boolean;
    somGroundingTags?: boolean;
    autoUpdateAwareness?: boolean;
    blacklistedApps?: string[];
  }): Promise<any> {
    const { data } = await apiClient.put('/settings/computer-control', payload);
    return data;
  },

  // Notifications Preferences & Persistent History
  async getNotificationSettings(): Promise<Record<string, any>> {
    const { data } = await apiClient.get('/settings/notifications');
    return data;
  },

  async updateNotificationSettings(payload: Record<string, any>): Promise<Record<string, any>> {
    const { data } = await apiClient.put('/settings/notifications', payload);
    return data;
  },

  async getNotificationHistory(limit = 50): Promise<{ items: any[] }> {
    const { data } = await apiClient.get('/notifications/history', { params: { limit } });
    return data;
  },

  async clearNotificationHistory(): Promise<{ success: boolean; message: string }> {
    const { data } = await apiClient.delete('/notifications/history');
    return data;
  },

  async broadcastNotification(payload: {
    title: string;
    detail: string;
    status?: 'success' | 'warning' | 'error' | 'info';
    webhook_url?: string | null;
  }): Promise<any> {
    const { data } = await apiClient.post('/notifications/broadcast', payload);
    return data;
  },

  // Storage Retention & Quota Policy
  async getStoragePolicy(): Promise<{
    retentionDays: number;
    autoCleanEnabled: boolean;
    maxCacheLimitMb: number;
    compressVectorDb: boolean;
  }> {
    const { data } = await apiClient.get('/settings/storage-policy');
    return data;
  },

  async updateStoragePolicy(payload: {
    retentionDays?: number;
    autoCleanEnabled?: boolean;
    maxCacheLimitMb?: number;
    compressVectorDb?: boolean;
  }): Promise<{
    retentionDays: number;
    autoCleanEnabled: boolean;
    maxCacheLimitMb: number;
    compressVectorDb: boolean;
    prunedFiles?: number;
  }> {
    const { data } = await apiClient.put('/settings/storage-policy', payload);
    return data;
  },

  // Data Controls & Privacy
  async getDataControlsSettings(): Promise<{
    strictLocalOnly: boolean;
    anonymousDiagnostics: boolean;
    ephemeralIncognitoMode: boolean;
    cloudProfileSync: boolean;
  }> {
    const { data } = await apiClient.get('/settings/data-controls');
    return data;
  },

  async updateDataControlsSettings(payload: {
    strictLocalOnly?: boolean;
    anonymousDiagnostics?: boolean;
    ephemeralIncognitoMode?: boolean;
    cloudProfileSync?: boolean;
  }): Promise<{
    strictLocalOnly: boolean;
    anonymousDiagnostics: boolean;
    ephemeralIncognitoMode: boolean;
    cloudProfileSync: boolean;
  }> {
    const { data } = await apiClient.put('/settings/data-controls', payload);
    return data;
  },

  // Paired Devices / Active Sessions
  async listPairedDevices(): Promise<{
    count: number;
    devices: Array<{
      device_id: string;
      device_name: string;
      device_type: string;
      paired_at: number;
      last_seen_at: number;
      is_active: boolean;
    }>;
  }> {
    const { data } = await apiClient.get('/pairing/devices');
    return data;
  },

  async revokePairedDevice(deviceId: string): Promise<{ success: boolean; device_id: string }> {
    const { data } = await apiClient.delete(`/pairing/devices/${encodeURIComponent(deviceId)}`);
    return data;
  },
};
