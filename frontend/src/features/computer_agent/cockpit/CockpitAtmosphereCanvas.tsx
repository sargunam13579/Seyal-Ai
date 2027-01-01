import React, { useEffect, useRef } from 'react';
import type { VoiceStateType } from '../../../context/VoiceContext';
import {
  DEFAULT_HUD_LOOK,
  HUD_ACCENTS,
  type HudLookSettings,
} from './hudAppearance';

interface CockpitAtmosphereCanvasProps {
  voiceState: VoiceStateType;
  isTaskExecuting: boolean;
  isMuted: boolean;
  look?: HudLookSettings;
}

interface Mote {
  x0: number;
  y0: number;
  speed: number;
  radius: number;
  phase: number;
  isWhite: boolean;
}

interface StarDot {
  x: number;
  y: number;
  r: number;
  a: number;
  isWhite: boolean;
}

interface BokehOrb {
  x: number;
  y: number;
  r: number;
  a: number;
  kind: 'warm' | 'white' | 'pri';
}

interface OrbitalDot {
  orbitR: number;
  phase: number;
  yOffset: number;
  speed: number;
}

function createSeededRng(seed: number): () => number {
  let s = seed >>> 0;
  return () => {
    s = (s * 1664525 + 1013904223) >>> 0;
    return s / 4294967296;
  };
}

const MOTES: Mote[] = (() => {
  const rand = createSeededRng(5858);
  return Array.from({ length: 48 }, () => ({
    x0: rand(),
    y0: rand(),
    speed: 0.4 + rand() * 1.1,
    radius: 0.7 + rand() * 1.3,
    phase: rand() * Math.PI * 2,
    isWhite: rand() < 0.3,
  }));
})();

const STARS: StarDot[] = (() => {
  const rand = createSeededRng(58);
  return Array.from({ length: 160 }, () => ({
    x: rand(),
    y: rand(),
    r: 0.5 + rand() * 1.2,
    a: 0.1 + rand() * 0.48,
    isWhite: rand() < 0.4,
  }));
})();

const BOKEH: BokehOrb[] = (() => {
  const rand = createSeededRng(57);
  return Array.from({ length: 24 }, () => {
    const roll = rand();
    return {
      x: rand(),
      y: rand() * 0.72,
      r: 4 + rand() * 10,
      a: 0.08 + rand() * 0.24,
      kind: roll < 0.14 ? 'warm' : roll < 0.42 ? 'white' : 'pri',
    };
  });
})();

const ORBITAL_DOTS: OrbitalDot[] = (() => {
  const rand = createSeededRng(7331);
  return Array.from({ length: 24 }, () => ({
    orbitR: 0.9 + rand() * 0.46,
    phase: rand() * Math.PI * 2,
    yOffset: (rand() - 0.5) * 0.58,
    speed: 0.25 + rand() * 0.65,
  }));
})();

function rgba(rgb: [number, number, number], a: number): string {
  const clamped = Math.max(0, Math.min(1, a));
  return `rgba(${rgb[0]}, ${rgb[1]}, ${rgb[2]}, ${clamped.toFixed(3)})`;
}

function buildCircuitTraces(w: number, h: number): Array<Array<[number, number]>> {
  const cx = w * 0.5;
  const cy = h * 0.47;
  const leftX = w * 0.19;
  const rightX = w * 0.81;
  const midLeft = w * 0.285;
  const midRight = w * 0.715;
  return [
    [
      [leftX, h * 0.18],
      [midLeft, h * 0.18],
      [midLeft + w * 0.055, cy - h * 0.14],
      [cx - w * 0.085, cy - h * 0.14],
    ],
    [
      [leftX, h * 0.42],
      [midLeft + w * 0.02, h * 0.42],
      [midLeft + w * 0.05, cy - h * 0.03],
      [cx - w * 0.115, cy - h * 0.03],
    ],
    [
      [leftX, h * 0.66],
      [midLeft + w * 0.015, h * 0.66],
      [midLeft + w * 0.055, cy + h * 0.09],
      [cx - w * 0.095, cy + h * 0.09],
    ],
    [
      [leftX, h * 0.85],
      [midLeft, h * 0.85],
      [midLeft + w * 0.055, cy + h * 0.19],
      [cx - w * 0.07, cy + h * 0.19],
    ],
    [
      [rightX, h * 0.26],
      [midRight, h * 0.26],
      [midRight - w * 0.055, cy - h * 0.1],
      [cx + w * 0.095, cy - h * 0.1],
    ],
    [
      [rightX, h * 0.72],
      [midRight, h * 0.72],
      [midRight - w * 0.055, cy + h * 0.1],
      [cx + w * 0.1, cy + h * 0.1],
    ],
  ];
}

