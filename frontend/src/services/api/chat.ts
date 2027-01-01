import { apiClient, API_BASE } from './client';
import { getAccessTokenSafe } from '../supabase';
import type { ChatResponse } from '../../types';

export const chatApi = {
  // Chat & Conversation
  async sendMessage(
    message: string,
    conversationId?: string,
    files: File[] = []
  ): Promise<ChatResponse> {
    const formData = new FormData();

    formData.append('message', message);

    if (conversationId) {
      formData.append(
        'conversation_id',
        conversationId
      );
    }

    for (const file of files) {
      formData.append('files', file);
    }

    const { data } = await apiClient.post<ChatResponse>(
      '/chat',
      formData,
      {
        headers: {
          'Content-Type': 'multipart/form-data',
        },
      }
    );

    return data;
  },

  async sendMessageStream(
    message: string,
    conversationId?: string,
    files: File[] = [],
    onChunk?: (chunk: string) => void,
    onStart?: (convId: string) => void,
    onDone?: (convId: string, fullText: string) => void,
    signal?: AbortSignal,
  ): Promise<string> {
    const formData = new FormData();
    formData.append('message', message);
    if (conversationId) {
      formData.append('conversation_id', conversationId);
    }
    for (const file of files) {
      formData.append('files', file);
    }

    const accessToken = await getAccessTokenSafe();
    const headers: Record<string, string> = {};
    if (accessToken) {
      headers['Authorization'] = `Bearer ${accessToken}`;
    }

    const response = await fetch(`${API_BASE}/chat/stream`, {
      method: 'POST',
      headers,
      body: formData,
      signal,
    });

    if (!response.ok) {
      let detail = `Server returned HTTP ${response.status}`;
      try {
        const errBody = await response.json();
        detail = errBody?.detail || errBody?.message || detail;
      } catch {
        // ignore non-JSON error body
      }
      throw new Error(detail);
    }

    const reader = response.body?.getReader();
    if (!reader) {
      throw new Error('No readable stream available in response.');
    }

    const decoder = new TextDecoder('utf-8');
    let buffer = '';
    let fullText = '';
    let finalConvId = conversationId || '';

    while (true) {
      const { done, value } = await reader.read();
      if (done) break;

      buffer += decoder.decode(value, { stream: true });
      const lines = buffer.split('\n\n');
      buffer = lines.pop() || '';

      for (const line of lines) {
        const trimmed = line.trim();
        if (!trimmed.startsWith('data:')) continue;
        try {
          const jsonStr = trimmed.slice(5).trim();
          if (!jsonStr) continue;
          const parsed = JSON.parse(jsonStr);
          if (parsed.type === 'start') {
            finalConvId = parsed.conversation_id;
            if (onStart) onStart(parsed.conversation_id);
          } else if (parsed.type === 'chunk' && parsed.text) {
            fullText += parsed.text;
            if (onChunk) onChunk(parsed.text);
          } else if (parsed.type === 'done') {
            if (parsed.conversation_id) finalConvId = parsed.conversation_id;
            if (onDone) onDone(finalConvId, fullText);
          }
        } catch (err) {
          console.debug('Failed to parse SSE line:', line, err);
        }
      }
    }

    return fullText;
  },

  async resetChat(conversationId?: string): Promise<{ message: string }> {
    const { data } = await apiClient.post<{ message: string }>('/chat/reset', null, {
      params: conversationId ? { conversation_id: conversationId } : undefined,
    });
    return data;
  },
};
