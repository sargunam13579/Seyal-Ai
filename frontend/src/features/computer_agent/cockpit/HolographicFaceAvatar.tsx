import React, { useEffect, useRef } from 'react';
import type { VoiceStateType } from '../../../context/VoiceContext';
import {
  HEAD_BROW,
  HEAD_EDGES,
  HEAD_FACE_COUNT,
  HEAD_FACE_GROUP,
  HEAD_FACES,
  HEAD_FADE,
  HEAD_JAW,
  HEAD_JAW_MAX,
  HEAD_JAW_PIVOT,
  HEAD_LANDMARKS,
  HEAD_LIPS,
  HEAD_LIP_CENTRE,
  HEAD_NORMALS,
  HEAD_SPAN,
  HEAD_VERTEX_COUNT,
  HEAD_VERTS,
} from './canonicalHeadData';

export type HoloFaceRenderStyle = 'hybrid' | 'point_cloud';

interface HolographicFaceAvatarProps {
  effectiveVoiceState: VoiceStateType;
  isListening: boolean;
  isSpeaking: boolean;
  isBusyThinking: boolean;
  isTaskExecuting: boolean;
  isMuted: boolean;
  statusLabel: string;
  renderStyle: HoloFaceRenderStyle;
  getLiveViseme?: () => { level: number; openness: number; width: number };
  getMicLevel?: () => number;
  accentRgb?: [number, number, number];
  onOrbClick: () => void;
}

const CAM_D = 4.6;
const TAU_OPEN = 0.022;
const TAU_SHUT = 0.012;
const TAU_REST = 0.055;
const TAU_SHAPE = 0.018;
const LIP_UP_RING = [
  ...HEAD_LANDMARKS.lips_in.slice(10),
  HEAD_LANDMARKS.lips_in[0],
];

function rate(dt: number, tau: number): number {
  return 1 - Math.exp(-Math.max(0, dt) / Math.max(0.001, tau));
}

function rgba(rgb: [number, number, number], a: number): string {
  return `rgba(${rgb[0]}, ${rgb[1]}, ${rgb[2]}, ${Math.max(0, Math.min(1, a)).toFixed(3)})`;
}

function blendHex(bg: [number, number, number], col: [number, number, number], frac: number): string {
  const f = Math.max(0, Math.min(1, frac));
  const r = Math.round(bg[0] + (col[0] - bg[0]) * f);
  const g = Math.round(bg[1] + (col[1] - bg[1]) * f);
  const b = Math.round(bg[2] + (col[2] - bg[2]) * f);
  return `rgb(${r},${g},${b})`;
}

const BG_RGB: [number, number, number] = [0, 6, 10];

function getColours(
  isSpeaking: boolean,
  isListening: boolean,
  isBusy: boolean,
  isMuted: boolean,
  accentRgb: [number, number, number] = [0, 212, 255]
): { primary: [number, number, number]; accent: [number, number, number]; statusCss: string } {
  if (isMuted) {
    return { primary: [255, 51, 102], accent: [255, 51, 102], statusCss: '#ff3366' };
  }
  if (isSpeaking) {
    return { primary: accentRgb, accent: [255, 107, 0], statusCss: '#ffb547' };
  }
  if (isBusy) {
    return { primary: accentRgb, accent: [255, 204, 0], statusCss: '#ffcc00' };
  }
  if (isListening) {
    return { primary: accentRgb, accent: [0, 255, 136], statusCss: '#00ff88' };
  }
  return { primary: accentRgb, accent: accentRgb, statusCss: '#00d4ff' };
}

