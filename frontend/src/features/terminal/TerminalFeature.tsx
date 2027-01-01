import React, { useEffect, useState } from 'react';

export const TerminalFeature: React.FC = () => {
  const [command, setCommand] = useState('');
  const [history, setHistory] = useState<string[]>(['Seyal AI Terminal ready.']);
  const [running, setRunning] = useState(false);

  useEffect(() => {
    const onResize = () => {
      // Reserved for responsive terminal container updates
    };
    window.addEventListener('resize', onResize);
    return () => window.removeEventListener('resize', onResize);
  }, []);

  const executeCommand = async () => {
    const trimmed = command.trim();
    if (!trimmed || running) return;
    setRunning(true);
    setHistory((prev) => [...prev, `$ ${trimmed}`]);
    setCommand('');

    try {
      const resp = await fetch('/api/tasks', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ prompt: trimmed }),
      });
      const data = (await resp.json()) as { summary?: string; detail?: string };
      setHistory((prev) => [...prev, data.summary ?? data.detail ?? 'Command submitted.']);
    } catch {
      setHistory((prev) => [...prev, 'Error: Unable to contact Seyal AI terminal backend.']);
    } finally {
      setRunning(false);
    }
  };

  return (
    <div className="terminal-feature min-h-screen bg-background text-foreground p-4 space-y-3">
      <div className="font-mono text-xs bg-[#0a0a0f] text-emerald-300 rounded-lg p-4 h-80 overflow-y-auto space-y-1">
        {history.map((line, idx) => (
          <div key={`${idx}_${line.slice(0, 12)}`}>{line}</div>
        ))}
      </div>
      <div className="flex gap-2">
        <input
          value={command}
          onChange={(e) => setCommand(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter') {
              void executeCommand();
            }
          }}
          placeholder="Enter terminal command..."
          className="flex-1 rounded-lg border border-card-border bg-card px-3 py-2 font-mono text-sm"
        />
        <button
          type="button"
          onClick={() => void executeCommand()}
          disabled={running}
          className="btn-accent px-4 py-2 rounded-lg"
        >
          Run
        </button>
      </div>
    </div>
  );
};
