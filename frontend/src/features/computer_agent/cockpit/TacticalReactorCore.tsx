import React, { useEffect, useRef } from 'react';
import { Mic, MicOff, Square, Loader2 } from 'lucide-react';
import type { VoiceStateType } from '../../../context/VoiceContext';

interface TacticalReactorCoreProps {
  effectiveVoiceState: VoiceStateType;
  isListening: boolean;
  isSpeaking: boolean;
  isBusyThinking: boolean;
  isTaskExecuting: boolean;
  isMuted: boolean;
  cpuPercent: number;
  ramPercent: number;
  netKbps: number;
  onOrbClick: () => void;
}

const COMPASS_LABELS = [
  { deg: 0, text: '000' },
  { deg: 30, text: '030' },
  { deg: 60, text: '060' },
  { deg: 90, text: '090' },
  { deg: 120, text: '120' },
  { deg: 150, text: '150' },
  { deg: 180, text: '180' },
  { deg: 210, text: '210' },
  { deg: 240, text: '240' },
  { deg: 270, text: '270' },
  { deg: 300, text: '300' },
  { deg: 330, text: '330' },
];

function rgba(rgb: [number, number, number], a: number): string {
  return `rgba(${rgb[0]}, ${rgb[1]}, ${rgb[2]}, ${Math.max(0, Math.min(1, a)).toFixed(3)})`;
}

