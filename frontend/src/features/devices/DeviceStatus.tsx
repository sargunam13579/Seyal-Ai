import React from 'react';
import type { DevicePresence } from './types';

export const DeviceStatus: React.FC<{ status: DevicePresence }> = ({ status }) => (
  <span className="inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium bg-card border border-card-border">
    {status}
  </span>
);
