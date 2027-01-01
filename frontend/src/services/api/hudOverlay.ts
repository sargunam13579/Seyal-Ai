import { apiClient } from './client';

export interface HudNewsItem {
  headline: string;
  source: string;
  url: string;
  published: string;
}

export interface HudQuizQuestion {
  question: string;
  options: string[];
  answer: string;
  note?: string;
}

export interface HudContentFinding {
  severity?: 'ok' | 'info' | 'warn' | 'error';
  label: string;
  detail: string;
}

export interface HudOverlayPayload {
  id: string;
  version: number;
  kind: 'news' | 'video' | 'quiz' | 'content';
  title: string;
  timestamp: string;
  items?: HudNewsItem[];
  video_url?: string;
  youtube_id?: string | null;
  query?: string;
  questions?: HudQuizQuestion[];
  subtitle?: string;
  body?: string;
  findings?: HudContentFinding[];
}

export interface HudOverlayStateResponse {
  active: HudOverlayPayload | null;
  version: number;
  last_quiz_result?: { overlay_id: string; score: number; total: number } | null;
}

export const hudOverlayApi = {
  async getHudOverlay(): Promise<HudOverlayStateResponse> {
    const res = await apiClient.get('/hud/overlay', { timeout: 6000 });
    return res.data;
  },

  async dismissHudOverlay(overlayId?: string): Promise<HudOverlayStateResponse> {
    const res = await apiClient.post(
      '/hud/overlay/dismiss',
      { overlay_id: overlayId ?? null },
      { timeout: 6000 }
    );
    return res.data;
  },

  async showNewsOverlay(topic = 'top world news', maxItems = 6): Promise<HudOverlayStateResponse> {
    const res = await apiClient.post(
      '/hud/overlay/news',
      { topic, max_items: maxItems },
      { timeout: 12000 }
    );
    return res.data;
  },

  async showVideoOverlay(queryOrUrl: string, title = ''): Promise<HudOverlayStateResponse> {
    const res = await apiClient.post(
      '/hud/overlay/video',
      { query_or_url: queryOrUrl, title },
      { timeout: 12000 }
    );
    return res.data;
  },

  async showQuizOverlay(topic: string, numQuestions = 4): Promise<HudOverlayStateResponse> {
    const res = await apiClient.post(
      '/hud/overlay/quiz',
      { topic, num_questions: numQuestions },
      { timeout: 15000 }
    );
    return res.data;
  },

  async showContentOverlay(
    title: string,
    body: string,
    subtitle = '',
    findings: HudContentFinding[] = []
  ): Promise<HudOverlayStateResponse> {
    const res = await apiClient.post(
      '/hud/overlay/content',
      { title, body, subtitle, findings },
      { timeout: 8000 }
    );
    return res.data;
  },

  async submitHudQuizResult(
    overlayId: string,
    score: number,
    total: number
  ): Promise<{ success: boolean }> {
    const res = await apiClient.post(
      '/hud/overlay/quiz-submit',
      { overlay_id: overlayId, score, total },
      { timeout: 6000 }
    );
    return res.data;
  },
};