export const CockpitAtmosphereCanvas: React.FC<CockpitAtmosphereCanvasProps> = ({
  voiceState,
  isTaskExecuting,
  isMuted,
  look = DEFAULT_HUD_LOOK,
}) => {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const stateRef = useRef({ voiceState, isTaskExecuting, isMuted, look });
  const pointerRef = useRef({ x: 0, y: 0, targetX: 0, targetY: 0 });

  useEffect(() => {
    stateRef.current = { voiceState, isTaskExecuting, isMuted, look };
  }, [voiceState, isTaskExecuting, isMuted, look]);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    let ctx: CanvasRenderingContext2D | null = null;
    try {
      ctx = canvas.getContext('2d');
    } catch {
      return;
    }
    if (!ctx) return;

    const sysReduced =
      typeof window !== 'undefined' &&
      typeof window.matchMedia === 'function' &&
      window.matchMedia('(prefers-reduced-motion: reduce)').matches;

    let width = 0;
    let height = 0;
    let traces: Array<Array<[number, number]>> = [];
    let rafId: number | null = null;
    let phase = 0;
    let lastTs = performance.now();

    const resize = () => {
      const parent = canvas.parentElement;
      const w = parent ? parent.clientWidth : window.innerWidth;
      const h = parent ? parent.clientHeight : window.innerHeight;
      if (w <= 0 || h <= 0) return;
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      width = w;
      height = h;
      canvas.width = Math.round(w * dpr);
      canvas.height = Math.round(h * dpr);
      ctx?.setTransform(dpr, 0, 0, dpr, 0, 0);
      traces = buildCircuitTraces(w, h);
    };

    const handlePointerMove = (e: MouseEvent) => {
      if (width <= 0 || height <= 0) return;
      pointerRef.current.targetX = (e.clientX / width - 0.5) * 2;
      pointerRef.current.targetY = (e.clientY / height - 0.5) * 2;
    };

    resize();

    let ro: ResizeObserver | null = null;
    if (typeof ResizeObserver !== 'undefined' && canvas.parentElement) {
      ro = new ResizeObserver(resize);
      ro.observe(canvas.parentElement);
    }
    window.addEventListener('resize', resize);
    window.addEventListener('mousemove', handlePointerMove, { passive: true });

    const drawFrame = (now: number) => {
      if (!ctx) return;
      if (document.hidden) {
        lastTs = now;
        rafId = window.requestAnimationFrame(drawFrame);
        return;
      }

      const dt = Math.min(0.06, Math.max(0, (now - lastTs) / 1000));
      lastTs = now;

      const { voiceState: vs, isTaskExecuting: busy, isMuted: muted, look: lk } = stateRef.current;
      const baseRgb: [number, number, number] = muted
        ? [255, 51, 85]
        : (HUD_ACCENTS[lk.accent]?.rgb ?? [0, 212, 255]);
      const accRgb: [number, number, number] = muted
        ? [255, 51, 85]
        : busy || vs === 'processing'
        ? [255, 181, 71]
        : vs === 'listening' || vs === 'speaking'
        ? [0, 255, 136]
        : baseRgb;

      const motionMul =
        sysReduced || lk.motion === 'off' ? 0 : lk.motion === 'calm' ? 0.4 : 1.0;
      const speedMul =
        (muted ? 0.35 : busy || vs === 'processing' ? 1.65 : vs === 'speaking' ? 1.35 : 1.0) *
        motionMul;

      const p = pointerRef.current;
      const pull = motionMul > 0 ? Math.min(1, dt * 4) : 0;
      if (motionMul > 0) {
        p.x += (p.targetX - p.x) * pull;
        p.y += (p.targetY - p.y) * pull;
      } else {
        p.x = 0;
        p.y = 0;
      }
      phase += dt * speedMul;

      ctx.clearRect(0, 0, width, height);

      if (width > 20 && height > 20) {
        const cx = width * 0.5 + p.x * 7;
        const cy = height * 0.46 + p.y * 5;
        const coreR = Math.min(width, height) * 0.22;

        // 0. Soft radial center glow
        const cg = ctx.createRadialGradient(cx, cy, 0, cx, cy, Math.max(width, height) * 0.65);
        cg.addColorStop(0, rgba(baseRgb, 0.085));
        cg.addColorStop(0.45, rgba(baseRgb, 0.03));
        cg.addColorStop(1, 'rgba(0, 6, 10, 0)');
        ctx.fillStyle = cg;
        ctx.fillRect(0, 0, width, height);

        // 1. Backdrop pattern (grid / hex / stars / clean)
        if (lk.backdrop === 'grid') {
          const step = 32;
          const xStart = (width * 0.5) % step;
          for (let x = xStart; x < width; x += step) {
            const major = Math.round((x - width * 0.5) / step) % 4 === 0;
            ctx.beginPath();
            ctx.moveTo(x, 0);
            ctx.lineTo(x, height);
            ctx.strokeStyle = rgba(baseRgb, major ? 0.055 : 0.024);
            ctx.lineWidth = 1;
            ctx.stroke();
          }
          const yStart = (height * 0.5) % step;
          for (let y = yStart; y < height; y += step) {
            const major = Math.round((y - height * 0.5) / step) % 4 === 0;
            ctx.beginPath();
            ctx.moveTo(0, y);
            ctx.lineTo(width, y);
            ctx.strokeStyle = rgba(baseRgb, major ? 0.055 : 0.024);
            ctx.lineWidth = 1;
            ctx.stroke();
          }
          // Major '+' crosshair ticks every 128px
          ctx.strokeStyle = rgba(baseRgb, 0.2);
          const x0 = (width * 0.5) % (step * 4);
          const y0 = (height * 0.5) % (step * 4);
          ctx.beginPath();
          for (let x = x0; x < width; x += step * 4) {
            for (let y = y0; y < height; y += step * 4) {
              ctx.moveTo(x - 3, y);
              ctx.lineTo(x + 3, y);
              ctx.moveTo(x, y - 3);
              ctx.lineTo(x, y + 3);
            }
          }
          ctx.stroke();
        } else if (lk.backdrop === 'hex') {
          const s = 22;
          const hh = s * Math.sqrt(3);
          ctx.strokeStyle = rgba(baseRgb, 0.048);
          ctx.lineWidth = 1;
          ctx.beginPath();
          let row = 0;
          for (let y = -hh; y < height + hh; y += hh * 0.5) {
            const ox = -s * 1.5 + (row % 2 ? s * 1.5 : 0);
            for (let x = ox; x < width + s * 3; x += s * 3) {
              for (let a = 0; a < 6; a++) {
                const ang = (a * Math.PI) / 3;
                const vx = x + s * Math.cos(ang);
                const vy = y + s * Math.sin(ang);
                if (a === 0) ctx.moveTo(vx, vy);
                else ctx.lineTo(vx, vy);
              }
              ctx.closePath();
            }
            row += 1;
          }
          ctx.stroke();
        } else if (lk.backdrop === 'stars') {
          for (const st of STARS) {
            const tw = motionMul > 0 ? 0.65 + 0.35 * Math.sin(phase * 1.1 + st.x * 20) : 1;
            ctx.beginPath();
            ctx.arc(st.x * width, st.y * height, st.r, 0, Math.PI * 2);
            ctx.fillStyle = rgba(st.isWhite ? [220, 248, 255] : baseRgb, st.a * tw);
            ctx.fill();
          }
        }

        // 2. Perspective Workshop Floor + Runway Lights (bottom 28%)
        if (lk.showFloor) {
          const hy = height * 0.72;
          const vy = height * 0.52;
          ctx.save();
          ctx.beginPath();
          ctx.rect(0, hy, width, height - hy);
          ctx.clip();

          for (let i = -12; i <= 12; i++) {
            const xBottom = width * 0.5 + i * width * 0.095;
            const xTop = width * 0.5 + (xBottom - width * 0.5) * 0.06;
            ctx.beginPath();
            ctx.moveTo(xTop, vy);
            ctx.lineTo(xBottom, height);
            ctx.strokeStyle = rgba(baseRgb, 0.09 * Math.max(0.15, 1 - Math.abs(i) / 14));
            ctx.lineWidth = 1;
            ctx.stroke();
          }
          let y = hy;
          let stepY = 5;
          while (y < height) {
            const k = (y - hy) / Math.max(1, height - hy);
            ctx.beginPath();
            ctx.moveTo(0, y);
            ctx.lineTo(width, y);
            ctx.strokeStyle = rgba(baseRgb, 0.03 + 0.085 * k);
            ctx.stroke();
            y += stepY;
            stepY *= 1.28;
          }

          // Twin runway guide lights
          for (const side of [-1, 1]) {
            for (let j = 3; j < 11; j++) {
              const t = j / 10;
              const rx = width * 0.5 + side * (width * 0.14 + t * t * width * 0.25);
              const ry = hy + (height - hy) * t * t;
              const rr = (0.7 + 1.3 * t) * 4;
              const rg = ctx.createRadialGradient(rx, ry, 0, rx, ry, rr);
              rg.addColorStop(0, rgba([220, 248, 255], 0.34 * (0.3 + t)));
              rg.addColorStop(0.4, rgba(baseRgb, 0.13 * (0.3 + t)));
              rg.addColorStop(1, rgba(baseRgb, 0));
              ctx.fillStyle = rg;
              ctx.beginPath();
              ctx.arc(rx, ry, rr, 0, Math.PI * 2);
              ctx.fill();
            }
          }
          ctx.restore();

          // Horizon glow line
          const hg = ctx.createLinearGradient(0, 0, width, 0);
          hg.addColorStop(0, rgba(baseRgb, 0));
          hg.addColorStop(0.5, rgba(baseRgb, 0.3));
          hg.addColorStop(1, rgba(baseRgb, 0));
          ctx.strokeStyle = hg;
          ctx.lineWidth = 1;
          ctx.beginPath();
          ctx.moveTo(0, hy);
          ctx.lineTo(width, hy);
          ctx.stroke();
        }

        // 3. Soft Bokeh Orbs (cool primary + subtle warm accents)
        for (const b of BOKEH) {
          const bx = b.x * width;
          const by = b.y * height;
          const col: [number, number, number] =
            b.kind === 'warm' ? [255, 204, 0] : b.kind === 'white' ? [216, 248, 255] : baseRgb;
          const bg = ctx.createRadialGradient(bx, by, 0, bx, by, b.r);
          bg.addColorStop(0, rgba(col, b.a * 0.42));
          bg.addColorStop(1, rgba(col, 0));
          ctx.fillStyle = bg;
          ctx.beginPath();
          ctx.arc(bx, by, b.r, 0, Math.PI * 2);
          ctx.fill();
        }

        // 4. Concentric Dashed Guide Circles around the centerpiece (1.32R / 1.62R / 2.05R)
        ctx.save();
        for (const [mult, alpha, dash] of [
          [1.32, 0.11, [3, 7]],
          [1.62, 0.065, [2, 9]],
          [2.05, 0.042, [2, 14]],
        ] as Array<[number, number, number[]]>) {
          ctx.beginPath();
          ctx.setLineDash(dash);
          ctx.arc(cx, cy, coreR * mult, 0, Math.PI * 2);
          ctx.strokeStyle = rgba(baseRgb, alpha);
          ctx.lineWidth = 1;
          ctx.stroke();
        }
        ctx.restore();

        // Fading horizontal crosshair rules
        for (const sgn of [-1, 1]) {
          const g = ctx.createLinearGradient(
            cx + sgn * coreR * 1.15,
            0,
            cx + sgn * coreR * 2.25,
            0
          );
          g.addColorStop(0, rgba(baseRgb, 0.18));
          g.addColorStop(1, rgba(baseRgb, 0));
          ctx.strokeStyle = g;
          ctx.lineWidth = 1;
          ctx.beginPath();
          ctx.moveTo(cx + sgn * coreR * 1.15, cy);
          ctx.lineTo(cx + sgn * coreR * 2.25, cy);
          ctx.stroke();
        }

        // 5. Panel-to-Core 45-degree Circuit Connector Traces + Traveling Pulses
        if (width >= 960) {
          for (let i = 0; i < traces.length; i++) {
            const pts = traces[i];
            ctx.beginPath();
            ctx.moveTo(pts[0][0], pts[0][1]);
            for (let k = 1; k < pts.length; k++) ctx.lineTo(pts[k][0], pts[k][1]);
            ctx.strokeStyle = rgba(baseRgb, 0.16);
            ctx.lineWidth = 1;
            ctx.stroke();

            for (const endIdx of [0, pts.length - 1]) {
              const [nx, ny] = pts[endIdx];
              ctx.beginPath();
              ctx.arc(nx, ny, 2.1, 0, Math.PI * 2);
              ctx.fillStyle = rgba(accRgb, 0.6);
              ctx.fill();
            }

            if (motionMul > 0) {
              const segLens: number[] = [];
              let total = 0;
              for (let k = 0; k < pts.length - 1; k++) {
                const len = Math.hypot(pts[k + 1][0] - pts[k][0], pts[k + 1][1] - pts[k][1]);
                segLens.push(len);
                total += len;
              }
              if (total > 1) {
                let dist = ((phase * 0.25 + i * 0.37) % 1) * total;
                for (let k = 0; k < segLens.length; k++) {
                  if (dist <= segLens[k] || k === segLens.length - 1) {
                    const f = segLens[k] > 0 ? dist / segLens[k] : 0;
                    const px = pts[k][0] + (pts[k + 1][0] - pts[k][0]) * f;
                    const py = pts[k][1] + (pts[k + 1][1] - pts[k][1]) * f;
                    ctx.beginPath();
                    ctx.arc(px, py, 2.3, 0, Math.PI * 2);
                    ctx.fillStyle = rgba(accRgb, 0.9);
                    ctx.fill();
                    break;
                  }
                  dist -= segLens[k];
                }
              }
            }
          }
        }

        // 6. Drifting Energy Motes & 3D Orbital Micro-Dots
        for (const m of MOTES) {
          const mx =
            (((m.x0 + phase * 0.008 * m.speed * Math.cos(m.phase)) % 1) + 1) % 1;
          const my =
            (((m.y0 - phase * 0.012 * m.speed) % 1) + 1) % 1;
          const a = 0.22 + 0.28 * Math.sin(phase * 1.4 + m.phase);
          ctx.beginPath();
          ctx.arc(mx * width, my * height, m.radius, 0, Math.PI * 2);
          ctx.fillStyle = rgba(m.isWhite ? [220, 248, 255] : baseRgb, a);
          ctx.fill();
        }

        for (const od of ORBITAL_DOTS) {
          const ang = od.phase + phase * od.speed * 0.55;
          const ox = cx + Math.cos(ang) * coreR * od.orbitR;
          const oy = cy + od.yOffset * coreR + Math.sin(ang) * coreR * 0.22;
          const depth = 0.5 + 0.5 * Math.sin(ang);
          ctx.beginPath();
          ctx.arc(ox, oy, 1.0 + depth * 1.3, 0, Math.PI * 2);
          ctx.fillStyle = rgba(accRgb, 0.16 + depth * 0.5);
          ctx.fill();
        }

        // 7. Vertical Edge Tick Rulers & Chamfered Outer Frame with Lit Corners
        ctx.strokeStyle = rgba(baseRgb, 0.18);
        ctx.lineWidth = 1;
        ctx.beginPath();
        let ry = height * 0.22;
        let idx = 0;
        while (ry < height * 0.78) {
          const ln = idx % 5 === 0 ? 7 : 3;
          ctx.moveTo(2, ry);
          ctx.lineTo(2 + ln, ry);
          ctx.moveTo(width - 2, ry);
          ctx.lineTo(width - 2 - ln, ry);
          ry += 10;
          idx += 1;
        }
        ctx.stroke();

        const m = 5;
        const cut = 14;
        const arm = 36;
        ctx.strokeStyle = rgba(baseRgb, 0.18);
        ctx.beginPath();
        ctx.moveTo(m + cut, m);
        ctx.lineTo(width - m - cut, m);
        ctx.lineTo(width - m, m + cut);
        ctx.lineTo(width - m, height - m - cut);
        ctx.lineTo(width - m - cut, height - m);
        ctx.lineTo(m + cut, height - m);
        ctx.lineTo(m, height - m - cut);
        ctx.lineTo(m, m + cut);
        ctx.closePath();
        ctx.stroke();

        ctx.strokeStyle = rgba(baseRgb, 0.85);
        ctx.lineWidth = 1.6;
        ctx.beginPath();
        for (const [sx, sy] of [
          [1, 1],
          [-1, 1],
          [1, -1],
          [-1, -1],
        ] as Array<[number, number]>) {
          const x0 = sx > 0 ? m : width - m;
          const y0 = sy > 0 ? m : height - m;
          ctx.moveTo(x0, y0 + sy * (cut + arm));
          ctx.lineTo(x0, y0 + sy * cut);
          ctx.lineTo(x0 + sx * cut, y0);
          ctx.lineTo(x0 + sx * (cut + arm * 0.75), y0);
        }
        ctx.stroke();

        // Crisp corner micro-label
        ctx.font = '600 9px Orbitron, Rajdhani, sans-serif';
        ctx.fillStyle = rgba(baseRgb, 0.55);
        ctx.fillText('VOICE INTERFACE', m + 22, m + 16);
      }

      if (motionMul > 0) {
        rafId = window.requestAnimationFrame(drawFrame);
      }
    };

    rafId = window.requestAnimationFrame(drawFrame);
    return () => {
      if (rafId !== null) window.cancelAnimationFrame(rafId);
      ro?.disconnect();
      window.removeEventListener('resize', resize);
      window.removeEventListener('mousemove', handlePointerMove);
    };
  }, [look.accent, look.backdrop, look.motion, look.showFloor]);

  return (
    <canvas
      ref={canvasRef}
      aria-hidden="true"
      className="absolute inset-0 w-full h-full pointer-events-none z-0"
    />
  );
};
