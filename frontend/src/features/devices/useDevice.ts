import { useCallback, useEffect, useState } from 'react';
import type { EcosystemDevice } from './types';

export function useDevice() {
  const [devices, setDevices] = useState<EcosystemDevice[]>([]);
  const [loading, setLoading] = useState(false);

  const refresh = useCallback(async () => {
    setLoading(true);
    try {
      const resp = await fetch('/api/devices/');
      if (resp.ok) {
        const data = (await resp.json()) as { devices?: EcosystemDevice[] };
        setDevices(data.devices ?? []);
      }
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  return { devices, loading, refresh };
}
