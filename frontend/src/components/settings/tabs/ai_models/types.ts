export interface ModelProviderConfig {
  id: string;
  name: string;
  icon: string;
  badge: string;
  category: 'cloud' | 'local';
  apiKey: string;
  baseUrl?: string;
  selectedModel: string;
  models: { id: string; name: string; tag: string }[];
  enabled: boolean;
  status: 'connected' | 'not_configured' | 'offline';
  pingMs?: number;
}

export const DEFAULT_PROVIDERS: ModelProviderConfig[] = [
  {
    id: 'gemini',
    name: 'Google Gemini',
    icon: '🔵',
    badge: 'Primary Default',
    category: 'cloud',
    apiKey: '',
    selectedModel: 'gemini-2.5-flash',
    models: [
      { id: 'gemini-2.5-flash', name: 'Gemini 2.5 Flash', tag: 'Smart Reasoning & Vision' },
      { id: 'gemini-flash-lite-latest', name: 'Gemini Flash Lite', tag: 'Ultra Low Latency' },
      { id: 'gemini-2.5-pro', name: 'Gemini 2.5 Pro', tag: 'Deep Multi-Step Planning' },
    ],
    enabled: true,
    status: 'not_configured',
  },
  {
    id: 'anthropic',
    name: 'Anthropic Claude',
    icon: '🟣',
    badge: 'Computer Use Standard',
    category: 'cloud',
    apiKey: '',
    selectedModel: 'claude-3-5-sonnet-latest',
    models: [
      { id: 'claude-3-5-sonnet-latest', name: 'Claude 3.5 Sonnet', tag: 'Desktop Automation' },
      { id: 'claude-3-5-haiku-latest', name: 'Claude 3.5 Haiku', tag: 'Fast & Lightweight' },
    ],
    enabled: true,
    status: 'not_configured',
  },
  {
    id: 'openai',
    name: 'OpenAI',
    icon: '🟢',
    badge: 'Multimodal Vision',
    category: 'cloud',
    apiKey: '',
    selectedModel: 'gpt-4o',
    models: [
      { id: 'gpt-4o', name: 'GPT-4o (Omni)', tag: 'Vision & Reasoning' },
      { id: 'gpt-4o-mini', name: 'GPT-4o Mini', tag: 'High-Speed Efficient' },
    ],
    enabled: true,
    status: 'not_configured',
  },
  {
    id: 'ollama',
    name: 'Ollama (Local Offline AI)',
    icon: '🦙',
    badge: '100% Free & Private',
    category: 'local',
    apiKey: 'N/A (Local Engine)',
    baseUrl: 'http://localhost:11434',
    selectedModel: 'llama3',
    models: [
      { id: 'llama3', name: 'Llama 3', tag: 'Local General Assistant' },
      { id: 'qwen2.5-coder:latest', name: 'Qwen 2.5 Coder', tag: 'Local Coding Specialist' },
      { id: 'llava', name: 'LLaVA', tag: 'Local Vision Model' },
    ],
    enabled: true,
    status: 'offline',
  },
];
