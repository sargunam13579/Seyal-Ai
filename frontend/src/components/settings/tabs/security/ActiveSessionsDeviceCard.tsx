import React from 'react';
import { Monitor, LogOut, Smartphone, RefreshCw } from 'lucide-react';

export interface PairedDeviceItem {
  device_id: string;
  device_name: string;
  device_type: string;
  paired_at: number;
  last_seen_at: number;
  is_active: boolean;
}

interface ActiveSessionsDeviceCardProps {
  pairedDevices: PairedDeviceItem[];
  loadingDevices?: boolean;
  revokingId?: string | null;
  onRefreshDevices?: () => void;
  onRevokeAllOther: () => void;
  onDisconnectDevice: (deviceId: string) => void;
}

export const ActiveSessionsDeviceCard: React.FC<ActiveSessionsDeviceCardProps> = ({
  pairedDevices,
  loadingDevices = false,
  revokingId = null,
  onRefreshDevices,
  onRevokeAllOther,
  onDisconnectDevice,
}) => {
  return (
    <div className="p-5 rounded-2xl bg-slate-900/70 border border-slate-800/80 shadow-sm space-y-4">
      <div className="flex items-center justify-between border-b border-slate-800/80 pb-3 gap-2 flex-wrap">
        <div className="flex items-center gap-2.5">
          <div className="p-1.5 rounded-lg bg-blue-500/10 text-blue-300 border border-blue-500/20">
            <Monitor className="w-4 h-4" />
          </div>
          <div>
            <h3 className="text-sm font-semibold text-slate-100">Active Workstation Sessions & Paired Devices</h3>
            <p className="text-[11px] text-slate-400">
              Live authorized workstation session and paired companion nodes
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2">
          {onRefreshDevices && (
            <button
              type="button"
              onClick={onRefreshDevices}
              disabled={loadingDevices}
              className="px-2.5 py-1 text-xs font-medium rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-300 transition-all flex items-center gap-1.5 cursor-pointer"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${loadingDevices ? 'animate-spin' : ''}`} />
              <span>Refresh</span>
            </button>
          )}
          <button
            type="button"
            disabled={pairedDevices.length === 0 || revokingId === '__all__'}
            onClick={onRevokeAllOther}
            className="px-3 py-1 text-xs font-medium rounded-lg bg-rose-500/10 hover:bg-rose-500/20 disabled:opacity-40 border border-rose-500/30 text-rose-300 transition-all flex items-center gap-1.5 cursor-pointer"
          >
            <LogOut className="w-3.5 h-3.5" />
            <span>{revokingId === '__all__' ? 'Revoking...' : 'Revoke All Paired'}</span>
          </button>
        </div>
      </div>

      <div className="space-y-2.5">
        {/* Session 1: Current Local Desktop Workstation */}
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 p-3.5 rounded-xl bg-slate-950/60 border border-slate-800 text-xs">
          <div className="flex items-center gap-3">
            <div className="w-8 h-8 rounded-lg bg-cyan-500/10 border border-cyan-500/20 flex items-center justify-center text-cyan-400">
              <Monitor className="w-4 h-4" />
            </div>
            <div>
              <div className="text-slate-100 font-semibold flex items-center gap-2">
                <span>Local Desktop Workstation (Primary Seyal AI)</span>
                <span className="text-[9px] px-2 py-0.5 rounded-full font-mono bg-emerald-500/20 text-emerald-300 border border-emerald-500/30">
                  CURRENT
                </span>
              </div>
              <div className="text-[11px] text-slate-400 mt-0.5">
                127.0.0.1:8000 • Local FastAPI Core • Encrypted SecretVault Active
              </div>
            </div>
          </div>
          <span className="text-[11px] font-mono text-emerald-400">Active Now</span>
        </div>

        {/* Live Paired Companion Devices */}
        {pairedDevices.length === 0 ? (
          <div className="p-3.5 rounded-xl bg-slate-950/40 border border-dashed border-slate-800 text-xs text-slate-400 flex items-center justify-between">
            <span>
              {loadingDevices
                ? 'Loading paired companion devices...'
                : 'No external companion devices currently paired.'}
            </span>
            <span className="text-[10px] font-mono text-slate-500">0 paired</span>
          </div>
        ) : (
          pairedDevices.map((dev) => (
            <div
              key={dev.device_id}
              className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 p-3.5 rounded-xl bg-slate-950/60 border border-slate-800 text-xs"
            >
              <div className="flex items-center gap-3">
                <div className="w-8 h-8 rounded-lg bg-blue-500/10 border border-blue-500/20 flex items-center justify-center text-blue-400">
                  <Smartphone className="w-4 h-4" />
                </div>
                <div>
                  <div className="text-slate-100 font-semibold flex items-center gap-2">
                    <span>{dev.device_name}</span>
                    <span className="text-[9px] px-2 py-0.5 rounded-full font-mono uppercase bg-blue-500/15 text-blue-300 border border-blue-500/30">
                      {dev.device_type}
                    </span>
                  </div>
                  <div className="text-[11px] text-slate-400 mt-0.5">
                    ID: {dev.device_id} • Paired {new Date(dev.paired_at * 1000).toLocaleDateString()}
                  </div>
                </div>
              </div>
              <button
                type="button"
                disabled={revokingId === dev.device_id}
                onClick={() => onDisconnectDevice(dev.device_id)}
                className="px-2.5 py-1 text-[11px] rounded bg-slate-900 hover:bg-rose-950/40 disabled:opacity-50 text-slate-300 hover:text-rose-300 border border-slate-800 transition-all self-start sm:self-auto cursor-pointer"
              >
                {revokingId === dev.device_id ? 'Revoking...' : 'Disconnect'}
              </button>
            </div>
          ))
        )}
      </div>
    </div>
  );
};
