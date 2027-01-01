import React from 'react';
import { DeviceStatus } from './DeviceStatus';
import { useDevice } from './useDevice';

export const DeviceManager: React.FC = () => {
  const { devices, loading, refresh } = useDevice();

  return (
    <div className="space-y-3 p-4">
      <div className="flex items-center justify-between">
        <h3 className="text-lg font-semibold">Connected Devices</h3>
        <button type="button" onClick={() => void refresh()} disabled={loading} className="text-xs underline">
          {loading ? 'Refreshing...' : 'Refresh'}
        </button>
      </div>
      <div className="space-y-2">
        {devices.map((d) => (
          <div key={d.device_id} className="flex items-center justify-between rounded-lg border border-card-border p-3">
            <div>
              <div className="font-medium text-sm">{d.name}</div>
              <div className="text-xs opacity-70">{d.os_info}</div>
            </div>
            <DeviceStatus status={d.status} />
          </div>
        ))}
      </div>
    </div>
  );
};
