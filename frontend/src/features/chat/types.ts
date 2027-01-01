export interface ChatToolCall {
  id: string;
  name: string;
  args: Record<string, unknown>;
  status: 'pending' | 'completed' | 'error';
  output?: unknown;
}

export interface ChatFeatureMessage {
  id: string;
  role: 'user' | 'assistant';
  content: string;
  toolCalls?: ChatToolCall[];
  createdAt: string;
}
