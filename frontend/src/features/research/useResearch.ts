import { useCallback, useState } from 'react';

export interface ResearchResult {
  task_id: string;
  status: string;
  topic: string;
  result?: { report_markdown?: string; sources_count?: number };
}

export function useResearch() {
  const [loading, setLoading] = useState(false);
  const [report, setReport] = useState<ResearchResult | null>(null);

  const runResearch = useCallback(async (topic: string) => {
    setLoading(true);
    try {
      const resp = await fetch(`/api/research/execute?topic=${encodeURIComponent(topic)}`, {
        method: 'POST',
      });
      if (resp.ok) {
        const data = (await resp.json()) as ResearchResult;
        setReport(data);
      }
    } finally {
      setLoading(false);
    }
  }, []);

  return { loading, report, runResearch };
}
