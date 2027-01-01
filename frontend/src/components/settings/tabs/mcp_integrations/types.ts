export interface McpServerConfig {
  id: string;
  name: string;
  description: string;
  icon: string;
  command: string;
  transport: 'stdio' | 'sse';
  env?: Record<string, string>;
  envVars?: Record<string, string>;
  enabled: boolean;
  status: 'connected' | 'disconnected' | 'disabled' | 'error';
  pingMs?: number;
  tools: string[];
  last_error?: string | null;
}

export const DEFAULT_MCP_SERVERS: McpServerConfig[] = [
  {
    id: 'brave_search',
    name: 'Brave Real-Time Web Search',
    description: 'Enables live internet browsing, webpage scraping, and web fact checking.',
    icon: '🌐',
    command: 'npx -y @modelcontextprotocol/server-brave-search',
    transport: 'stdio',
    enabled: false,
    status: 'disconnected',
    tools: ['brave_web_search', 'brave_local_search'],
  },
  {
    id: 'github_tools',
    name: 'GitHub Developer Toolkit',
    description: 'Autonomous repository inspection, pull requests, issue filing, and branch code search.',
    icon: '🐙',
    command: 'npx -y @modelcontextprotocol/server-github',
    transport: 'stdio',
    enabled: false,
    status: 'disconnected',
    tools: ['search_repositories', 'create_issue', 'create_pull_request', 'get_file_contents'],
  },
  {
    id: 'filesystem_sandbox',
    name: 'Extended Filesystem Sandbox',
    description: 'Safe file manipulation, directory listing, and ripgrep search.',
    icon: '📁',
    command: 'npx -y @modelcontextprotocol/server-filesystem',
    transport: 'stdio',
    enabled: false,
    status: 'disconnected',
    tools: ['read_file', 'write_file', 'list_directory'],
  },
  {
    id: 'sqlite_postgres',
    name: 'Local Database & SQL Explorer',
    description: 'Query SQLite, PostgreSQL schemas and execute analytical queries.',
    icon: '🗄️',
    command: 'npx -y @modelcontextprotocol/server-postgres',
    transport: 'stdio',
    enabled: false,
    status: 'disconnected',
    tools: ['query_database', 'list_tables', 'describe_schema'],
  },
];
