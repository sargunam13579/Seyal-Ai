export type DevicePresence = 'ONLINE' | 'OFFLINE' | 'CONNECTING' | 'BUSY';

export interface EcosystemDevice {
  device_id: string;
  name: string;
  device_type: string;
  status: DevicePresence;
  os_info: string;
}
