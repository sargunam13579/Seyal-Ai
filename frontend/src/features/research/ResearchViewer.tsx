import React, { useState } from 'react';
import { useResearch } from './useResearch';

export const ResearchViewer: React.FC = () => {
  const [topic, setTopic] = useState('');
  const { loading, report, runResearch } = useResearch();

  return (
    <div className="space-y-3 p-4">
      <div className="flex gap-2">
        <input
          value={topic}
          onChange={(e) => setTopic(e.target.value)}
          placeholder="Research topic..."
          className="flex-1 rounded-lg border border-card-border bg-card px-3 py-2 text-sm"
        />
        <button
          type="button"
          onClick={() => void runResearch(topic)}
          disabled={loading || !topic.trim()}
          className="btn-accent px-4 py-2 rounded-lg"
        >
          {loading ? 'Researching...' : 'Research'}
        </button>
      </div>
      {report?.result?.report_markdown && (
        <pre className="whitespace-pre-wrap rounded-lg border border-card-border p-3 text-xs">
          {report.result.report_markdown}
        </pre>
      )}
    </div>
  );
};
