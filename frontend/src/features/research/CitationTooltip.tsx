import React from 'react';

export interface CitationTooltipProps {
  index: number;
  title: string;
  url: string;
}

export const CitationTooltip: React.FC<CitationTooltipProps> = ({ index, title, url }) => (
  <a
    href={url}
    target="_blank"
    rel="noreferrer"
    title={title}
    className="inline-block rounded bg-card px-1.5 py-0.5 text-xs underline"
  >
    [{index}] {title}
  </a>
);
