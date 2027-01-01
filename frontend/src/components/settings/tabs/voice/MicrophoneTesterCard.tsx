import React from 'react';
import { Mic, MicOff, Activity, AlertCircle } from 'lucide-react';

interface MicrophoneTesterCardProps {
  isMicTesting: boolean;
  micVolume: number;
  micDeviceLabel?: string | null;
  micError?: string | null;
  toggleMicTest: () => void;
}

export const MicrophoneTesterCard: React.FC<MicrophoneTesterCardProps> = ({
  isMicTesting,
  micVolume,
  micDeviceLabel,
  micError,
  toggleMicTest,
}) => {
  return (
    <div className="p-4 rounded-xl bg-slate-900/60 border border-slate-800/80 space-y-3">
      <div className="flex items-center justify-between gap-2">
        <div className="flex flex-col">
          <div className="flex items-center gap-2">
            <Mic className="w-4 h-4 text-cyan-400" />
            <span className="text-xs font-semibold text-slate-200">
              Microphone Input & Hardware Level
            </span>
          </div>
          {isMicTesting && micDeviceLabel && (
            <span className="text-[10px] text-emerald-400/90 font-mono mt-0.5 pl-6 truncate max-w-md">
              Active device: {micDeviceLabel}
            </span>
          )}
        </div>
        <button
          type="button"
          onClick={toggleMicTest}
          className={`px-3 py-1 text-xs font-medium rounded-lg border transition-all flex items-center gap-1.5 shrink-0 cursor-pointer ${
            isMicTesting
              ? 'bg-rose-500/20 text-rose-300 border-rose-500/40 animate-pulse'
              : 'bg-slate-800 text-slate-300 border-slate-700 hover:border-cyan-500/40'
          }`}
        >
          {isMicTesting ? (
            <>
              <MicOff className="w-3.5 h-3.5 text-rose-400" />
              Stop Mic Test
            </>
          ) : (
            <>
              <Activity className="w-3.5 h-3.5 text-cyan-400" />
              Test Mic Input
            </>
          )}
        </button>
      </div>

      {micError && (
        <div className="flex items-start gap-2 p-2.5 rounded-lg bg-rose-950/50 border border-rose-500/40 text-[11px] text-rose-300">
          <AlertCircle className="w-3.5 h-3.5 text-rose-400 shrink-0 mt-0.5" />
          <span>{micError}</span>
        </div>
      )}

      {/* Live Audio Level Meter Bar */}
      <div className="space-y-1.5">
        <div className="flex items-center justify-between text-[11px] text-slate-400">
          <span>Input Sound Meter:</span>
          <span className="font-mono text-cyan-300">
            {isMicTesting ? `${micVolume}% Input Level` : 'Click "Test Mic Input" to calibrate'}
          </span>
        </div>
        <div className="w-full h-2.5 rounded-full bg-slate-950 overflow-hidden border border-slate-800 p-0.5">
          <div
            className="h-full rounded-full bg-gradient-to-r from-emerald-500 via-cyan-400 to-rose-500 transition-all duration-75"
            style={{ width: `${isMicTesting ? Math.max(4, micVolume) : 0}%` }}
          />
        </div>
      </div>
    </div>
  );
};
