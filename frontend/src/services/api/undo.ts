import { apiClient } from './client';

export interface UndoActionItem {
  id: string;
  action_type: string;
  label: string;
  timestamp: number;
  summary_path?: string;
}

export interface UndoHistoryResponse {
  actions: UndoActionItem[];
  count: number;
}

export interface UndoResultResponse {
  success: boolean;
  message: string;
  undone: UndoActionItem | null;
  remaining: number;
}

export const undoApi = {
  getHistory: (limit = 10) =>
    apiClient.get<UndoHistoryResponse>(`/api/undo/history?limit=${encodeURIComponent(limit)}`),
  undoLast: () => apiClient.post<UndoResultResponse>('/api/undo/last', {}),
  clearHistory: () => apiClient.post<{ cleared: number }>('/api/undo/clear', {}),
};
