import React from 'react';

interface CockpitPanelFrameProps {
  index: string;
  title: string;
  tag?: string;
  tagTone?: 'cyan' | 'emerald' | 'amber' | 'muted';
  rightAction?: React.ReactNode;
  className?: string;
  bodyClassName?: string;
  children: React.ReactNode;
}

export const CockpitPanelFrame: React.FC<CockpitPanelFrameProps> = ({
  index,
  title,
  tag,
  tagTone = 'cyan',
  rightAction,
  className = '',
  bodyClassName = '',
  children,
}) => {
  const tagColor =
    tagTone === 'emerald'
      ? 'text-emerald-400'
      : tagTone === 'amber'
      ? 'text-amber-400'
      : tagTone === 'muted'
      ? 'text-slate-400'
      : 'text-cyan-300';

  return (
    <section className={`cockpit-panel flex flex-col min-h-0 overflow-hidden ${className}`}>
      <header className="flex items-center justify-between gap-2 px-3 py-1.5 border-b border-cyan-500/20 bg-cyan-950/20 shrink-0">
        <div className="flex items-center gap-2 min-w-0">
          <span className="font-mono text-[10px] font-bold text-cyan-400 bg-cyan-500/15 border border-cyan-500/35 px-1.5 py-0.5 leading-none rounded-[2px]">
            {index}
          </span>
          <h3 className="font-display text-[10px] tracking-[0.18em] text-cyan-100 font-semibold uppercase truncate">
            {title}
          </h3>
        </div>
        <div className="flex items-center gap-2 shrink-0">
          {tag && (
            <span className={`font-mono text-[9px] tracking-[0.14em] uppercase ${tagColor}`}>
              {tag}
            </span>
          )}
          {rightAction}
        </div>
      </header>
      <div className={`flex-1 min-h-0 p-2.5 ${bodyClassName}`}>{children}</div>
    </section>
  );
};

interface RingGaugeProps {
  label: string;
  value: number;
  warnHigh?: boolean;
  warnLow?: boolean;
  sublabel?: string;
}

export const RingGauge: React.FC<RingGaugeProps> = ({
  label,
  value,
  warnHigh = true,
  warnLow = false,
  sublabel,
}) => {
  const clamped = Math.min(100, Math.max(0, Math.round(value)));
  const r = 24;
  const circ = 2 * Math.PI * r;
  const dashOffset = circ * (1 - clamped / 100);
  const isWarning = (warnHigh && clamped >= 80) || (warnLow && clamped <= 20);
  const strokeColor = isWarning ? '#ffb547' : '#00d4ff';

  return (
    <div className="flex flex-col items-center justify-center py-0.5">
      <div className="relative w-14 h-14 flex items-center justify-center">
        <svg viewBox="0 0 64 64" className="w-full h-full -rotate-90" aria-label={`${label} ${clamped}%`}>
          <circle
            cx="32"
            cy="32"
            r={r + 4}
            fill="none"
            stroke="rgba(0, 212, 255, 0.16)"
            strokeWidth="1"
            strokeDasharray="2 3"
          />
          <circle
            cx="32"
            cy="32"
            r={r}
            fill="none"
            stroke="rgba(13, 51, 71, 0.85)"
            strokeWidth="4.5"
          />
          <circle
            cx="32"
            cy="32"
            r={r}
            fill="none"
            stroke={strokeColor}
            strokeWidth="4.5"
            strokeDasharray={circ}
            strokeDashoffset={dashOffset}
            strokeLinecap="butt"
            className="transition-[stroke-dashoffset,stroke] duration-500 ease-out"
            style={{
              filter: isWarning
                ? 'drop-shadow(0 0 5px rgba(255,181,71,0.65))'
                : 'drop-shadow(0 0 5px rgba(0,212,255,0.55))',
            }}
          />
        </svg>
        <div className="absolute inset-0 flex flex-col items-center justify-center leading-none">
          <span
            className={`font-mono text-[11px] font-bold ${
              isWarning ? 'text-amber-300' : 'text-cyan-100'
            }`}
          >
            {clamped}%
          </span>
        </div>
      </div>
      <span className="mt-1 font-tech text-[9px] tracking-[0.16em] text-cyan-300/80 uppercase">
        {label}
      </span>
      {sublabel && (
        <span className="font-mono text-[8px] text-slate-500 uppercase leading-none mt-0.5">
          {sublabel}
        </span>
      )}
    </div>
  );
};

interface NetworkSparklineProps {
  history: number[];
}

export const NetworkSparkline: React.FC<NetworkSparklineProps> = ({ history }) => {
  const safe = history.length > 1 ? history : [0, 0];
  const maxVal = Math.max(10, ...safe);
  const w = 220;
  const h = 48;
  const stepX = w / (safe.length - 1);

  const points = safe.map((v, i) => {
    const x = i * stepX;
    const y = h - 4 - (Math.max(0, v) / maxVal) * (h - 10);
    return `${x.toFixed(1)},${y.toFixed(1)}`;
  });
  const linePath = `M ${points.join(' L ')}`;
  const areaPath = `${linePath} L ${w},${h} L 0,${h} Z`;

  return (
    <div className="w-full h-12 relative">
      <svg viewBox={`0 0 ${w} ${h}`} className="w-full h-full overflow-visible" preserveAspectRatio="none">
        <defs>
          <linearGradient id="seyalNetFill" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="rgba(0, 212, 255, 0.35)" />
            <stop offset="100%" stopColor="rgba(0, 212, 255, 0.0)" />
          </linearGradient>
        </defs>
        <line x1="0" y1={h * 0.33} x2={w} y2={h * 0.33} stroke="rgba(0,212,255,0.08)" strokeDasharray="3 4" />
        <line x1="0" y1={h * 0.66} x2={w} y2={h * 0.66} stroke="rgba(0,212,255,0.08)" strokeDasharray="3 4" />
        <path d={areaPath} fill="url(#seyalNetFill)" />
        <path
          d={linePath}
          fill="none"
          stroke="#00d4ff"
          strokeWidth="1.8"
          strokeLinejoin="round"
          strokeLinecap="round"
          style={{ filter: 'drop-shadow(0 0 4px rgba(0,212,255,0.75))' }}
        />
      </svg>
    </div>
  );
};
