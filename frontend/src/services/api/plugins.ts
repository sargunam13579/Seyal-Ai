import { apiClient } from './client';

export interface PluginInfo {
  id: string;
  name: string;
  description: string;
  version: string;
  category: string;
  source: 'builtin' | 'user';
  path: string;
  enabled: boolean;
  loaded: boolean;
  tools: string[];
  keywords: string[];
  error: string | null;
}

export interface PluginReloadResponse {
  loaded_plugins: number;
  total_plugins: number;
  registered_tools: string[];
  plugins: PluginInfo[];
}

export const pluginsApi = {
  async listPlugins(): Promise<{ plugins: PluginInfo[]; count: number; loaded_count: number }> {
    const res = await apiClient.get('/plugins', { timeout: 8000 });
    return res.data;
  },

  async reloadPlugins(): Promise<PluginReloadResponse> {
    const res = await apiClient.post('/plugins/reload', {}, { timeout: 10000 });
    return res.data;
  },

  async togglePlugin(pluginId: string, enabled: boolean): Promise<PluginReloadResponse> {
    const res = await apiClient.post(
      `/plugins/${encodeURIComponent(pluginId)}/toggle`,
      { enabled },
      { timeout: 10000 }
    );
    return res.data;
  },

  async createPlugin(pluginId: string, code: string, overwrite = false): Promise<{ plugin: PluginInfo | null; reload: PluginReloadResponse }> {
    const res = await apiClient.post(
      '/plugins/create',
      { plugin_id: pluginId, code, overwrite },
      { timeout: 10000 }
    );
    return res.data;
  },

  async deletePlugin(pluginId: string): Promise<PluginReloadResponse> {
    const res = await apiClient.delete(`/plugins/${encodeURIComponent(pluginId)}`, { timeout: 10000 });
    return res.data;
  },
};
