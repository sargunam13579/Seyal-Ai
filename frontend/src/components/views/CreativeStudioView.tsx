import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  Box,
  Image as ImageIcon,
  Code2,
  Sparkles,
  Download,
  Copy,
  Check,
  Upload,
  RefreshCw,
  AlertCircle,
  Play,
  RotateCw,
  Layers,
} from 'lucide-react';
import { api } from '../../services/api';
import { useVoice } from '../../context/VoiceContext';
import { ArcReactor3DCanvas } from './ArcReactor3DCanvas';
import type {
  BlenderScriptResponse,
  CreativeStatusResponse,
  ImageGenResponse,
  MeshResultResponse,
} from '../../services/api/creative';

type StudioTab = '3d' | 'image' | 'blender';

const MESH_PRESETS = [
  { id: 'arc_reactor', label: 'Arc Reactor' },
  { id: 'cyber_drone', label: 'Cyber Drone' },
  { id: 'hologram_crystal', label: 'Hologram Crystal' },
  { id: 'mech_cube', label: 'Mech Cube' },
  { id: 'geodesic_sphere', label: 'Geodesic Sphere' },
  { id: 'torus_knot', label: 'Torus Knot' },
];

const IMAGE_STYLES = [
  { id: 'cyberpunk_hud', label: 'Seyal AI Cyan HUD' },
  { id: '3d_render', label: '3D Octane Render' },
  { id: 'photorealistic', label: 'Photorealistic' },
  { id: 'anime', label: 'Anime Art' },
  { id: 'minimal_logo', label: 'Minimal Logo' },
];

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

function formatErr(err: unknown, fallback: string): string {
  const e = err as { code?: string; response?: { data?: { detail?: string } }; message?: string };
  const detail = e?.response?.data?.detail || e?.message || fallback;
  if (e?.code === 'ECONNABORTED' || /timeout/i.test(String(detail))) {
    return 'Request timed out — check backend server responsiveness.';
  }
  return String(detail);
}

