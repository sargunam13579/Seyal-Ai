import React, { useState } from 'react';
import type { ChatFeatureMessage } from './types';

export const ChatFeature: React.FC = () => {
  const [messages, setMessages] = useState<ChatFeatureMessage[]>([]);
  const [draft, setDraft] = useState('');
  const [isLoading, setIsLoading] = useState(false);

  const handleSend = async (text: string) => {
    const trimmed = text.trim();
    if (!trimmed || isLoading) return;

    const userMsg: ChatFeatureMessage = {
      id: `user_${Date.now()}`,
      role: 'user',
      content: trimmed,
      createdAt: new Date().toISOString(),
    };
    setMessages((prev) => [...prev, userMsg]);
    setDraft('');
    setIsLoading(true);

    try {
      const resp = await fetch('/api/chat', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ message: trimmed }),
      });
      const data = (await resp.json()) as { response?: string; content?: string };
      const reply: ChatFeatureMessage = {
        id: `ast_${Date.now()}`,
        role: 'assistant',
        content: data.response ?? data.content ?? 'No response received.',
        createdAt: new Date().toISOString(),
      };
      setMessages((prev) => [...prev, reply]);
    } catch {
      setMessages((prev) => [
        ...prev,
        {
          id: `err_${Date.now()}`,
          role: 'assistant',
          content: 'Unable to reach Seyal AI backend.',
          createdAt: new Date().toISOString(),
        },
      ]);
    } finally {
      setIsLoading(false);
    }
  };

  return (
    <div className="chat-feature min-h-screen bg-background text-foreground p-4 space-y-4">
      <div className="flex items-center justify-between border-b border-card-border pb-3">
        <h2 className="font-serif text-xl">Seyal AI Chat</h2>
        <span className="text-xs opacity-70">{isLoading ? 'Thinking...' : 'Ready'}</span>
      </div>

      <div className="h-96 overflow-y-auto space-y-2 border border-card-border rounded-lg p-3">
        {messages.map((msg) => (
          <div
            key={msg.id}
            className={`rounded-lg p-2 ${msg.role === 'assistant' ? 'bg-card' : 'bg-primary/10'}`}
          >
            <p className="text-sm">{msg.content}</p>
          </div>
        ))}
      </div>

      <div className="flex gap-2">
        <input
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter') {
              void handleSend(draft);
            }
          }}
          placeholder="Type a message..."
          className="flex-1 rounded-lg border border-card-border bg-card px-3 py-2 text-sm"
        />
        <button
          type="button"
          onClick={() => void handleSend(draft)}
          disabled={isLoading}
          className="btn-accent px-4 py-2 rounded-lg"
        >
          Send
        </button>
      </div>
    </div>
  );
};
