import { apiClient } from './client';

export interface AndroidDeviceItem {
  serial: string;
  state: string;
  model: string;
  product: string;
  device: string;
  transport_id: string;
  is_wifi: boolean;
}

export interface AndroidStatusResponse {
  adb_installed: boolean;
  adb_path: string | null;
  adb_version: string;
  devices: AndroidDeviceItem[];
  online_count: number;
  pull_dir: string;
  device_permission: {
    mode: string;
    granted: boolean;
  };
}

export interface AndroidTelemetryResponse {
  serial: string;
  model: string;
  android_version: string;
  battery: {
    level: number | null;
    status: string;
    plugged: string;
    temperature_c: number | null;
    is_charging: boolean;
  };
  screen_width: number;
  screen_height: number;
  foreground_app: string;
}

export interface AndroidScreenshotResponse {
  serial: string;
  mime: string;
  image_base64: string;
  width: number;
  height: number;
  original_width: number;
  original_height: number;
}

export const androidApi = {
  async getAndroidStatus(): Promise<AndroidStatusResponse> {
    const res = await apiClient.get('/android/status', { timeout: 12000 });
    return res.data;
  },

  async connectAndroidWifi(host: string, port = 5555): Promise<{ success: boolean; target: string; message: string }> {
    const res = await apiClient.post('/android/connect', { host, port }, { timeout: 15000 });
    return res.data;
  },

  async disconnectAndroid(target?: string): Promise<{ success: boolean; message: string }> {
    const res = await apiClient.post('/android/disconnect', { target: target || null }, { timeout: 10000 });
    return res.data;
  },

  async enableAndroidTcpip(serial?: string, port = 5555): Promise<{ success: boolean; phone_ip: string; message: string }> {
    const res = await apiClient.post('/android/tcpip', { serial: serial || null, port }, { timeout: 15000 });
    return res.data;
  },

  async getAndroidTelemetry(serial?: string): Promise<AndroidTelemetryResponse> {
    const res = await apiClient.get('/android/telemetry', { params: { serial }, timeout: 15000 });
    return res.data;
  },

  async getAndroidScreenshot(serial?: string): Promise<AndroidScreenshotResponse> {
    const res = await apiClient.get('/android/screenshot', { params: { serial }, timeout: 20000 });
    return res.data;
  },

  async tapAndroid(x: number, y: number, serial?: string): Promise<{ success: boolean }> {
    const res = await apiClient.post('/android/tap', { x, y, serial: serial || null }, { timeout: 10000 });
    return res.data;
  },

  async sendAndroidKey(key: string, serial?: string): Promise<{ success: boolean }> {
    const res = await apiClient.post('/android/key', { key, serial: serial || null }, { timeout: 10000 });
    return res.data;
  },

  async sendAndroidText(text: string, pressEnter = false, serial?: string): Promise<{ success: boolean }> {
    const res = await apiClient.post(
      '/android/text',
      { text, press_enter: pressEnter, serial: serial || null },
      { timeout: 12000 }
    );
    return res.data;
  },

  async launchAndroidApp(app: string, serial?: string): Promise<{ success: boolean; package: string }> {
    const res = await apiClient.post('/android/app/launch', { app, serial: serial || null }, { timeout: 12000 });
    return res.data;
  },

  async openAndroidUrl(url: string, serial?: string): Promise<{ success: boolean; url: string }> {
    const res = await apiClient.post('/android/open-url', { url, serial: serial || null }, { timeout: 12000 });
    return res.data;
  },

  async pushAndroidFile(localPath: string, serial?: string): Promise<{ success: boolean; filename: string }> {
    const res = await apiClient.post(
      '/android/push',
      { local_path: localPath, remote_dir: '/sdcard/Download/', serial: serial || null },
      { timeout: 30000 }
    );
    return res.data;
  },
};