export const CreativeStudioView: React.FC = () => {
  const { voiceState, speakText } = useVoice();

  const [tab, setTab] = useState<StudioTab>('3d');
  const [status, setStatus] = useState<CreativeStatusResponse | null>(null);
  const [statusLoading, setStatusLoading] = useState<boolean>(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [copiedKey, setCopiedKey] = useState<string | null>(null);

  // 3D Arc Reactor & Mesh Studio state
  const [wireframe, setWireframe] = useState<boolean>(false);
  const [autoRotate, setAutoRotate] = useState<boolean>(true);
  const [viewMode, setViewMode] = useState<'reactor' | 'glb'>('reactor');
  const [glbBlobUrl, setGlbBlobUrl] = useState<string | null>(null);

  const [preset, setPreset] = useState<string>('arc_reactor');
  const [meshFormat, setMeshFormat] = useState<'glb' | 'obj' | 'stl'>('glb');
  const [meshScale, setMeshScale] = useState<number>(1.0);
  const [meshDetail, setMeshDetail] = useState<number>(32);
  const [meshBusy, setMeshBusy] = useState<boolean>(false);
  const [meshResult, setMeshResult] = useState<MeshResultResponse | null>(null);
  const convMeshRef = useRef<HTMLInputElement | null>(null);

  // AI Image Studio state
  const [imgPrompt, setImgPrompt] = useState<string>('');
  const [imgStyle, setImgStyle] = useState<string>('cyberpunk_hud');
  const [imgAspect, setImgAspect] = useState<'1:1' | '16:9' | '9:16'>('1:1');
  const [imgBusy, setImgBusy] = useState<boolean>(false);
  const [imgResult, setImgResult] = useState<ImageGenResponse | null>(null);
  const [editFilter, setEditFilter] = useState<'upscale_2x' | 'sharpen' | 'cyber_cyan' | 'grayscale' | 'none'>('cyber_cyan');
  const [editFormat, setEditFormat] = useState<'png' | 'jpg' | 'webp'>('png');
  const editFileRef = useRef<HTMLInputElement | null>(null);

  // Blender bpy Studio state
  const [bpyPreset, setBpyPreset] = useState<string>('arc_reactor');
  const [bpyPrompt, setBpyPrompt] = useState<string>('');
  const [bpyUseAi, setBpyUseAi] = useState<boolean>(true);
  const [bpyBusy, setBpyBusy] = useState<boolean>(false);
  const [bpyResult, setBpyResult] = useState<BlenderScriptResponse | null>(null);

  const isMountedRef = useRef<boolean>(true);
  const glbUrlRef = useRef<string | null>(null);

  const setGlbUrlSafe = useCallback((url: string | null) => {
    if (glbUrlRef.current) URL.revokeObjectURL(glbUrlRef.current);
    glbUrlRef.current = url;
    setGlbBlobUrl(url);
  }, []);

  const fetchStatus = useCallback(async () => {
    setStatusLoading(true);
    try {
      const info = await api.getCreativeStatus();
      if (isMountedRef.current) {
        setStatus(info);
        setStatusLoading(false);
      }
    } catch {
      if (isMountedRef.current) setStatusLoading(false);
    }
  }, []);

  useEffect(() => {
    isMountedRef.current = true;
    void fetchStatus();
    return () => {
      isMountedRef.current = false;
      if (glbUrlRef.current) URL.revokeObjectURL(glbUrlRef.current);
    };
  }, [fetchStatus]);

  const handleGenerateMesh = async () => {
    setMeshBusy(true);
    setErrorMsg(null);
    try {
      const res = await api.generate3DMesh({
        preset,
        format: meshFormat,
        scale: meshScale,
        detail: meshDetail,
      });
      if (!isMountedRef.current) return;
      setMeshResult(res);
      void fetchStatus();
      if (res.format === 'glb') {
        const blob = await api.fetchCreativeAssetBlob('meshes', res.filename);
        if (isMountedRef.current) {
          setGlbUrlSafe(URL.createObjectURL(blob));
          setViewMode('glb');
        }
      }
    } catch (err: unknown) {
      if (isMountedRef.current) setErrorMsg(formatErr(err, '3D mesh generation failed.'));
    } finally {
      if (isMountedRef.current) setMeshBusy(false);
    }
  };

  const handleConvertMesh = async (ev: React.ChangeEvent<HTMLInputElement>) => {
    const file = ev.target.files?.[0];
    ev.target.value = '';
    if (!file) return;
    setMeshBusy(true);
    setErrorMsg(null);
    try {
      const res = await api.convert3DMesh(file, meshFormat);
      if (!isMountedRef.current) return;
      setMeshResult(res);
      void fetchStatus();
      if (res.format === 'glb') {
        const blob = await api.fetchCreativeAssetBlob('meshes', res.filename);
        if (isMountedRef.current) {
          setGlbUrlSafe(URL.createObjectURL(blob));
          setViewMode('glb');
        }
      }
    } catch (err: unknown) {
      if (isMountedRef.current) setErrorMsg(formatErr(err, 'Mesh conversion failed.'));
    } finally {
      if (isMountedRef.current) setMeshBusy(false);
    }
  };

  const handleGenerateImage = async () => {
    if (!imgPrompt.trim()) {
      setErrorMsg('Enter an image prompt first.');
      return;
    }
    setImgBusy(true);
    setErrorMsg(null);
    try {
      const res = await api.generateAIImage({
        prompt: imgPrompt.trim(),
        style: imgStyle,
        aspect_ratio: imgAspect,
      });
      if (!isMountedRef.current) return;
      setImgResult(res);
      void fetchStatus();
      void speakText('Image generated and saved.');
    } catch (err: unknown) {
      if (isMountedRef.current) setErrorMsg(formatErr(err, 'AI image generation failed.'));
    } finally {
      if (isMountedRef.current) setImgBusy(false);
    }
  };

  const handleEditUpload = async (ev: React.ChangeEvent<HTMLInputElement>) => {
    const file = ev.target.files?.[0];
    ev.target.value = '';
    if (!file) return;
    setImgBusy(true);
    setErrorMsg(null);
    try {
      const res = await api.editImage(file, editFilter, editFormat);
      if (isMountedRef.current) {
        setImgResult(res);
        void fetchStatus();
      }
    } catch (err: unknown) {
      if (isMountedRef.current) setErrorMsg(formatErr(err, 'Image editing failed.'));
    } finally {
      if (isMountedRef.current) setImgBusy(false);
    }
  };

  const handleGenerateBlender = async (execute = false) => {
    setBpyBusy(true);
    setErrorMsg(null);
    try {
      const res = await api.generateBlenderScript({
        prompt: bpyPrompt.trim(),
        preset: bpyPreset,
        use_ai: bpyUseAi,
        execute_in_blender: execute,
      });
      if (isMountedRef.current) {
        setBpyResult(res);
        void fetchStatus();
      }
    } catch (err: unknown) {
      if (isMountedRef.current) setErrorMsg(formatErr(err, 'Blender script generation failed.'));
    } finally {
      if (isMountedRef.current) setBpyBusy(false);
    }
  };

  const handleCopy = async (text: string, key: string) => {
    try {
      await navigator.clipboard.writeText(text);
      setCopiedKey(key);
      window.setTimeout(() => setCopiedKey(null), 1500);
    } catch {
      // ignore
    }
  };

  return (
    <div className="space-y-4">
      {/* Header Banner */}
      <div className="glass-panel p-4 border border-cyan-500/25 bg-slate-950/70 rounded-2xl flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <div className="w-10 h-10 rounded-xl bg-cyan-500/15 border border-cyan-400/40 flex items-center justify-center shadow-[0_0_20px_rgba(34,211,238,0.2)]">
            <Box className="w-5 h-5 text-cyan-300" />
          </div>
          <div>
            <h2 className="font-display text-lg font-bold tracking-wider text-white">
              3D Arc Reactor &amp; <span className="text-cyan-400">Creative Studio</span>
            </h2>
            <p className="text-xs text-slate-400 font-mono">
              Three.js WebGL HUD · Trimesh GLB/OBJ/STL · Gemini Image Gen · Blender bpy Studio
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-1.5 text-[10px] font-mono">
          {!status && !statusLoading ? (
            <>
              <span className="px-2.5 py-1 rounded-full border bg-amber-950/60 border-amber-500/40 text-amber-300">
                BACKEND: UNREACHABLE
              </span>
              <button
                type="button"
                onClick={() => void fetchStatus()}
                className="px-2.5 py-1 rounded-full border bg-slate-900 border-cyan-500/40 text-cyan-300 flex items-center gap-1 cursor-pointer"
              >
                <RefreshCw className="w-3 h-3" /> Retry
              </button>
            </>
          ) : (
            <>
              {[
                { label: 'TRIMESH', ok: status ? status.trimesh_available : null },
                { label: 'GEMINI IMG', ok: status ? status.gemini_image_available : null },
                { label: 'BLENDER', ok: status ? status.blender_installed : null, soft: true },
                { label: 'PERM', ok: status ? status.file_permission.granted : null },
              ].map((pill) => (
                <span
                  key={pill.label}
                  className={`px-2 py-1 rounded-full border ${
                    pill.ok === null
                      ? 'bg-slate-900 border-slate-700 text-slate-400'
                      : pill.ok
                        ? 'bg-emerald-950/50 border-emerald-500/40 text-emerald-300'
                        : pill.soft
                          ? 'bg-slate-900 border-slate-700 text-slate-400'
                          : 'bg-rose-950/50 border-rose-500/40 text-rose-300'
                  }`}
                >
                  {pill.label}:{' '}
                  {pill.ok === null ? '...' : pill.ok ? 'OK' : pill.soft ? 'SCRIPT ONLY' : 'OFF'}
                </span>
              ))}
            </>
          )}
        </div>
      </div>

      {/* Tabs */}
      <div className="flex flex-wrap gap-2">
        {[
          { id: '3d', label: '3D Arc Reactor & Mesh', icon: Box },
          { id: 'image', label: 'AI Image Gen & Editor', icon: ImageIcon },
          { id: 'blender', label: 'Blender bpy & Assets', icon: Code2 },
        ].map((item) => {
          const Icon = item.icon;
          const active = tab === item.id;
          return (
            <button
              key={item.id}
              type="button"
              onClick={() => setTab(item.id as StudioTab)}
              className={`px-4 py-2 rounded-xl text-xs font-semibold flex items-center gap-1.5 border transition-all cursor-pointer ${
                active
                  ? 'bg-cyan-500/20 border-cyan-400/60 text-cyan-200'
                  : 'bg-slate-950/70 border-slate-800 text-slate-300'
              }`}
            >
              <Icon className="w-3.5 h-3.5" />
              {item.label}
            </button>
          );
        })}
      </div>

      {errorMsg && (
        <div className="rounded-xl border border-rose-500/40 bg-rose-950/40 px-4 py-2.5 text-xs text-rose-200 flex items-center gap-2">
          <AlertCircle className="w-4 h-4 shrink-0 text-rose-400" />
          <span>{errorMsg}</span>
        </div>
      )}

      {/* TAB 1: 3D ARC REACTOR & MESH STUDIO */}
      {tab === '3d' && (
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
          <div className="lg:col-span-2 glass-panel rounded-2xl border border-cyan-500/25 bg-slate-950/80 overflow-hidden">
            <div className="px-4 py-2.5 border-b border-slate-800 flex flex-wrap items-center justify-between gap-2 bg-slate-950/90">
              <div className="flex items-center gap-2 text-xs">
                <button
                  type="button"
                  onClick={() => setViewMode('reactor')}
                  className={`px-2.5 py-1 rounded-lg border cursor-pointer ${
                    viewMode === 'reactor'
                      ? 'bg-cyan-500/20 border-cyan-400 text-cyan-200'
                      : 'bg-slate-900 border-slate-700 text-slate-400'
                  }`}
                >
                  Arc Reactor HUD
                </button>
                <button
                  type="button"
                  disabled={!glbBlobUrl}
                  onClick={() => setViewMode('glb')}
                  className={`px-2.5 py-1 rounded-lg border cursor-pointer disabled:opacity-40 ${
                    viewMode === 'glb'
                      ? 'bg-cyan-500/20 border-cyan-400 text-cyan-200'
                      : 'bg-slate-900 border-slate-700 text-slate-400'
                  }`}
                >
                  Generated .GLB Preview
                </button>
              </div>
              <div className="flex items-center gap-2 text-[11px] font-mono">
                <button
                  type="button"
                  onClick={() => setWireframe((v) => !v)}
                  className={`px-2 py-1 rounded border flex items-center gap-1 cursor-pointer ${
                    wireframe
                      ? 'bg-cyan-500/20 border-cyan-400 text-cyan-200'
                      : 'bg-slate-900 border-slate-700 text-slate-400'
                  }`}
                >
                  <Layers className="w-3 h-3" /> Wireframe
                </button>
                <button
                  type="button"
                  onClick={() => setAutoRotate((v) => !v)}
                  className={`px-2 py-1 rounded border flex items-center gap-1 cursor-pointer ${
                    autoRotate
                      ? 'bg-emerald-500/20 border-emerald-400 text-emerald-200'
                      : 'bg-slate-900 border-slate-700 text-slate-400'
                  }`}
                >
                  <RotateCw className="w-3 h-3" /> Spin
                </button>
              </div>
            </div>

            <div className="h-[420px] relative">
              <ArcReactor3DCanvas
                voiceState={voiceState}
                glbBlobUrl={viewMode === 'glb' ? glbBlobUrl : null}
                wireframe={wireframe}
                autoRotate={autoRotate}
              />
              <div className="pointer-events-none absolute bottom-3 left-3 px-2.5 py-1 rounded-full bg-slate-950/75 border border-cyan-500/30 text-[10px] font-mono text-cyan-300">
                VOICE: {voiceState.toUpperCase()} · DRAG TO ORBIT · SCROLL TO ZOOM
              </div>
            </div>
          </div>

          <div className="glass-panel rounded-2xl border border-cyan-500/25 bg-slate-950/80 p-4 space-y-3 h-fit">
            <h3 className="text-xs font-tech font-bold uppercase tracking-wider text-cyan-300">
              Procedural 3D Generator
            </h3>

            <div className="grid grid-cols-2 gap-1.5">
              {MESH_PRESETS.map((p) => (
                <button
                  key={p.id}
                  type="button"
                  onClick={() => setPreset(p.id)}
                  className={`px-2.5 py-2 rounded-lg border text-[11px] font-medium cursor-pointer ${
                    preset === p.id
                      ? 'bg-cyan-500/20 border-cyan-400 text-cyan-200'
                      : 'bg-slate-900 border-slate-800 text-slate-300'
                  }`}
                >
                  {p.label}
                </button>
              ))}
            </div>

            <div className="flex items-center gap-2 text-xs">
              <span className="text-slate-400">Format:</span>
              {(['glb', 'obj', 'stl'] as const).map((fmt) => (
                <button
                  key={fmt}
                  type="button"
                  onClick={() => setMeshFormat(fmt)}
                  className={`px-2.5 py-1 rounded-lg border font-mono uppercase cursor-pointer ${
                    meshFormat === fmt
                      ? 'bg-cyan-500/20 border-cyan-400 text-cyan-200'
                      : 'bg-slate-900 border-slate-700 text-slate-400'
                  }`}
                >
                  {fmt}
                </button>
              ))}
            </div>

            <div className="space-y-1 text-[11px] font-mono text-slate-400">
              <div className="flex justify-between">
                <span>SCALE</span>
                <span>{meshScale.toFixed(1)}x</span>
              </div>
              <input
                type="range"
                min={0.4}
                max={3.0}
                step={0.1}
                value={meshScale}
                onChange={(e) => setMeshScale(parseFloat(e.target.value))}
                className="w-full accent-cyan-400"
              />
              <div className="flex justify-between pt-1">
                <span>DETAIL</span>
                <span>{meshDetail} seg</span>
              </div>
              <input
                type="range"
                min={16}
                max={64}
                step={8}
                value={meshDetail}
                onChange={(e) => setMeshDetail(parseInt(e.target.value, 10))}
                className="w-full accent-cyan-400"
              />
            </div>

            <button
              type="button"
              disabled={meshBusy}
              onClick={() => void handleGenerateMesh()}
              className="w-full py-2.5 rounded-xl bg-cyan-500/20 hover:bg-cyan-500/30 disabled:opacity-40 border border-cyan-400/60 text-xs font-bold text-cyan-200 flex items-center justify-center gap-1.5 cursor-pointer"
            >
              <Sparkles className="w-4 h-4" />
              {meshBusy ? 'Building Mesh...' : `Generate .${meshFormat.toUpperCase()}`}
            </button>

            <button
              type="button"
              disabled={meshBusy}
              onClick={() => convMeshRef.current?.click()}
              className="w-full py-2 rounded-xl bg-slate-900 hover:bg-slate-800 border border-slate-700 text-xs text-slate-200 flex items-center justify-center gap-1.5 cursor-pointer"
            >
              <Upload className="w-3.5 h-3.5 text-cyan-400" />
              Convert Uploaded Mesh → .{meshFormat.toUpperCase()}
            </button>
            <input
              ref={convMeshRef}
              type="file"
              accept=".glb,.obj,.stl"
              onChange={(e) => void handleConvertMesh(e)}
              className="hidden"
            />

            {meshResult && (
              <div className="rounded-xl bg-emerald-950/30 border border-emerald-500/35 p-3 space-y-2 text-xs">
                <p className="font-semibold text-emerald-200 truncate">{meshResult.filename}</p>
                <p className="text-[11px] font-mono text-slate-300">
                  {meshResult.vertices_count} verts · {meshResult.faces_count} faces ·{' '}
                  {formatBytes(meshResult.size_bytes)}
                </p>
                <button
                  type="button"
                  onClick={() => void api.downloadCreativeAsset('meshes', meshResult.filename)}
                  className="w-full py-1.5 rounded-lg bg-emerald-500/20 border border-emerald-400/50 text-emerald-200 flex items-center justify-center gap-1 cursor-pointer"
                >
                  <Download className="w-3.5 h-3.5" /> Download
                </button>
              </div>
            )}
          </div>
        </div>
      )}

      {/* TAB 2: AI IMAGE GENERATOR & EDITOR */}
      {tab === 'image' && (
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
          <div className="lg:col-span-2 space-y-4">
            <div className="glass-panel rounded-2xl border border-cyan-500/25 bg-slate-950/80 p-4 space-y-3">
              <textarea
                rows={3}
                value={imgPrompt}
                onChange={(e) => setImgPrompt(e.target.value)}
                placeholder="Describe the image to generate with Gemini (e.g. Futuristic glowing cyan Arc Reactor on dark titanium desk)..."
                className="w-full bg-slate-900 border border-slate-700 focus:border-cyan-400 rounded-xl p-3 text-xs text-slate-100 outline-none resize-none"
              />
              <div className="flex flex-wrap items-center gap-2">
                <select
                  value={imgStyle}
                  onChange={(e) => setImgStyle(e.target.value)}
                  className="bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-xs text-slate-200 outline-none"
                >
                  {IMAGE_STYLES.map((s) => (
                    <option key={s.id} value={s.id}>
                      {s.label}
                    </option>
                  ))}
                </select>
                <select
                  value={imgAspect}
                  onChange={(e) => setImgAspect(e.target.value as '1:1' | '16:9' | '9:16')}
                  className="bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-xs text-slate-200 outline-none"
                >
                  <option value="1:1">1:1 Square</option>
                  <option value="16:9">16:9 Wide</option>
                  <option value="9:16">9:16 Portrait</option>
                </select>
                <button
                  type="button"
                  disabled={imgBusy || !imgPrompt.trim()}
                  onClick={() => void handleGenerateImage()}
                  className="ml-auto px-4 py-2 rounded-xl bg-cyan-500/20 hover:bg-cyan-500/30 disabled:opacity-40 border border-cyan-400/60 text-xs font-bold text-cyan-200 flex items-center gap-1.5 cursor-pointer"
                >
                  <Sparkles className="w-4 h-4" />
                  {imgBusy ? 'Generating...' : 'Generate Image'}
                </button>
              </div>
            </div>

            {imgResult && (
              <div className="glass-panel rounded-2xl border border-cyan-500/25 bg-slate-950/80 p-4 space-y-3">
                <img
                  src={`data:${imgResult.mime};base64,${imgResult.image_base64}`}
                  alt={imgResult.prompt}
                  className="w-full max-h-[460px] object-contain rounded-xl bg-[#04070d]"
                />
                <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                  <span className="font-mono text-slate-400">
                    {imgResult.width}×{imgResult.height} · {formatBytes(imgResult.size_bytes)} ·{' '}
                    {imgResult.model_used}
                  </span>
                  <button
                    type="button"
                    onClick={() => void api.downloadCreativeAsset('images', imgResult.filename)}
                    className="px-3 py-1.5 rounded-lg bg-emerald-500/20 border border-emerald-400/50 text-emerald-200 flex items-center gap-1 cursor-pointer"
                  >
                    <Download className="w-3.5 h-3.5" /> Download
                  </button>
                </div>
              </div>
            )}
          </div>

          <div className="glass-panel rounded-2xl border border-cyan-500/25 bg-slate-950/80 p-4 space-y-3 h-fit">
            <h3 className="text-xs font-tech font-bold uppercase tracking-wider text-cyan-300">
              Quick Image Editor
            </h3>
            <select
              value={editFilter}
              onChange={(e) =>
                setEditFilter(
                  e.target.value as 'upscale_2x' | 'sharpen' | 'cyber_cyan' | 'grayscale' | 'none'
                )
              }
              className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-2 text-xs text-slate-200 outline-none"
            >
              <option value="cyber_cyan">Cyber Cyan Neon Tint</option>
              <option value="upscale_2x">2x Lanczos Upscale</option>
              <option value="sharpen">Unsharp Mask Sharpen</option>
              <option value="grayscale">Monochrome Grayscale</option>
              <option value="none">Convert Format Only</option>
            </select>
            <select
              value={editFormat}
              onChange={(e) => setEditFormat(e.target.value as 'png' | 'jpg' | 'webp')}
              className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-2 text-xs text-slate-200 outline-none"
            >
              <option value="png">Save as PNG</option>
              <option value="jpg">Save as JPG</option>
              <option value="webp">Save as WEBP</option>
            </select>
            <button
              type="button"
              disabled={imgBusy}
              onClick={() => editFileRef.current?.click()}
              className="w-full py-2.5 rounded-xl bg-slate-900 hover:bg-slate-800 border border-slate-700 text-xs font-semibold text-cyan-200 flex items-center justify-center gap-1.5 cursor-pointer"
            >
              <Upload className="w-3.5 h-3.5" />
              Upload &amp; Process Image
            </button>
            <input
              ref={editFileRef}
              type="file"
              accept="image/*"
              onChange={(e) => void handleEditUpload(e)}
              className="hidden"
            />
          </div>
        </div>
      )}

      {/* TAB 3: BLENDER BPY & ASSETS */}
      {tab === 'blender' && (
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
          <div className="lg:col-span-2 space-y-4">
            <div className="glass-panel rounded-2xl border border-cyan-500/25 bg-slate-950/80 p-4 space-y-3">
              <div className="flex flex-wrap gap-2">
                <select
                  value={bpyPreset}
                  onChange={(e) => setBpyPreset(e.target.value)}
                  className="bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-2 text-xs text-slate-200 outline-none"
                >
                  <option value="arc_reactor">Arc Reactor Template</option>
                  <option value="cyber_drone">Cyber Drone Template</option>
                  <option value="hologram_crystal">Hologram Crystal Template</option>
                </select>
                <label className="flex items-center gap-1.5 text-xs text-slate-300 cursor-pointer ml-2">
                  <input
                    type="checkbox"
                    checked={bpyUseAi}
                    onChange={(e) => setBpyUseAi(e.target.checked)}
                    className="accent-cyan-400"
                  />
                  Draft custom script with AI
                </label>
              </div>
              <textarea
                rows={3}
                value={bpyPrompt}
                onChange={(e) => setBpyPrompt(e.target.value)}
                placeholder="Describe the 3D scene for Blender Python (bpy)..."
                className="w-full bg-slate-900 border border-slate-700 focus:border-cyan-400 rounded-xl p-3 text-xs text-slate-100 outline-none resize-none"
              />
              <div className="flex flex-wrap gap-2">
                <button
                  type="button"
                  disabled={bpyBusy}
                  onClick={() => void handleGenerateBlender(false)}
                  className="px-4 py-2 rounded-xl bg-cyan-500/20 hover:bg-cyan-500/30 border border-cyan-400/60 text-xs font-bold text-cyan-200 flex items-center gap-1.5 cursor-pointer"
                >
                  <Code2 className="w-4 h-4" />
                  {bpyBusy ? 'Generating...' : 'Generate bpy Script'}
                </button>
                {status?.blender_installed && (
                  <button
                    type="button"
                    disabled={bpyBusy}
                    onClick={() => void handleGenerateBlender(true)}
                    className="px-4 py-2 rounded-xl bg-emerald-500/20 border border-emerald-400/50 text-xs font-semibold text-emerald-200 flex items-center gap-1.5 cursor-pointer"
                  >
                    <Play className="w-3.5 h-3.5" /> Run in Blender
                  </button>
                )}
              </div>
            </div>

            {bpyResult && (
              <div className="glass-panel rounded-2xl border border-cyan-500/25 bg-slate-950/80 p-4 space-y-3">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-semibold text-cyan-300">{bpyResult.filename}</span>
                  <div className="flex gap-2">
                    <button
                      type="button"
                      onClick={() => void handleCopy(bpyResult.script_code, 'bpy')}
                      className="px-2.5 py-1 rounded-lg bg-slate-900 border border-slate-700 text-[11px] text-cyan-300 flex items-center gap-1 cursor-pointer"
                    >
                      {copiedKey === 'bpy' ? <Check className="w-3 h-3" /> : <Copy className="w-3 h-3" />}
                      Copy
                    </button>
                    <button
                      type="button"
                      onClick={() => void api.downloadCreativeAsset('blender', bpyResult.filename)}
                      className="px-2.5 py-1 rounded-lg bg-emerald-500/20 border border-emerald-400/50 text-[11px] text-emerald-200 flex items-center gap-1 cursor-pointer"
                    >
                      <Download className="w-3 h-3" /> .py
                    </button>
                  </div>
                </div>
                <pre className="text-[11px] font-mono bg-slate-900 border border-slate-800 rounded-xl p-3 max-h-80 overflow-auto text-cyan-100">
                  {bpyResult.script_code}
                </pre>
                {bpyResult.blender_output && (
                  <p className="text-xs text-slate-400 font-mono">{bpyResult.blender_output}</p>
                )}
              </div>
            )}
          </div>

          <div className="glass-panel rounded-2xl border border-cyan-500/25 bg-slate-950/80 p-4 space-y-3 h-fit">
            <div className="flex items-center justify-between">
              <h3 className="text-xs font-tech font-bold uppercase tracking-wider text-cyan-300">
                Recent Creative Assets
              </h3>
              <button
                type="button"
                onClick={() => void fetchStatus()}
                className="p-1 rounded bg-slate-900 border border-slate-700 text-slate-300 cursor-pointer"
              >
                <RefreshCw className="w-3 h-3" />
              </button>
            </div>
            {status?.recent_assets && status.recent_assets.length > 0 ? (
              <div className="space-y-2 max-h-96 overflow-y-auto pr-1">
                {status.recent_assets.map((asset) => (
                  <div
                    key={`${asset.category}-${asset.filename}`}
                    className="rounded-lg bg-slate-900/80 border border-slate-800 px-3 py-2 flex items-center justify-between gap-2"
                  >
                    <div className="min-w-0">
                      <p className="text-xs text-slate-100 truncate">{asset.filename}</p>
                      <p className="text-[10px] font-mono text-slate-400">
                        {asset.category.toUpperCase()} · {asset.ext.toUpperCase()} ·{' '}
                        {formatBytes(asset.size_bytes)}
                      </p>
                    </div>
                    <button
                      type="button"
                      onClick={() => void api.downloadCreativeAsset(asset.category, asset.filename)}
                      className="p-1.5 rounded-lg bg-cyan-500/15 border border-cyan-500/30 text-cyan-300 shrink-0 cursor-pointer"
                    >
                      <Download className="w-3.5 h-3.5" />
                    </button>
                  </div>
                ))}
              </div>
            ) : (
              <p className="text-xs text-slate-500">No generated creative assets yet.</p>
            )}
          </div>
        </div>
      )}
    </div>
  );
};