export const TacticalReactorCore: React.FC<TacticalReactorCoreProps> = ({
  effectiveVoiceState,
  isListening,
  isSpeaking,
  isBusyThinking,
  isTaskExecuting,
  isMuted,
  cpuPercent,
  ramPercent,
  netKbps,
  onOrbClick,
}) => {
  const fxCanvasRef = useRef<HTMLCanvasElement | null>(null);
  const stateRef = useRef({
    isListening,
    isSpeaking,
    isBusyThinking,
    isTaskExecuting,
    isMuted,
  });

  useEffect(() => {
    stateRef.current = {
      isListening,
      isSpeaking,
      isBusyThinking,
      isTaskExecuting,
      isMuted,
    };
  }, [isListening, isSpeaking, isBusyThinking, isTaskExecuting, isMuted]);

  // 60fps living core canvas: 36-segment running highlight, conical radar sweep,
  // two tilted elliptical orbits with glowing tracer dots, rotating hexagon, and 60 voice bars
  useEffect(() => {
    const canvas = fxCanvasRef.current;
    if (!canvas) return;
    let ctx: CanvasRenderingContext2D | null = null;
    try {
      ctx = canvas.getContext('2d');
    } catch {
      return;
    }
    if (!ctx) return;

    const reducedMotion =
      typeof window !== 'undefined' &&
      typeof window.matchMedia === 'function' &&
      window.matchMedia('(prefers-reduced-motion: reduce)').matches;

    const size = 360;
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    canvas.width = size * dpr;
    canvas.height = size * dpr;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

    const cx = size / 2;
    const cy = size / 2;
    const r = 166;
    let t = 0;
    let lastTs = performance.now();
    let rafId: number | null = null;

    const draw = (now: number) => {
      if (!ctx) return;
      if (document.hidden) {
        lastTs = now;
        rafId = window.requestAnimationFrame(draw);
        return;
      }

      const dt = Math.min(0.06, Math.max(0, (now - lastTs) / 1000));
      lastTs = now;

      const s = stateRef.current;
      const mainRgb: [number, number, number] = s.isMuted ? [255, 51, 85] : [0, 212, 255];
      const accRgb: [number, number, number] = s.isMuted
        ? [255, 51, 85]
        : s.isBusyThinking || s.isTaskExecuting
        ? [255, 181, 71]
        : s.isSpeaking || s.isListening
        ? [0, 255, 136]
        : [0, 212, 255];
      const speedMul = s.isMuted ? 0.25 : s.isBusyThinking || s.isTaskExecuting ? 2.2 : s.isSpeaking || s.isListening ? 1.55 : 1.0;

      if (!reducedMotion) {
        t += dt * speedMul;
      }

      ctx.clearRect(0, 0, size, size);

      // 1. 36-segment ring with running bright highlight
      const segR = r * 0.89;
      const headDeg = (t * 48) % 360;
      ctx.lineWidth = 3.2;
      ctx.lineCap = 'butt';
      for (let i = 0; i < 36; i++) {
        const startDeg = (i * 10 - t * 10) % 360;
        const normStart = (startDeg + 360) % 360;
        const diff = (headDeg - normStart + 360) % 360;
        const hot = Math.max(0, 1 - diff / 88);
        const a = 0.16 + (i % 3 === 0 ? 0.16 : 0) + 0.62 * hot;
        const a0 = ((normStart - 90) * Math.PI) / 180;
        const a1 = ((normStart + 6.5 - 90) * Math.PI) / 180;
        ctx.beginPath();
        ctx.arc(cx, cy, segR, a0, a1);
        ctx.strokeStyle = rgba(hot > 0.35 ? accRgb : mainRgb, a);
        ctx.stroke();
      }

      // 2. Conical Radar Sweep
      const sweepR = r * 0.72;
      const sweepAng = (t * 1.1) % (Math.PI * 2);
      const steps = 16;
      const wedge = (Math.PI * 2 * 0.16) / steps;
      for (let k = 0; k < steps; k++) {
        const start = sweepAng - (k + 1) * wedge;
        const end = sweepAng - k * wedge;
        const alpha = 0.16 * (1 - k / steps) ** 1.7;
        ctx.beginPath();
        ctx.moveTo(cx, cy);
        ctx.arc(cx, cy, sweepR, start, end);
        ctx.closePath();
        ctx.fillStyle = rgba(accRgb, alpha);
        ctx.fill();
      }
      ctx.beginPath();
      ctx.arc(cx, cy, sweepR, 0, Math.PI * 2);
      ctx.strokeStyle = rgba(mainRgb, 0.22);
      ctx.lineWidth = 1;
      ctx.stroke();

      // 3. Two Tilted Dashed Elliptical Orbits with Bright Glowing Tracer Dots
      const orbits = [
        { tiltDeg: 24, rx: r * 0.76, ry: r * 0.22, speed: 1.55, dir: 1, spinTilt: 0.08 },
        { tiltDeg: -38, rx: r * 0.69, ry: r * 0.19, speed: -2.05, dir: -1, spinTilt: -0.06 },
      ];
      for (const orb of orbits) {
        const rotRad = ((orb.tiltDeg * Math.PI) / 180) + t * orb.spinTilt;
        ctx.save();
        ctx.translate(cx, cy);
        ctx.rotate(rotRad);

        ctx.beginPath();
        ctx.ellipse(0, 0, orb.rx, orb.ry, 0, 0, Math.PI * 2);
        ctx.setLineDash([4, 5]);
        ctx.strokeStyle = rgba(mainRgb, 0.34);
        ctx.lineWidth = 1.1;
        ctx.stroke();
        ctx.setLineDash([]);

        // Glowing orbiting tracer dot (2 dots on first orbit, 1 on second for balance)
        const dotCount = orb.dir > 0 ? 2 : 1;
        for (let d = 0; d < dotCount; d++) {
          const ang = t * orb.speed + d * Math.PI;
          const dx = Math.cos(ang) * orb.rx;
          const dy = Math.sin(ang) * orb.ry;
          const glowR = 9;
          const g = ctx.createRadialGradient(dx, dy, 0, dx, dy, glowR);
          g.addColorStop(0, 'rgba(255, 255, 255, 0.98)');
          g.addColorStop(0.35, rgba(accRgb, 0.75));
          g.addColorStop(1, rgba(accRgb, 0));
          ctx.fillStyle = g;
          ctx.beginPath();
          ctx.arc(dx, dy, glowR, 0, Math.PI * 2);
          ctx.fill();
        }
        ctx.restore();
      }

      // 4. Rotating Hexagon Frame + Corner Ticks
      const hexR = r * 0.56;
      const hexRot = t * 0.25;
      ctx.beginPath();
      for (let i = 0; i < 6; i++) {
        const a = hexRot + (i * Math.PI) / 3;
        const hx = cx + Math.cos(a) * hexR;
        const hy = cy + Math.sin(a) * hexR;
        if (i === 0) ctx.moveTo(hx, hy);
        else ctx.lineTo(hx, hy);
      }
      ctx.closePath();
      ctx.strokeStyle = rgba(mainRgb, 0.45);
      ctx.lineWidth = 1.2;
      ctx.stroke();

      ctx.strokeStyle = rgba(mainRgb, 0.28);
      ctx.lineWidth = 1;
      for (let i = 0; i < 6; i++) {
        const a = hexRot + (i * Math.PI) / 3;
        ctx.beginPath();
        ctx.moveTo(cx + Math.cos(a) * hexR, cy + Math.sin(a) * hexR);
        ctx.lineTo(cx + Math.cos(a) * hexR * 1.15, cy + Math.sin(a) * hexR * 1.15);
        ctx.stroke();
      }

      // 5. 60 Radial Voice Spectrum Bars around the inner core orb
      const innerR = r * 0.42;
      const barCount = 60;
      const isLive = s.isListening || s.isSpeaking || s.isBusyThinking || s.isTaskExecuting;
      ctx.lineCap = 'round';
      ctx.lineWidth = 2.0;
      for (let i = 0; i < barCount; i++) {
        const a = (i / barCount) * Math.PI * 2 - Math.PI / 2;
        const wave = 0.5 + 0.5 * Math.sin(t * (isLive ? 7.5 : 2.1) + i * 0.65);
        const h = s.isMuted
          ? 2
          : isLive
          ? 4 + 14 * wave
          : 2.5 + 4.5 * wave;
        ctx.beginPath();
        ctx.moveTo(cx + Math.cos(a) * innerR, cy + Math.sin(a) * innerR);
        ctx.lineTo(cx + Math.cos(a) * (innerR + h), cy + Math.sin(a) * (innerR + h));
        ctx.strokeStyle = rgba(isLive ? accRgb : mainRgb, isLive ? 0.85 : 0.45);
        ctx.stroke();
      }

      if (!reducedMotion) {
        rafId = window.requestAnimationFrame(draw);
      }
    };

    rafId = window.requestAnimationFrame(draw);
    return () => {
      if (rafId !== null) window.cancelAnimationFrame(rafId);
    };
  }, []);

  const accent = isSpeaking
    ? '#00ff88'
    : isBusyThinking || isTaskExecuting
    ? '#ffb547'
    : isListening
    ? '#00ff88'
    : isMuted
    ? '#ff3355'
    : '#00d4ff';

  const glowRgba = isSpeaking || isListening
    ? 'rgba(0, 255, 136, 0.28)'
    : isBusyThinking || isTaskExecuting
    ? 'rgba(255, 181, 71, 0.26)'
    : isMuted
    ? 'rgba(255, 51, 85, 0.22)'
    : 'rgba(0, 212, 255, 0.24)';

  const ticks = Array.from({ length: 72 }, (_, i) => i * 5);

  return (
    <div className="relative w-[270px] h-[270px] sm:w-[320px] sm:h-[320px] xl:w-[360px] xl:h-[360px] flex items-center justify-center select-none">
      {/* Ambient core radial aura */}
      <div
        className="absolute inset-4 rounded-full pointer-events-none transition-all duration-500"
        style={{
          background: `radial-gradient(circle, ${glowRgba} 0%, rgba(0, 13, 20, 0) 68%)`,
        }}
      />

      {/* Precision SVG Compass Ring & Brand Arc */}
      <svg
        viewBox="0 0 360 360"
        className="absolute inset-0 w-full h-full pointer-events-none"
        aria-hidden="true"
      >
        <circle cx="180" cy="180" r="168" fill="none" stroke="rgba(0, 212, 255, 0.22)" strokeWidth="1" />
        <circle cx="180" cy="180" r="144" fill="none" stroke="rgba(0, 212, 255, 0.14)" strokeWidth="1" strokeDasharray="3 5" />

        {ticks.map((deg) => {
          const isMajor = deg % 30 === 0;
          const r1 = isMajor ? 156 : 162;
          const r2 = 168;
          const rad = ((deg - 90) * Math.PI) / 180;
          return (
            <line
              key={deg}
              x1={180 + r1 * Math.cos(rad)}
              y1={180 + r1 * Math.sin(rad)}
              x2={180 + r2 * Math.cos(rad)}
              y2={180 + r2 * Math.sin(rad)}
              stroke={isMajor ? accent : 'rgba(0, 212, 255, 0.35)'}
              strokeWidth={isMajor ? 1.6 : 0.8}
              opacity={isMajor ? 0.9 : 0.55}
            />
          );
        })}

        {COMPASS_LABELS.map(({ deg, text }) => {
          const rad = ((deg - 90) * Math.PI) / 180;
          const x = 180 + 148 * Math.cos(rad);
          const y = 180 + 148 * Math.sin(rad);
          return (
            <text
              key={text}
              x={x}
              y={y}
              textAnchor="middle"
              dominantBaseline="central"
              fill="rgba(143, 252, 255, 0.45)"
              fontSize="7.5"
              fontFamily="Fira Code, monospace"
            >
              {text}
            </text>
          );
        })}

        <text
          x="180"
          y="58"
          textAnchor="middle"
          fill="rgba(143, 252, 255, 0.82)"
          fontSize="10"
          letterSpacing="5"
          fontFamily="Orbitron, Rajdhani, sans-serif"
          fontWeight="600"
        >
          SEYAL AI
        </text>

        <text
          x="180"
          y="305"
          textAnchor="middle"
          fill="rgba(0, 212, 255, 0.7)"
          fontSize="8.5"
          letterSpacing="1.6"
          fontFamily="Fira Code, monospace"
        >
          {`NET ${netKbps.toFixed(1)} KB/s`}
        </text>
      </svg>

      {/* 60fps Animated Reticle FX Layer: Radar Sweep, Orbiting Tracer Dots, Hexagon, 60 Voice Bars */}
      <canvas
        ref={fxCanvasRef}
        aria-hidden="true"
        className="absolute inset-0 w-full h-full pointer-events-none"
      />

      {/* Flanking Live Reticle Readouts */}
      <div className="absolute left-3 sm:left-5 top-1/2 -translate-y-1/2 text-left pointer-events-none">
        <div className="font-mono text-[8px] tracking-[0.18em] text-cyan-400/70 uppercase">CPU</div>
        <div className="font-display text-sm font-bold text-cyan-100 leading-tight">{cpuPercent}%</div>
      </div>
      <div className="absolute right-3 sm:right-5 top-1/2 -translate-y-1/2 text-right pointer-events-none">
        <div className="font-mono text-[8px] tracking-[0.18em] text-cyan-400/70 uppercase">MEM</div>
        <div className="font-display text-sm font-bold text-cyan-100 leading-tight">{ramPercent}%</div>
      </div>

      {/* Interactive Center Orb Trigger (preserves test contract data-testid="voice-dock-mic-btn") */}
      <button
        type="button"
        data-testid="voice-dock-mic-btn"
        onClick={onOrbClick}
        aria-label={
          isSpeaking || isTaskExecuting
            ? 'Stop active response'
            : isListening
            ? 'Stop listening'
            : 'Start listening'
        }
        className="relative w-28 h-28 sm:w-32 sm:h-32 xl:w-36 xl:h-36 rounded-full border-2 flex items-center justify-center transition-all duration-300 focus:outline-none cursor-pointer active:scale-95 backdrop-blur-xl"
        style={{
          borderColor: accent,
          background: `radial-gradient(circle, ${glowRgba} 0%, rgba(1, 13, 20, 0.92) 72%)`,
          boxShadow: `0 0 38px ${glowRgba}, inset 0 0 24px ${glowRgba}`,
        }}
      >
        {(isListening || isSpeaking) && (
          <span
            className="absolute inset-0 rounded-full border animate-ping opacity-30 pointer-events-none"
            style={{ borderColor: accent }}
          />
        )}

        <div className="flex flex-col items-center justify-center gap-1">
          {isSpeaking || isTaskExecuting ? (
            <Square className="w-8 h-8 text-emerald-300 fill-emerald-300/30" />
          ) : isBusyThinking ? (
            <Loader2 className="w-8 h-8 text-amber-300 animate-spin" />
          ) : isListening ? (
            <Mic className="w-9 h-9 text-emerald-300 animate-pulse" />
          ) : isMuted ? (
            <MicOff className="w-9 h-9 text-rose-400" />
          ) : (
            <Mic className="w-9 h-9 text-cyan-300" />
          )}
          <span className="font-mono text-[8px] tracking-[0.2em] uppercase text-cyan-200/80">
            {effectiveVoiceState}
          </span>
        </div>
      </button>
    </div>
  );
};