export const HolographicFaceAvatar: React.FC<HolographicFaceAvatarProps> = ({
  effectiveVoiceState,
  isListening,
  isSpeaking,
  isBusyThinking,
  isTaskExecuting,
  isMuted,
  statusLabel,
  renderStyle,
  getLiveViseme,
  getMicLevel,
  accentRgb,
  onOrbClick,
}) => {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const stateRef = useRef({
    effectiveVoiceState,
    isListening,
    isSpeaking,
    isBusyThinking,
    isTaskExecuting,
    isMuted,
    renderStyle,
    getLiveViseme,
    getMicLevel,
    accentRgb,
  });
  const cursorRef = useRef({ x: 0, y: 0, tx: 0, ty: 0 });

  useEffect(() => {
    stateRef.current = {
      effectiveVoiceState,
      isListening,
      isSpeaking,
      isBusyThinking,
      isTaskExecuting,
      isMuted,
      renderStyle,
      getLiveViseme,
      getMicLevel,
      accentRgb,
    };
  }, [
    effectiveVoiceState,
    isListening,
    isSpeaking,
    isBusyThinking,
    isTaskExecuting,
    isMuted,
    renderStyle,
    getLiveViseme,
    getMicLevel,
    accentRgb,
  ]);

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

    const reducedMotion =
      typeof window !== 'undefined' &&
      typeof window.matchMedia === 'function' &&
      window.matchMedia('(prefers-reduced-motion: reduce)').matches;

    let W = 0;
    let H = 0;
    let rafId: number | null = null;

    const resize = () => {
      const parent = canvas.parentElement;
      const cw = Math.max(240, parent ? parent.clientWidth : 440);
      const ch = Math.max(260, parent ? parent.clientHeight : 480);
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      W = cw;
      H = ch;
      canvas.width = Math.round(cw * dpr);
      canvas.height = Math.round(ch * dpr);
      ctx?.setTransform(dpr, 0, 0, dpr, 0, 0);
    };
    resize();

    let ro: ResizeObserver | null = null;
    if (typeof ResizeObserver !== 'undefined' && canvas.parentElement) {
      ro = new ResizeObserver(resize);
      ro.observe(canvas.parentElement);
    }

    const onMouseMove = (e: MouseEvent) => {
      cursorRef.current.tx = Math.max(-1, Math.min(1, (e.clientX / Math.max(1, window.innerWidth) - 0.5) * 2));
      cursorRef.current.ty = Math.max(-1, Math.min(1, (e.clientY / Math.max(1, window.innerHeight) - 0.5) * 2));
    };
    window.addEventListener('mousemove', onMouseMove, { passive: true });

    // Reusable typed buffers (zero GC churn per frame)
    const vPos = new Float32Array(HEAD_VERTEX_COUNT * 3);
    const vNorm = new Float32Array(HEAD_VERTEX_COUNT * 3);
    const projX = new Float32Array(HEAD_VERTEX_COUNT);
    const projY = new Float32Array(HEAD_VERTEX_COUNT);
    const faceOrder = new Int32Array(HEAD_FACE_COUNT);
    const faceKey = new Float32Array(HEAD_FACE_COUNT);
    for (let i = 0; i < HEAD_FACE_COUNT; i++) faceOrder[i] = i;

    const edgeCount = HEAD_EDGES.length / 2;

    // Animation state
    let t = 0;
    let sway = 0;
    let yaw = 0;
    let pitch = 0;
    let mouth = 0;
    let vOpenSmooth = 1.0;
    let wide = 0;
    let vPeak = 0.18;
    let glow = 0;
    let scan = -1.6;
    let blink = 0;
    let blinkAt = 2.8 + Math.random() * 2.0;
    let ampSlow = 0;
    let expr = 0;
    let exprTgt = 0;
    let exprAt = 0;
    let brow = 0;
    let emph = 0;
    let gazeX = 0;
    let gazeY = 0;
    let gazeTgtX = 0;
    let gazeTgtY = 0;
    let gazeAt = 0;
    let biasX = 0;
    let biasY = 0;
    let biasTgtX = 0;
    let biasTgtY = 0;
    let biasAt = 0;
    let lids = 1.0;
    let browBias = 0;
    let lastTs = performance.now();

    const draw = (now: number) => {
      if (!ctx) return;
      if (document.hidden || W < 10 || H < 10) {
        lastTs = now;
        rafId = window.requestAnimationFrame(draw);
        return;
      }

      const dt = Math.max(0.001, Math.min(0.1, (now - lastTs) / 1000));
      lastTs = now;
      const s = stateRef.current;
      const isBusy = s.isBusyThinking || s.isTaskExecuting;
      const live = s.isSpeaking && !s.isMuted;

      if (!reducedMotion) {
        t += dt;
      }

      const vis = s.getLiveViseme ? s.getLiveViseme() : { level: 0, openness: 0, width: 0.5 };
      const amp = live ? Math.max(0, Math.min(1, vis.level)) : s.isListening && !s.isMuted ? 0.18 : 0;
      const vLevel = live ? vis.level : null;
      const vOpen = live ? vis.openness : null;
      const vWide = live ? (vis.width - 0.5) * 2 : 0; // -1 round .. +1 spread

      // Mouth physics (exact frame-rate-independent exponential jaw curve)
      if (vOpen === null) {
        vOpenSmooth = 1.0;
      } else {
        vOpenSmooth += (vOpen - vOpenSmooth) * rate(dt, TAU_SHAPE);
      }
      let drive = 0;
      if (vLevel !== null) {
        vPeak = Math.max(vLevel, vPeak - dt * 0.55);
        const ref = Math.max(0.18, vPeak);
        const q = (vLevel - 0.1 * ref) / (ref * 0.9);
        drive = Math.pow(Math.max(0, Math.min(1, q)), 0.85) * Math.pow(vOpenSmooth, 0.75);
      }
      const mouthTarget = live ? Math.min(1, drive) : 0;
      const mouthTau = mouthTarget > mouth ? TAU_OPEN : live ? TAU_SHUT : TAU_REST;
      mouth += (mouthTarget - mouth) * rate(dt, mouthTau);
      if (mouth < 0.002) mouth = 0;

      wide += ((live ? vWide : 0) - wide) * rate(dt, 0.025);
      glow += ((live ? 0.35 + amp * 0.65 : s.isListening && !s.isMuted ? 0.25 : 0.08) - glow) * rate(dt, 0.09);

      // Gentle integrated head sway + subtle cursor lean
      const cur = cursorRef.current;
      cur.x += (cur.tx - cur.x) * rate(dt, 0.24);
      cur.y += (cur.ty - cur.y) * rate(dt, 0.24);

      if (!reducedMotion) {
        const swaySpeed = (s.isMuted ? 0.55 : 1.0) * (live ? 1.25 : 1.0);
        sway += dt * swaySpeed;
        yaw = 0.22 * Math.sin(sway * 0.31) + 0.08 * Math.sin(sway * 0.73 + 1.3) + cur.x * 0.18;
        pitch = 0.055 * Math.sin(sway * 0.23 + 0.7) + 0.02 * Math.sin(sway * 0.61) - cur.y * 0.10;
      }

      // Syllable emphasis head nod
      emph += (mouth - emph) * rate(dt, mouth > emph ? 0.055 : 0.32);
      pitch -= emph * 0.028;
      yaw += 0.018 * Math.sin(t * 1.7) * emph;

      // Brows & expressions
      const env = live ? amp : 0;
      ampSlow += (env - ampSlow) * rate(dt, env > ampSlow ? 0.16 : 0.36);
      if (live) {
        if (t >= exprAt) {
          exprTgt = -0.35 + Math.random() * 1.35;
          exprAt = t + 1.1 + 2.0 * Math.random();
        }
      } else {
        exprTgt = 0;
        exprAt = t + 0.8;
      }
      expr += (exprTgt - expr) * 0.075;

      // State-driven gaze bias & eyelids
      let bBias = 0;
      let lidTgt = 1.0;
      if (isBusy) {
        if (t >= biasAt) {
          biasTgtX = (Math.random() < 0.5 ? -1 : 1) * (0.45 + Math.random() * 0.35);
          biasTgtY = 0.25 + Math.random() * 0.3;
          biasAt = t + 1.4 + 1.6 * Math.random();
        }
        bBias = -0.28;
        lidTgt = 0.94;
      } else if (s.isMuted) {
        biasTgtX = 0;
        biasTgtY = -0.22;
        bBias = -0.05;
        lidTgt = 0.28;
      } else {
        biasTgtX = 0;
        biasTgtY = 0;
        biasAt = 0;
        bBias = s.isListening ? 0.12 : 0;
        lidTgt = 1.0;
      }
      biasX += (biasTgtX - biasX) * 0.06;
      biasY += (biasTgtY - biasY) * 0.06;
      lids += (lidTgt - lids) * 0.08;
      browBias += (bBias - browBias) * 0.06;
      brow += (Math.max(-0.4, Math.min(1.2, 0.55 * ampSlow + 0.6 * expr + browBias)) - brow) * 0.2;

      // Saccades
      if (t >= gazeAt) {
        const reach = live ? 0.85 : isBusy ? 0.35 : 0.52;
        gazeTgtX = (Math.random() * 2 - 1) * reach;
        gazeTgtY = (Math.random() * 2 - 1) * reach * 0.55;
        gazeAt = t + (live ? 0.55 + 1.7 * Math.random() : isBusy ? 1.8 + 2.4 * Math.random() : 1.3 + 2.8 * Math.random());
      }
      gazeX += (gazeTgtX + biasX - gazeX + cur.x * 0.28) * 0.22;
      gazeY += (gazeTgtY + biasY - gazeY - cur.y * 0.18) * 0.22;

      // Natural blinking
      if (!s.isMuted && t >= blinkAt && blink === 0) {
        blink = 0.001;
      }
      if (blink > 0) {
        blink += dt / 0.16;
        if (blink >= 1) {
          blink = 0;
          blinkAt = t + 2.6 + Math.random() * 3.2;
        }
      }
      const blinkWave = blink > 0 ? Math.sin(blink * Math.PI) : 0;
      const eyeOpen = Math.max(0.04, lids * (1 - blinkWave));

      // Vertical holographic scan wave
      scan += dt * (isBusy ? 1.45 : live ? 0.95 : 0.48);
      if (scan > 1.5) scan = -1.6;

      // Pose vertices: brow lift + lip spread/round + jaw mandible pivot + head rotation
      const cyRot = Math.cos(yaw);
      const syRot = Math.sin(yaw);
      const cpRot = Math.cos(pitch);
      const spRot = Math.sin(pitch);

      const m00 = cyRot;
      const m02 = syRot;
      const m10 = spRot * syRot;
      const m11 = cpRot;
      const m12 = -spRot * cyRot;
      const m20 = -cpRot * syRot;
      const m21 = spRot;
      const m22 = cpRot * cyRot;

      const lipCx = HEAD_LIP_CENTRE[0];
      const lipCy = HEAD_LIP_CENTRE[1];
      const jawPx = HEAD_JAW_PIVOT[0];
      const jawPy = HEAD_JAW_PIVOT[1];
      const jawPz = HEAD_JAW_PIVOT[2];

      const spanHeight = HEAD_SPAN[0] - HEAD_SPAN[1];
      const bandTop = 10;
      const bandBot = H - 72;
      const bandH = Math.max(120, bandBot - bandTop);
      const r = Math.min(W * 0.34, bandH / (spanHeight + 0.08));
      const cx = W * 0.5;
      const cy = bandTop + (bandH - spanHeight * r) * 0.5 + r;

      for (let i = 0; i < HEAD_VERTEX_COUNT; i++) {
        const i3 = i * 3;
        let x = HEAD_VERTS[i3];
        let y = HEAD_VERTS[i3 + 1];
        let z = HEAD_VERTS[i3 + 2];

        // Brow ridge displacement (moves real skin/mesh!)
        const bw = HEAD_BROW[i];
        if (bw > 0.001 && Math.abs(brow) > 0.001) {
          y += bw * brow * 0.052;
        }

        // Lip spread / round deformation
        const lw = HEAD_LIPS[i];
        if (lw > 0.001 && Math.abs(wide) > 0.001) {
          x += (x - lipCx) * lw * wide * 0.24;
          z += lw * Math.max(0, -wide) * 0.048;
          y += (y - lipCy) * lw * Math.max(0, -wide) * -0.1;
        }

        // Jaw drop around real mandible hinge
        const jw = HEAD_JAW[i];
        if (jw > 0.001 && mouth > 0.004) {
          const ang = jw * (mouth * HEAD_JAW_MAX);
          const ca = Math.cos(ang);
          const sa = Math.sin(ang);
          const dy = y - jawPy;
          const dz = z - jawPz;
          x = x - jawPx + jawPx;
          y = jawPy + dy * ca - dz * sa;
          z = jawPz + dy * sa + dz * ca;
        }

        // Rotate vertex
        const rx = x * m00 + z * m02;
        const ry = x * m10 + y * m11 + z * m12;
        const rz = x * m20 + y * m21 + z * m22;
        vPos[i3] = rx;
        vPos[i3 + 1] = ry;
        vPos[i3 + 2] = rz;

        // Rotate normal
        const nx = HEAD_NORMALS[i3];
        const ny = HEAD_NORMALS[i3 + 1];
        const nz = HEAD_NORMALS[i3 + 2];
        vNorm[i3] = nx * m00 + nz * m02;
        vNorm[i3 + 1] = nx * m10 + ny * m11 + nz * m12;
        vNorm[i3 + 2] = nx * m20 + ny * m21 + nz * m22;

        // Perspective project
        const denom = Math.max(0.35, CAM_D - rz);
        const k = (CAM_D / denom) * r;
        projX[i] = cx + rx * k;
        projY[i] = cy - ry * k;
      }

      const { primary, accent } = getColours(s.isSpeaking, s.isListening, isBusy, s.isMuted, s.accentRgb);
      ctx.clearRect(0, 0, W, H);

      // 1. Soft holographic aura behind the head
      const auraR = r * 1.95;
      const auraGrad = ctx.createRadialGradient(cx, cy, 0, cx, cy, auraR);
      auraGrad.addColorStop(0, rgba(primary, 0.14 + 0.24 * glow));
      auraGrad.addColorStop(0.4, rgba(primary, 0.08 + 0.14 * glow));
      auraGrad.addColorStop(1, rgba(primary, 0));
      ctx.fillStyle = auraGrad;
      ctx.beginPath();
      ctx.arc(cx, cy, auraR, 0, Math.PI * 2);
      ctx.fill();

      const dotMode = s.renderStyle === 'point_cloud';

      // 2. Lit Volume Surface Shading (Hologram mode only)
      if (!dotMode) {
        let visCount = 0;
        for (let f = 0; f < HEAD_FACE_COUNT; f++) {
          const f3 = f * 3;
          const a = HEAD_FACES[f3];
          const b = HEAD_FACES[f3 + 1];
          const c = HEAD_FACES[f3 + 2];
          const a3 = a * 3;
          const b3 = b * 3;
          const c3 = c * 3;

          // Flat per-triangle normal (keeps nose, lips & brow relief crisp!)
          const ux = vPos[b3] - vPos[a3];
          const uy = vPos[b3 + 1] - vPos[a3 + 1];
          const uz = vPos[b3 + 2] - vPos[a3 + 2];
          const wx = vPos[c3] - vPos[a3];
          const wy = vPos[c3 + 1] - vPos[a3 + 1];
          const wz = vPos[c3 + 2] - vPos[a3 + 2];

          let fnx = uy * wz - uz * wy;
          let fny = uz * wx - ux * wz;
          let fnz = ux * wy - uy * wx;
          const len = Math.hypot(fnx, fny, fnz) || 1e-9;
          fnx /= len;
          fny /= len;
          fnz /= len;

          // Agree with vertex outward normal
          const refDot =
            fnx * (vNorm[a3] + vNorm[b3] + vNorm[c3]) +
            fny * (vNorm[a3 + 1] + vNorm[b3 + 1] + vNorm[c3 + 1]) +
            fnz * (vNorm[a3 + 2] + vNorm[b3 + 2] + vNorm[c3 + 2]);
          if (refDot < 0) {
            fnx = -fnx;
            fny = -fny;
            fnz = -fnz;
          }

          const area = Math.abs(
            (projX[b] - projX[a]) * (projY[c] - projY[a]) -
              (projX[c] - projX[a]) * (projY[b] - projY[a])
          );
          if (fnz <= 0.015 || area <= 2.0) {
            faceKey[f] = -999999;
            continue;
          }
          const avgZ = (vPos[a3 + 2] + vPos[b3 + 2] + vPos[c3 + 2]) / 3;
          faceKey[f] = HEAD_FACE_GROUP[f] * 1000 + avgZ;
          faceOrder[visCount++] = f;
        }

        // Sort neck facets before head facets, far-to-near within each group
        const sorted = faceOrder.subarray(0, visCount);
        sorted.sort((i, j) => faceKey[i] - faceKey[j]);

        for (let idx = 0; idx < visCount; idx++) {
          const f = sorted[idx];
          const f3 = f * 3;
          const a = HEAD_FACES[f3];
          const b = HEAD_FACES[f3 + 1];
          const c = HEAD_FACES[f3 + 2];
          const a3 = a * 3;
          const b3 = b * 3;
          const c3 = c * 3;

          const ux = vPos[b3] - vPos[a3];
          const uy = vPos[b3 + 1] - vPos[a3 + 1];
          const uz = vPos[b3 + 2] - vPos[a3 + 2];
          const wx = vPos[c3] - vPos[a3];
          const wy = vPos[c3 + 1] - vPos[a3 + 1];
          const wz = vPos[c3 + 2] - vPos[a3 + 2];

          let fnx = uy * wz - uz * wy;
          let fny = uz * wx - ux * wz;
          let fnz = ux * wy - uy * wx;
          const len = Math.hypot(fnx, fny, fnz) || 1e-9;
          fnx /= len;
          fny /= len;
          fnz /= len;
          const refDot =
            fnx * (vNorm[a3] + vNorm[b3] + vNorm[c3]) +
            fny * (vNorm[a3 + 1] + vNorm[b3 + 1] + vNorm[c3 + 1]) +
            fnz * (vNorm[a3 + 2] + vNorm[b3 + 2] + vNorm[c3 + 2]);
          if (refDot < 0) {
            fnx = -fnx;
            fny = -fny;
            fnz = -fnz;
          }

          const fres = Math.pow(Math.max(0, 1 - fnz), 1.7);
          const lam = Math.max(0, Math.min(1, fnx * -0.55 + fny * 0.5 + fnz * 0.52));
          let bright = 0.24 + 0.2 * fres + 0.66 * Math.pow(lam, 1.05);
          bright *= (HEAD_FADE[a] + HEAD_FADE[b] + HEAD_FADE[c]) / 3;
          bright *= 0.82 + 0.28 * glow;

          ctx.fillStyle = blendHex(BG_RGB, primary, bright);
          ctx.beginPath();
          ctx.moveTo(projX[a], projY[a]);
          ctx.lineTo(projX[b], projY[b]);
          ctx.lineTo(projX[c], projY[c]);
          ctx.closePath();
          ctx.fill();
        }

        // 3. Razor-thin Fresnel Wireframe Lattice + Energy Scan Sweep
        ctx.lineWidth = 0.85;
        for (let e = 0; e < edgeCount; e++) {
          const a = HEAD_EDGES[e * 2];
          const b = HEAD_EDGES[e * 2 + 1];
          const nza = vNorm[a * 3 + 2];
          const nzb = vNorm[b * 3 + 2];
          const nz = (nza + nzb) * 0.5;
          if (nz < -0.05) continue;

          const fres = Math.pow(Math.abs(1 - Math.abs(nz)), 1.5);
          const yMid = (vPos[a * 3 + 1] + vPos[b * 3 + 1]) * 0.5;
          const scanBoost = 0.34 * Math.exp(-Math.pow((yMid - scan) / 0.13, 2));
          const fade = (HEAD_FADE[a] + HEAD_FADE[b]) * 0.5;
          const alpha = (0.09 + 0.36 * fres + scanBoost) * fade * (0.78 + 0.42 * glow);
          if (alpha < 0.05) continue;

          ctx.strokeStyle = rgba(primary, Math.min(0.85, alpha));
          ctx.beginPath();
          ctx.moveTo(projX[a], projY[a]);
          ctx.lineTo(projX[b], projY[b]);
          ctx.stroke();
        }
      } else {
        // Pure 3D Glowing Point Cloud Mode (all 810 real vertices)
        for (let i = 0; i < HEAD_VERTEX_COUNT; i++) {
          const i3 = i * 3;
          const z = vPos[i3 + 2];
          const y = vPos[i3 + 1];
          const depth = Math.max(0, Math.min(1, (z + 0.8) / 1.65));
          const scanBoost = 0.42 * Math.exp(-Math.pow((y - scan) / 0.14, 2));
          const rad = 0.85 + 1.35 * depth + (scanBoost > 0.15 ? 0.4 : 0);
          const alpha = (0.18 + 0.72 * depth + scanBoost) * HEAD_FADE[i];
          ctx.fillStyle = rgba(scanBoost > 0.18 || depth > 0.72 ? accent : primary, Math.min(1, alpha));
          ctx.beginPath();
          ctx.arc(projX[i], projY[i], rad, 0, Math.PI * 2);
          ctx.fill();
        }
      }

      // 4. Real MediaPipe Facial Landmark Features (Eyes, Brows, Articulated Mouth)
      const faceWeight = Math.pow(Math.max(0, Math.cos(yaw) * Math.cos(pitch)), 2);
      if (faceWeight > 0.02) {
        // Eyes
        for (const key of ['eye_l', 'eye_r'] as const) {
          const ring = HEAD_LANDMARKS[key];
          let sumY = 0;
          let minX = Infinity;
          let maxX = -Infinity;
          let minY = Infinity;
          let maxY = -Infinity;
          for (const vi of ring) {
            sumY += projY[vi];
            if (projX[vi] < minX) minX = projX[vi];
            if (projX[vi] > maxX) maxX = projX[vi];
          }
          const midY = sumY / ring.length;
          ctx.beginPath();
          ring.forEach((vi, idx) => {
            const ey = midY + (projY[vi] - midY) * eyeOpen;
            if (ey < minY) minY = ey;
            if (ey > maxY) maxY = ey;
            if (idx === 0) ctx.moveTo(projX[vi], ey);
            else ctx.lineTo(projX[vi], ey);
          });
          ctx.closePath();
          ctx.fillStyle = blendHex(BG_RGB, primary, 0.09);
          ctx.fill();
          ctx.strokeStyle = rgba(primary, 0.82 * faceWeight);
          ctx.lineWidth = 1.3;
          ctx.stroke();

          if (eyeOpen > 0.32) {
            const bw = maxX - minX;
            const bh = maxY - minY;
            const ecx = (minX + maxX) * 0.5 + gazeX * bw * 0.16;
            const ecy = (minY + maxY) * 0.5 + gazeY * bh * 0.2;
            const ir = Math.min(bh * 0.62, bw * 0.21);

            ctx.fillStyle = rgba(accent, (0.3 + 0.25 * glow) * faceWeight * eyeOpen);
            ctx.beginPath();
            ctx.ellipse(ecx, ecy, ir, ir * eyeOpen, 0, 0, Math.PI * 2);
            ctx.fill();

            ctx.fillStyle = rgba(accent, 0.96 * faceWeight * eyeOpen);
            ctx.beginPath();
            ctx.ellipse(ecx, ecy, ir * 0.42, ir * 0.42 * eyeOpen, 0, 0, Math.PI * 2);
            ctx.fill();
          }
        }

        // Brows
        ctx.strokeStyle = rgba(primary, 0.6 * faceWeight);
        ctx.lineWidth = 1.7;
        for (const key of ['brow_l', 'brow_r'] as const) {
          const ring = HEAD_LANDMARKS[key];
          ctx.beginPath();
          ring.forEach((vi, idx) => {
            if (idx === 0) ctx.moveTo(projX[vi], projY[vi]);
            else ctx.lineTo(projX[vi], projY[vi]);
          });
          ctx.stroke();
        }

        // Articulated Mouth Cavity + Upper Teeth Strip + Lip Outlines
        const lipsIn = HEAD_LANDMARKS.lips_in;
        const lipsOut = HEAD_LANDMARKS.lips_out;

        if (mouth > 0.04) {
          ctx.beginPath();
          lipsIn.forEach((vi, idx) => {
            if (idx === 0) ctx.moveTo(projX[vi], projY[vi]);
            else ctx.lineTo(projX[vi], projY[vi]);
          });
          ctx.closePath();
          ctx.fillStyle = blendHex(BG_RGB, primary, 0.05);
          ctx.fill();

          if (mouth > 0.14) {
            ctx.beginPath();
            LIP_UP_RING.forEach((vi, idx) => {
              if (idx === 0) ctx.moveTo(projX[vi], projY[vi]);
              else ctx.lineTo(projX[vi], projY[vi]);
            });
            ctx.strokeStyle = rgba([220, 250, 255], Math.min(0.75, (mouth - 0.1) * 1.4) * faceWeight);
            ctx.lineWidth = Math.max(1.5, Math.min(3.0, r * 0.025));
            ctx.stroke();
          }
        }

        ctx.beginPath();
        lipsOut.forEach((vi, idx) => {
          if (idx === 0) ctx.moveTo(projX[vi], projY[vi]);
          else ctx.lineTo(projX[vi], projY[vi]);
        });
        ctx.closePath();
        ctx.strokeStyle = rgba(primary, 0.72 * faceWeight);
        ctx.lineWidth = 1.15;
        ctx.stroke();

        ctx.beginPath();
        lipsIn.forEach((vi, idx) => {
          if (idx === 0) ctx.moveTo(projX[vi], projY[vi]);
          else ctx.lineTo(projX[vi], projY[vi]);
        });
        ctx.closePath();
        ctx.strokeStyle = rgba(accent, (0.45 + 0.45 * glow) * faceWeight);
        ctx.lineWidth = 1.0;
        ctx.stroke();
      }

      // 5. Clean Bracketed Status Line + Glowing Oscilloscope Wave below the head
      const statusY = H - 54;
      const userMic = !s.isMuted && !live && s.getMicLevel ? Math.max(0, Math.min(1, s.getMicLevel())) : 0;
      const waveAmp = live ? amp : Math.max(amp, userMic);
      const userTalking = !live && userMic > 0.05;
      const textCol = userTalking
        ? ([0, 255, 136] as [number, number, number])
        : getColours(s.isSpeaking, s.isListening, isBusy, s.isMuted, s.accentRgb).accent;
      ctx.font = '600 12px Orbitron, Rajdhani, sans-serif';
      ctx.textAlign = 'center';
      ctx.textBaseline = 'middle';
      const labelUpper = (s.isMuted ? 'MUTED' : s.isSpeaking ? 'SPEAKING' : isBusy ? 'THINKING' : s.isListening ? 'LISTENING' : 'READY').toUpperCase();
      const tw = ctx.measureText(labelUpper).width + labelUpper.length * 4;
      ctx.fillStyle = rgba(textCol, 0.95);
      ctx.save();
      ctx.letterSpacing = '4px';
      ctx.fillText(labelUpper, cx, statusY);
      ctx.restore();

      // Brackets & fading horizontal wings
      const bx = tw * 0.5 + 18;
      ctx.strokeStyle = rgba(textCol, 0.8);
      ctx.lineWidth = 1.4;
      for (const sgn of [-1, 1]) {
        const x = cx + sgn * bx;
        ctx.beginPath();
        ctx.moveTo(x, statusY - 9);
        ctx.lineTo(x, statusY + 9);
        ctx.moveTo(x, statusY - 9);
        ctx.lineTo(x - sgn * 6, statusY - 9);
        ctx.moveTo(x, statusY + 9);
        ctx.lineTo(x - sgn * 6, statusY + 9);
        ctx.stroke();

        const wingGrad = ctx.createLinearGradient(x + sgn * 8, 0, x + sgn * 120, 0);
        wingGrad.addColorStop(0, rgba(textCol, 0.55));
        wingGrad.addColorStop(1, rgba(textCol, 0));
        ctx.strokeStyle = wingGrad;
        ctx.lineWidth = 1;
        ctx.beginPath();
        ctx.moveTo(x + sgn * 8, statusY);
        ctx.lineTo(x + sgn * 120, statusY);
        ctx.stroke();
        ctx.strokeStyle = rgba(textCol, 0.8);
        ctx.lineWidth = 1.4;
      }

      // Multi-harmonic glowing oscilloscope wave
      const waveY = H - 22;
      const span = Math.min(W * 0.72, 420);
      const segs = 100;
      ctx.beginPath();
      for (let i = 0; i <= segs; i++) {
        const u = i / segs;
        const envW = Math.pow(Math.sin(u * Math.PI), 1.5);
        const wx = cx - span * 0.5 + u * span;
        const yv = s.isMuted
          ? 0
          : envW *
            (1.6 + waveAmp * 26 + (s.isListening ? 2.5 : 0)) *
            (Math.sin(u * 23 + t * 7) * 0.55 +
              Math.sin(u * 41 - t * 11) * 0.3 +
              Math.sin(u * 9 + t * 3) * 0.15);
        if (i === 0) ctx.moveTo(wx, waveY - yv);
        else ctx.lineTo(wx, waveY - yv);
      }
      ctx.strokeStyle = rgba(waveAmp > 0.05 || s.isMuted ? textCol : primary, 0.18);
      ctx.lineWidth = 5;
      ctx.stroke();
      ctx.strokeStyle = rgba(waveAmp > 0.05 || s.isMuted ? textCol : primary, 0.92);
      ctx.lineWidth = 1.5;
      ctx.stroke();

      if (!reducedMotion) {
        rafId = window.requestAnimationFrame(draw);
      }
    };

    rafId = window.requestAnimationFrame(draw);
    return () => {
      if (rafId !== null) window.cancelAnimationFrame(rafId);
      ro?.disconnect();
      window.removeEventListener('mousemove', onMouseMove);
    };
  }, []);

  return (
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
      title={`${statusLabel} — click Seyal AI to talk or interrupt`}
      className="relative w-full h-full max-w-[540px] max-h-[560px] flex items-center justify-center focus:outline-none cursor-pointer bg-transparent border-0 p-0"
    >
      <canvas
        ref={canvasRef}
        aria-hidden="true"
        className="w-full h-full pointer-events-none"
      />
    </button>
  );
};
