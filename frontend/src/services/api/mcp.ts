import { apiClient } from './client';

export const mcpApi = {
  // Model Context Protocol (MCP) Endpoints
  async getMcpServers(): Promise<any[]> {
    const { data } = await apiClient.get('/mcp/servers');
    return Array.isArray(data?.servers) ? data.servers : [];
  },

  async toggleMcpServer(serverId: string, enabled: boolean): Promise<any> {
    const { data } = await apiClient.post(
      `/mcp/servers/${encodeURIComponent(serverId)}/toggle`,
      { enabled }
    );
    return data?.server;
  },

  async pingMcpServer(serverId: string): Promise<{
    success: boolean;
    ping_ms: number;
    status?: string;
    tools?: string[];
    error?: string | null;
    server?: any;
  }> {
    const { data } = await apiClient.post(`/mcp/servers/${encodeURIComponent(serverId)}/ping`);
    return data;
  },

  async saveMcpServer(config: any): Promise<any> {
    const { data } = await apiClient.post('/mcp/servers', config);
    return data?.server;
  },

  async deleteMcpServer(serverId: string): Promise<{ success: boolean; server_id: string }> {
    const { data } = await apiClient.delete(`/mcp/servers/${encodeURIComponent(serverId)}`);
    return data;
  },

  async resetMcpServers(): Promise<any[]> {
    const { data } = await apiClient.post('/mcp/servers/reset');
    return Array.isArray(data?.servers) ? data.servers : [];
  },
};
