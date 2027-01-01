import { apiClient } from './client';

export interface BrowserStatusResponse {
  playwright_available: boolean;
  chromium_installed: boolean;
  browser_running: boolean;
  channel: string;
  tabs_count: number;
  active_url: string;
  active_title: string;
  browser_permission: {
    mode: string;
    granted: boolean;
  };
}

export interface BrowserTabItem {
  index: number;
  title: string;
  url: string;
  active: boolean;
}

export interface BrowserScreenshotResponse {
  image_base64: string;
  mime: string;
  url: string;
  title: string;
  tabs_count: number;
}

export interface BrowserPageContentResponse {
  title: string;
  url: string;
  total_words: number;
  headings: string[];
  text_content: string;
  links_count: number;
}

export interface BrowserSummarizeResponse {
  title: string;
  url: string;
  summary: string;
  used_ai: boolean;
  model_used: string;
}

export interface ResearchSourceItem {
  title: string;
  url: string;
  snippet: string;
  excerpt?: string;
  query?: string;
}

export interface ResearchResultData {
  topic: string;
  title: string;
  report_markdown: string;
  sources_count: number;
  sources: ResearchSourceItem[];
  elapsed_seconds?: number;
}

export interface ResearchStatusResponse {
  task_id: string;
  status: 'running' | 'completed' | 'failed';
  topic: string;
  completed_at?: number | null;
  result?: ResearchResultData | null;
  error?: string | null;
}

export interface ResearchHistoryItem {
  task_id: string;
  topic: string;
  status: string;
  started_at?: number | null;
  completed_at?: number | null;
  sources_count: number;
  error?: string | null;
}

export const browserApi = {
  async getBrowserStatus(): Promise<BrowserStatusResponse> {
    const res = await apiClient.get('/browser/status', { timeout: 10000 });
    return res.data;
  },

  async navigateBrowser(url: string): Promise<{ title: string; url: string; status_code: number }> {
    const res = await apiClient.post('/browser/navigate', { url }, { timeout: 25000 });
    return res.data;
  },

  async searchBrowser(
    query: string,
    engine: 'duckduckgo' | 'google' | 'bing' = 'duckduckgo'
  ): Promise<{ title: string; url: string; status_code: number }> {
    const res = await apiClient.post('/browser/search', { query, engine }, { timeout: 25000 });
    return res.data;
  },

  async clickBrowser(target: string): Promise<{ success: boolean; target: string }> {
    const res = await apiClient.post('/browser/click', { target }, { timeout: 20000 });
    return res.data;
  },

  async typeBrowser(
    text: string,
    target?: string,
    pressEnter = false
  ): Promise<{ success: boolean; text_length: number }> {
    const res = await apiClient.post(
      '/browser/type',
      { text, target: target || null, press_enter: pressEnter },
      { timeout: 20000 }
    );
    return res.data;
  },

  async scrollBrowser(direction: 'up' | 'down', amount = 500): Promise<{ success: boolean }> {
    const res = await apiClient.post('/browser/scroll', { direction, amount }, { timeout: 15000 });
    return res.data;
  },

  async goBackBrowser(): Promise<{ success: boolean }> {
    const res = await apiClient.post('/browser/back', {}, { timeout: 15000 });
    return res.data;
  },

  async goForwardBrowser(): Promise<{ success: boolean }> {
    const res = await apiClient.post('/browser/forward', {}, { timeout: 15000 });
    return res.data;
  },

  async reloadBrowser(): Promise<{ success: boolean }> {
    const res = await apiClient.post('/browser/reload', {}, { timeout: 20000 });
    return res.data;
  },

  async closeBrowser(): Promise<{ status: string }> {
    const res = await apiClient.post('/browser/close', {}, { timeout: 15000 });
    return res.data;
  },

  async getBrowserScreenshot(fullPage = false): Promise<BrowserScreenshotResponse> {
    const res = await apiClient.get('/browser/screenshot', {
      params: { full_page: fullPage },
      timeout: 20000,
    });
    return res.data;
  },

  async readBrowserContent(maxWords = 600): Promise<BrowserPageContentResponse> {
    const res = await apiClient.get('/browser/content', {
      params: { max_words: maxWords },
      timeout: 20000,
    });
    return res.data;
  },

  async summarizeBrowserPage(question = ''): Promise<BrowserSummarizeResponse> {
    const res = await apiClient.post('/browser/summarize', { question }, { timeout: 35000 });
    return res.data;
  },

  async manageBrowserTabs(
    action: 'list' | 'new' | 'switch' | 'close',
    index?: number,
    url?: string
  ): Promise<{ tabs?: BrowserTabItem[]; index?: number; title?: string; url?: string; success?: boolean }> {
    const res = await apiClient.post('/browser/tabs', { action, index, url }, { timeout: 20000 });
    return res.data;
  },

  async executeResearchAsync(topic: string): Promise<{ task_id: string; status: string; topic: string }> {
    const res = await apiClient.post('/research/execute/async', { topic }, { timeout: 15000 });
    return res.data;
  },

  async getResearchStatus(taskId: string): Promise<ResearchStatusResponse> {
    const res = await apiClient.get(`/research/status/${encodeURIComponent(taskId)}`, {
      timeout: 10000,
    });
    return res.data;
  },

  async getResearchHistory(): Promise<ResearchHistoryItem[]> {
    const res = await apiClient.get('/research/history', { timeout: 10000 });
    return res.data;
  },

  async deleteResearchHistory(taskId: string): Promise<{ status: string }> {
    const res = await apiClient.delete(`/research/history/${encodeURIComponent(taskId)}`, {
      timeout: 10000,
    });
    return res.data;
  },
};
