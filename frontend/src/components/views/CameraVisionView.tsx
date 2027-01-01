import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  Camera,
  CameraOff,
  Scan,
  QrCode,
  FileText,
  Sparkles,
  Upload,
  Copy,
  Check,
  ExternalLink,
  RefreshCw,
  Send,
  Volume2,
  AlertCircle,
} from 'lucide-react';
import { api } from '../../services/api';
import { useVoice } from '../../context/VoiceContext';
import type {
  CameraAnalyzeResponse,
  CameraStatusResponse,
  DecodedCodeItem,
  DetectedObjectItem,
} from '../../services/api/vision';

const MAX_CAPTURE_WIDTH = 640;
const LIVE_THROTTLE_MS = 180;

const QUICK_LENS_PROMPTS = [
  'What is in front of the camera?',
  'Read the visible text clearly.',
  'Scan and explain any QR code or barcode.',
];

function drawHudOverlays(
  canvas: HTMLCanvasElement,
  displayWidth: number,
  displayHeight: number,
  result: CameraAnalyzeResponse | null
) {
  const ctx = canvas.getContext('2d');
  if (!ctx) return;

  if (canvas.width !== displayWidth || canvas.height !== displayHeight) {
    canvas.width = displayWidth;
    canvas.height = displayHeight;
  }
  ctx.clearRect(0, 0, displayWidth, displayHeight);
  if (!result || !result.frame_width || !result.frame_height) return;

  // Match object-contain letterboxing so 4:3 / 16:9 webcams align pixel-perfectly
  const frameAspect = result.frame_width / result.frame_height;
  const boxAspect = displayWidth / displayHeight;
  let drawW = displayWidth;
  let drawH = displayHeight;
  let offsetX = 0;
  let offsetY = 0;
  if (boxAspect > frameAspect) {
    drawH = displayHeight;
    drawW = displayHeight * frameAspect;
    offsetX = (displayWidth - drawW) / 2;
  } else {
    drawW = displayWidth;
    drawH = displayWidth / frameAspect;
    offsetY = (displayHeight - drawH) / 2;
  }
  const scaleX = drawW / result.frame_width;
  const scaleY = drawH / result.frame_height;

  // Draw QR & Barcode polygons (Emerald Neon)
  const allCodes: DecodedCodeItem[] = [...(result.qr_codes || []), ...(result.barcodes || [])];
  for (const code of allCodes) {
    if (code.polygon && code.polygon.length >= 3) {
      ctx.save();
      ctx.beginPath();
      code.polygon.forEach(([px, py], idx) => {
        const sx = offsetX + px * scaleX;
        const sy = offsetY + py * scaleY;
        if (idx === 0) ctx.moveTo(sx, sy);
        else ctx.lineTo(sx, sy);
      });
      ctx.closePath();
      ctx.fillStyle = 'rgba(16, 185, 129, 0.14)';
      ctx.fill();
      ctx.lineWidth = 2.5;
      ctx.strokeStyle = '#10b981';
      ctx.stroke();

      const [lx, ly] = code.polygon[0];
      const badgeText = code.kind === 'qr' ? 'QR CODE' : (code.code_type || 'BARCODE');
      ctx.font = 'bold 11px ui-monospace, SFMono-Regular, monospace';
      const tw = ctx.measureText(badgeText).width + 12;
      const bx = Math.max(4, offsetX + lx * scaleX);
      const by = Math.max(4, offsetY + ly * scaleY - 22);
      ctx.fillStyle = 'rgba(6, 78, 59, 0.9)';
      ctx.fillRect(bx, by, tw, 18);
      ctx.fillStyle = '#6ee7b7';
      ctx.fillText(badgeText, bx + 6, by + 13);
      ctx.restore();
    }
  }

  // Draw YOLO bounding boxes with Seyal AI tactical corner brackets (Cyan Neon)
  const objects: DetectedObjectItem[] = result.objects || [];
  for (const obj of objects) {
    const [x1, y1, x2, y2] = obj.bbox;
    const rx = offsetX + x1 * scaleX;
    const ry = offsetY + y1 * scaleY;
    const rw = (x2 - x1) * scaleX;
    const rh = (y2 - y1) * scaleY;
    if (rw <= 2 || rh <= 2) continue;

    ctx.save();
    // Subtle translucent fill + thin frame
    ctx.fillStyle = 'rgba(6, 182, 212, 0.08)';
    ctx.fillRect(rx, ry, rw, rh);
    ctx.strokeStyle = 'rgba(34, 211, 238, 0.45)';
    ctx.lineWidth = 1.25;
    ctx.strokeRect(rx, ry, rw, rh);

    // Corner brackets
    const corner = Math.max(10, Math.min(22, Math.min(rw, rh) * 0.28));
    ctx.strokeStyle = '#22d3ee';
    ctx.lineWidth = 3;
    ctx.beginPath();
    // Top-left
    ctx.moveTo(rx, ry + corner);
    ctx.lineTo(rx, ry);
    ctx.lineTo(rx + corner, ry);
    // Top-right
    ctx.moveTo(rx + rw - corner, ry);
    ctx.lineTo(rx + rw, ry);
    ctx.lineTo(rx + rw, ry + corner);
    // Bottom-right
    ctx.moveTo(rx + rw, ry + rh - corner);
    ctx.lineTo(rx + rw, ry + rh);
    ctx.lineTo(rx + rw - corner, ry + rh);
    // Bottom-left
    ctx.moveTo(rx + corner, ry + rh);
    ctx.lineTo(rx, ry + rh);
    ctx.lineTo(rx, ry + rh - corner);
    ctx.stroke();

    // Label pill
    const pct = Math.round(obj.confidence * 100);
    const idTag = obj.track_id != null ? ` #${obj.track_id}` : '';
    const labelText = `${obj.label.toUpperCase()}${idTag}  ${pct}%`;
    ctx.font = 'bold 11px ui-monospace, SFMono-Regular, monospace';
    const textW = ctx.measureText(labelText).width + 14;
    const pillY = ry >= 24 ? ry - 22 : ry + 4;
    ctx.fillStyle = 'rgba(8, 25, 38, 0.92)';
    ctx.fillRect(rx, pillY, textW, 20);
    ctx.strokeStyle = 'rgba(34, 211, 238, 0.7)';
    ctx.lineWidth = 1;
    ctx.strokeRect(rx, pillY, textW, 20);
    ctx.fillStyle = '#67e8f9';
    ctx.fillText(labelText, rx + 7, pillY + 14);
    ctx.restore();
  }
}

export const CameraVisionView: React.FC = () => {
  const { speakText } = useVoice();

  const videoRef = useRef<HTMLVideoElement | null>(null);
  const overlayCanvasRef = useRef<HTMLCanvasElement | null>(null);
  const captureCanvasRef = useRef<HTMLCanvasElement | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const isMountedRef = useRef<boolean>(true);
  const loopActiveRef = useRef<boolean>(false);
  const loopTimerRef = useRef<number | null>(null);
  const inFlightRef = useRef<boolean>(false);

  const [status, setStatus] = useState<CameraStatusResponse | null>(null);
  const [statusLoading, setStatusLoading] = useState<boolean>(true);
  const [statusError, setStatusError] = useState<string | null>(null);
  const [devices, setDevices] = useState<MediaDeviceInfo[]>([]);
  const statusRetryTimerRef = useRef<number | null>(null);
  const hasRetriedStatusRef = useRef<boolean>(false);
  const statusRef = useRef<CameraStatusResponse | null>(null);
  useEffect(() => {
    statusRef.current = status;
  }, [status]);
  const [selectedDeviceId, setSelectedDeviceId] = useState<string>('');
  const [isStreaming, setIsStreaming] = useState<boolean>(false);
  const [uploadedPreviewUrl, setUploadedPreviewUrl] = useState<string | null>(null);
  const [uploadedBase64, setUploadedBase64] = useState<string | null>(null);
  const [imageDims, setImageDims] = useState<{ w: number; h: number }>({ w: 0, h: 0 });

  const [detectObjects, setDetectObjects] = useState<boolean>(true);
  const [scanCodes, setScanCodes] = useState<boolean>(true);
  const [extractOcr, setExtractOcr] = useState<boolean>(false);
  const [confidence, setConfidence] = useState<number>(0.35);

  const [result, setResult] = useState<CameraAnalyzeResponse | null>(null);
  const [isAnalyzing, setIsAnalyzing] = useState<boolean>(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const [question, setQuestion] = useState<string>('');
  const [isAsking, setIsAsking] = useState<boolean>(false);
  const [lensAnswer, setLensAnswer] = useState<string>('');
  const [lensMeta, setLensMeta] = useState<string>('');
  const [copiedKey, setCopiedKey] = useState<string | null>(null);

  // Refs for latest toggles inside live polling loop
  const optsRef = useRef({ detectObjects, scanCodes, extractOcr, confidence });
  useEffect(() => {
    optsRef.current = { detectObjects, scanCodes, extractOcr, confidence };
  }, [detectObjects, scanCodes, extractOcr, confidence]);

  const formatCameraError = useCallback((err: unknown, fallback: string): string => {
    const errObj = err as { code?: string; response?: { data?: { detail?: string } }; message?: string };
    const detail = errObj?.response?.data?.detail || errObj?.message || fallback;
    if (errObj?.code === 'ECONNABORTED' || /timeout/i.test(String(detail))) {
      return 'Camera request timed out — backend did not respond. Check that the backend server is running and its terminal window is not paused/selected.';
    }
    return String(detail);
  }, []);

  const fetchStatus = useCallback(async (isRetry = false) => {
    if (!isRetry) setStatusLoading(true);
    try {
      const info = await api.getCameraStatus();
      if (isMountedRef.current) {
        setStatus(info);
        setStatusError(null);
        setStatusLoading(false);
      }
    } catch (err: unknown) {
      if (!isMountedRef.current) return;
      setStatusLoading(false);
      setStatusError(formatCameraError(err, 'Could not reach backend camera status.'));
      if (!hasRetriedStatusRef.current) {
        hasRetriedStatusRef.current = true;
        statusRetryTimerRef.current = window.setTimeout(() => {
          if (isMountedRef.current) void fetchStatus(true);
        }, 2000);
      }
    }
  }, [formatCameraError]);

  const refreshDevices = useCallback(async () => {
    if (!navigator.mediaDevices?.enumerateDevices) return;
    try {
      const all = await navigator.mediaDevices.enumerateDevices();
      const videoInputs = all.filter((d) => d.kind === 'videoinput');
      if (isMountedRef.current) {
        setDevices(videoInputs);
        if (!selectedDeviceId && videoInputs.length > 0) {
          setSelectedDeviceId(videoInputs[0].deviceId);
        }
      }
    } catch {
      // ignore
    }
  }, [selectedDeviceId]);

  const stopCamera = useCallback(() => {
    loopActiveRef.current = false;
    if (loopTimerRef.current !== null) {
      window.clearTimeout(loopTimerRef.current);
      loopTimerRef.current = null;
    }
    if (streamRef.current) {
      streamRef.current.getTracks().forEach((track) => track.stop());
      streamRef.current = null;
    }
    if (videoRef.current) {
      videoRef.current.srcObject = null;
    }
    setIsStreaming(false);
  }, []);

  useEffect(() => {
    isMountedRef.current = true;
    void fetchStatus();
    void refreshDevices();
    return () => {
      isMountedRef.current = false;
      if (statusRetryTimerRef.current !== null) {
        window.clearTimeout(statusRetryTimerRef.current);
        statusRetryTimerRef.current = null;
      }
      stopCamera();
      if (uploadedPreviewUrl) URL.revokeObjectURL(uploadedPreviewUrl);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const captureVideoBase64 = useCallback((): string | null => {
    const video = videoRef.current;
    if (!video || video.readyState < 2 || !video.videoWidth || !video.videoHeight) return null;

    const canvas = captureCanvasRef.current || document.createElement('canvas');
    captureCanvasRef.current = canvas;
    const scale = video.videoWidth > MAX_CAPTURE_WIDTH ? MAX_CAPTURE_WIDTH / video.videoWidth : 1;
    canvas.width = Math.max(1, Math.round(video.videoWidth * scale));
    canvas.height = Math.max(1, Math.round(video.videoHeight * scale));
    const ctx = canvas.getContext('2d');
    if (!ctx) return null;
    ctx.drawImage(video, 0, 0, canvas.width, canvas.height);
    return canvas.toDataURL('image/jpeg', 0.72);
  }, []);

  const renderOverlay = useCallback((res: CameraAnalyzeResponse | null) => {
    const canvas = overlayCanvasRef.current;
    if (!canvas) return;
    const parent = canvas.parentElement;
    if (!parent) return;
    const rect = parent.getBoundingClientRect();
    if (rect.width <= 0 || rect.height <= 0) return;
    drawHudOverlays(canvas, Math.round(rect.width), Math.round(rect.height), res);
  }, []);

  useEffect(() => {
    renderOverlay(result);
    const onResize = () => renderOverlay(result);
    window.addEventListener('resize', onResize);
    return () => window.removeEventListener('resize', onResize);
  }, [result, imageDims, isStreaming, renderOverlay]);

  const analyzeSingleFrame = useCallback(
    async (base64: string, trackObjects: boolean, forceOcr?: boolean) => {
      if (inFlightRef.current) return;
      inFlightRef.current = true;
      setIsAnalyzing(true);
      try {
        const opts = optsRef.current;
        const data = await api.analyzeCameraFrame({
          image_base64: base64,
          detect_objects: opts.detectObjects,
          track_objects: trackObjects,
          scan_codes: opts.scanCodes,
          extract_ocr: forceOcr ?? opts.extractOcr,
          confidence: opts.confidence,
        });
        if (!isMountedRef.current) return;
        setResult(data);
        setErrorMsg(null);
        if (!statusRef.current) {
          void fetchStatus(true);
        }
      } catch (err: unknown) {
        if (!isMountedRef.current) return;
        const msg = formatCameraError(err, 'Camera analysis failed.');
        setErrorMsg(msg);
        if (/permission/i.test(msg)) {
          stopCamera();
        }
      } finally {
        inFlightRef.current = false;
        if (isMountedRef.current) setIsAnalyzing(false);
      }
    },
    [fetchStatus, formatCameraError, stopCamera]
  );

  const scheduleNextLoop = useCallback(() => {
    if (!loopActiveRef.current || !isMountedRef.current) return;
    loopTimerRef.current = window.setTimeout(async () => {
      if (!loopActiveRef.current || !isMountedRef.current) return;
      const frame = captureVideoBase64();
      if (frame) {
        await analyzeSingleFrame(frame, true);
      }
      scheduleNextLoop();
    }, LIVE_THROTTLE_MS);
  }, [analyzeSingleFrame, captureVideoBase64]);

  const startCamera = useCallback(async () => {
    setErrorMsg(null);
    if (!navigator.mediaDevices?.getUserMedia) {
      setErrorMsg('Webcam API is unavailable in this browser/window. Upload an image instead.');
      return;
    }

    try {
      stopCamera();
      setUploadedBase64(null);
      if (uploadedPreviewUrl) {
        URL.revokeObjectURL(uploadedPreviewUrl);
        setUploadedPreviewUrl(null);
      }

      const constraints: MediaStreamConstraints = {
        audio: false,
        video: {
          width: { ideal: 1280 },
          height: { ideal: 720 },
          ...(selectedDeviceId ? { deviceId: { exact: selectedDeviceId } } : {}),
        },
      };

      const stream = await navigator.mediaDevices.getUserMedia(constraints);
      if (!isMountedRef.current) {
        stream.getTracks().forEach((t) => t.stop());
        return;
      }

      streamRef.current = stream;
      if (videoRef.current) {
        videoRef.current.srcObject = stream;
        await videoRef.current.play();
      }
      setIsStreaming(true);
      await refreshDevices();
      loopActiveRef.current = true;
      scheduleNextLoop();
    } catch (err: unknown) {
      const msg = (err as { message?: string })?.message || 'Could not access webcam.';
      setErrorMsg(`Webcam error: ${msg}. You can also upload a photo below.`);
    }
  }, [refreshDevices, scheduleNextLoop, selectedDeviceId, stopCamera, uploadedPreviewUrl]);

  const handleImageUpload = (ev: React.ChangeEvent<HTMLInputElement>) => {
    const file = ev.target.files?.[0];
    if (!file) return;
    stopCamera();
    setErrorMsg(null);

    const previewUrl = URL.createObjectURL(file);
    if (uploadedPreviewUrl) URL.revokeObjectURL(uploadedPreviewUrl);
    setUploadedPreviewUrl(previewUrl);

    const reader = new FileReader();
    reader.onload = async () => {
      const b64 = typeof reader.result === 'string' ? reader.result : '';
      if (!b64) return;
      setUploadedBase64(b64);
      await analyzeSingleFrame(b64, false, true);
    };
    reader.readAsDataURL(file);
    ev.target.value = '';
  };

  const handleSnapAnalyze = async () => {
    if (isStreaming) {
      const frame = captureVideoBase64();
      if (frame) await analyzeSingleFrame(frame, false, true);
    } else if (uploadedBase64) {
      await analyzeSingleFrame(uploadedBase64, false, true);
    } else {
      setErrorMsg('Start the webcam or upload an image first.');
    }
  };

  const handleAskLens = async (customQuestion?: string) => {
    const q = (customQuestion ?? question).trim() || 'What is in front of the camera?';
    const frame = isStreaming ? captureVideoBase64() : uploadedBase64;
    if (!frame) {
      setErrorMsg('Start the webcam or upload an image to ask Seyal.');
      return;
    }

    setIsAsking(true);
    setErrorMsg(null);
    setQuestion(q);
    try {
      const res = await api.askCameraVision({ question: q, image_base64: frame });
      if (!isMountedRef.current) return;
      setLensAnswer(res.answer);
      setLensMeta(
        `${res.used_vision_llm ? 'Vision LLM' : 'Offline CV'} · ${res.model_used}`
      );
      if (res.analysis) setResult(res.analysis);
      if (res.answer) {
        void speakText(res.answer);
      }
    } catch (err: unknown) {
      if (!isMountedRef.current) return;
      setErrorMsg(formatCameraError(err, 'Camera Q&A failed.'));
    } finally {
      if (isMountedRef.current) setIsAsking(false);
    }
  };

  const handleResetTracker = async () => {
    try {
      await api.resetCameraTracker();
      await fetchStatus();
    } catch {
      // ignore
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

  const allCodes: DecodedCodeItem[] = [
    ...(result?.qr_codes || []),
    ...(result?.barcodes || []),
  ];

  return (
    <div className="space-y-4">
      {/* Header Bar */}
      <div className="glass-panel p-4 border border-cyan-500/25 bg-slate-950/70 rounded-2xl flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <div className="w-10 h-10 rounded-xl bg-cyan-500/15 border border-cyan-400/40 flex items-center justify-center shadow-[0_0_20px_rgba(34,211,238,0.2)]">
            <Camera className="w-5 h-5 text-cyan-300" />
          </div>
          <div>
            <h2 className="font-display text-lg font-bold tracking-wider text-white">
              Camera Vision <span className="text-cyan-400">Studio</span>
            </h2>
            <p className="text-xs text-slate-400 font-mono">
              Live YOLO Object Tracking · QR/Barcode Scanner · WinRT OCR · Google-Lens Q&amp;A
            </p>
          </div>
        </div>

        {/* Status Pills */}
        <div className="flex flex-wrap items-center gap-2 text-[11px] font-mono">
          {!status && !statusLoading ? (
            <>
              <span
                className="px-2.5 py-1 rounded-full border bg-amber-950/60 border-amber-500/40 text-amber-300"
                title={statusError || 'Backend status unreachable'}
              >
                BACKEND: UNREACHABLE
              </span>
              <button
                type="button"
                onClick={() => {
                  hasRetriedStatusRef.current = false;
                  void fetchStatus();
                }}
                className="px-2.5 py-1 rounded-full border bg-slate-900 hover:bg-slate-800 border-cyan-500/40 text-cyan-300 cursor-pointer flex items-center gap-1"
              >
                <RefreshCw className="w-3 h-3" />
                Retry
              </button>
            </>
          ) : (
            <>
              <span
                className={`px-2.5 py-1 rounded-full border ${
                  !status
                    ? 'bg-slate-900 border-slate-700 text-slate-400'
                    : status.yolo_available
                      ? 'bg-emerald-950/60 border-emerald-500/40 text-emerald-300'
                      : 'bg-slate-900 border-slate-700 text-slate-400'
                }`}
              >
                YOLO: {status ? status.model_name : 'checking...'}
              </span>
              <span
                className={`px-2.5 py-1 rounded-full border ${
                  !status
                    ? 'bg-slate-900 border-slate-700 text-slate-400'
                    : status.opencv_available
                      ? 'bg-cyan-950/60 border-cyan-500/40 text-cyan-300'
                      : 'bg-rose-950/60 border-rose-500/40 text-rose-300'
                }`}
              >
                CV: {!status ? 'CHECKING...' : status.opencv_available ? 'READY' : 'OFFLINE'}
              </span>
              {result ? (
                <span className="px-2.5 py-1 rounded-full border bg-slate-900/90 border-cyan-500/30 text-cyan-200">
                  {result.inference_ms.toFixed(0)} ms
                </span>
              ) : null}
              <span
                className={`px-2.5 py-1 rounded-full border ${
                  !status
                    ? 'bg-slate-900 border-slate-700 text-slate-400'
                    : status.camera_permission?.granted
                      ? 'bg-emerald-950/40 border-emerald-500/30 text-emerald-300'
                      : 'bg-rose-950/50 border-rose-500/40 text-rose-300'
                }`}
              >
                PERM: {!status ? 'CHECKING...' : status.camera_permission?.granted ? 'ALLOWED' : 'BLOCKED'}
              </span>
            </>
          )}
        </div>
      </div>

      {errorMsg && (
        <div className="rounded-xl border border-rose-500/40 bg-rose-950/40 px-4 py-2.5 text-xs text-rose-200 flex items-center gap-2">
          <AlertCircle className="w-4 h-4 shrink-0 text-rose-400" />
          <span>{errorMsg}</span>
        </div>
      )}

      {/* Main HUD Grid */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        {/* Left 2 Columns: Live Viewport + Controls + Google Lens */}
        <div className="lg:col-span-2 space-y-4">
          <div className="glass-panel rounded-2xl border border-cyan-500/25 bg-slate-950/80 overflow-hidden">
            {/* Viewport Frame */}
            <div className="relative aspect-video bg-[#04070d] flex items-center justify-center overflow-hidden">
              <video
                ref={videoRef}
                playsInline
                muted
                onLoadedMetadata={(e) => {
                  const v = e.currentTarget;
                  setImageDims({ w: v.videoWidth, h: v.videoHeight });
                }}
                className={`w-full h-full object-contain ${isStreaming ? 'block' : 'hidden'}`}
              />

              {!isStreaming && uploadedPreviewUrl && (
                <img
                  src={uploadedPreviewUrl}
                  alt="Uploaded frame"
                  onLoad={(e) => {
                    const img = e.currentTarget;
                    setImageDims({ w: img.naturalWidth, h: img.naturalHeight });
                  }}
                  className="w-full h-full object-contain"
                />
              )}

              {!isStreaming && !uploadedPreviewUrl && (
                <div className="text-center p-6 space-y-3">
                  <div className="w-16 h-16 mx-auto rounded-full bg-cyan-500/10 border border-cyan-500/30 flex items-center justify-center">
                    <Scan className="w-8 h-8 text-cyan-400/80" />
                  </div>
                  <div className="text-sm font-semibold text-slate-200">
                    Camera Standby
                  </div>
                  <p className="text-xs text-slate-400 max-w-sm mx-auto">
                    Start your webcam for live Seyal AI object tracking &amp; QR scanning, or upload
                    any image to analyze.
                  </p>
                </div>
              )}

              {/* Cyan Neon Detection Overlay */}
              <canvas
                ref={overlayCanvasRef}
                className="pointer-events-none absolute inset-0 w-full h-full"
              />

              {/* Subtle Top HUD Corner Badge */}
              {(isStreaming || uploadedPreviewUrl) && (
                <div className="absolute top-3 left-3 flex items-center gap-2 px-2.5 py-1 rounded-full bg-slate-950/75 border border-cyan-500/40 text-[10px] font-mono text-cyan-300">
                  <span
                    className={`w-2 h-2 rounded-full ${
                      isStreaming ? 'bg-emerald-400 animate-pulse' : 'bg-cyan-400'
                    }`}
                  />
                  {isStreaming ? 'LIVE FEED' : 'IMAGE INSPECT'}
                  {isAnalyzing ? ' · SCANNING' : ''}
                </div>
              )}
            </div>

            {/* Action & Toggle Bar */}
            <div className="p-3 border-t border-slate-800/80 flex flex-wrap items-center justify-between gap-2 bg-slate-950/90">
              <div className="flex flex-wrap items-center gap-2">
                {!isStreaming ? (
                  <button
                    type="button"
                    onClick={startCamera}
                    className="px-3.5 py-2 rounded-lg bg-cyan-500/20 hover:bg-cyan-500/30 border border-cyan-400/50 text-cyan-200 text-xs font-semibold flex items-center gap-1.5 transition-all cursor-pointer"
                  >
                    <Camera className="w-3.5 h-3.5" />
                    Start Camera
                  </button>
                ) : (
                  <button
                    type="button"
                    onClick={stopCamera}
                    className="px-3.5 py-2 rounded-lg bg-rose-500/20 hover:bg-rose-500/30 border border-rose-400/50 text-rose-200 text-xs font-semibold flex items-center gap-1.5 transition-all cursor-pointer"
                  >
                    <CameraOff className="w-3.5 h-3.5" />
                    Stop Camera
                  </button>
                )}

                <button
                  type="button"
                  onClick={handleSnapAnalyze}
                  disabled={!isStreaming && !uploadedBase64}
                  className="px-3 py-2 rounded-lg bg-slate-900 hover:bg-slate-800 disabled:opacity-40 border border-slate-700 text-slate-200 text-xs font-medium flex items-center gap-1.5 cursor-pointer"
                >
                  <Scan className="w-3.5 h-3.5 text-cyan-400" />
                  Snap + OCR
                </button>

                <button
                  type="button"
                  onClick={() => fileInputRef.current?.click()}
                  className="px-3 py-2 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-slate-200 text-xs font-medium flex items-center gap-1.5 cursor-pointer"
                >
                  <Upload className="w-3.5 h-3.5 text-cyan-400" />
                  Upload Image
                </button>
                <input
                  ref={fileInputRef}
                  type="file"
                  accept="image/*"
                  onChange={handleImageUpload}
                  className="hidden"
                />

                <button
                  type="button"
                  onClick={handleResetTracker}
                  title="Reset object tracking IDs"
                  className="p-2 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-slate-300 cursor-pointer"
                >
                  <RefreshCw className="w-3.5 h-3.5" />
                </button>
              </div>

              {devices.length > 1 && (
                <select
                  value={selectedDeviceId}
                  onChange={(e) => setSelectedDeviceId(e.target.value)}
                  className="bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-xs text-slate-200 outline-none focus:border-cyan-400"
                >
                  {devices.map((d, idx) => (
                    <option key={d.deviceId} value={d.deviceId}>
                      {d.label || `Camera ${idx + 1}`}
                    </option>
                  ))}
                </select>
              )}
            </div>

            {/* Detection Mode Toggles */}
            <div className="px-3 py-2.5 border-t border-slate-800/60 flex flex-wrap items-center gap-4 text-xs bg-slate-950/60">
              <label className="flex items-center gap-1.5 cursor-pointer text-slate-300">
                <input
                  type="checkbox"
                  checked={detectObjects}
                  onChange={(e) => setDetectObjects(e.target.checked)}
                  className="accent-cyan-400"
                />
                YOLO + Track
              </label>
              <label className="flex items-center gap-1.5 cursor-pointer text-slate-300">
                <input
                  type="checkbox"
                  checked={scanCodes}
                  onChange={(e) => setScanCodes(e.target.checked)}
                  className="accent-emerald-400"
                />
                QR / Barcode
              </label>
              <label className="flex items-center gap-1.5 cursor-pointer text-slate-300">
                <input
                  type="checkbox"
                  checked={extractOcr}
                  onChange={(e) => setExtractOcr(e.target.checked)}
                  className="accent-cyan-400"
                />
                Live OCR
              </label>
              <div className="flex items-center gap-2 ml-auto text-slate-400 font-mono text-[11px]">
                <span>CONF {(confidence * 100).toFixed(0)}%</span>
                <input
                  type="range"
                  min={0.2}
                  max={0.8}
                  step={0.05}
                  value={confidence}
                  onChange={(e) => setConfidence(parseFloat(e.target.value))}
                  className="w-24 accent-cyan-400"
                />
              </div>
            </div>
          </div>

          {/* Google-Lens Ask Seyal Box */}
          <div className="glass-panel rounded-2xl border border-cyan-500/25 bg-slate-950/80 p-4 space-y-3">
            <div className="flex items-center justify-between">
              <h3 className="text-xs font-tech font-bold uppercase tracking-wider text-cyan-300 flex items-center gap-1.5">
                <Sparkles className="w-3.5 h-3.5" />
                Ask Seyal (Google-Lens Mode)
              </h3>
              {lensMeta && (
                <span className="text-[10px] font-mono text-slate-400">{lensMeta}</span>
              )}
            </div>

            <div className="flex gap-2">
              <input
                type="text"
                value={question}
                onChange={(e) => setQuestion(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter') void handleAskLens();
                }}
                placeholder="Ask anything about what the camera sees..."
                className="flex-1 bg-slate-900/90 border border-slate-700/80 focus:border-cyan-400 rounded-xl px-3.5 py-2 text-xs text-slate-100 placeholder:text-slate-500 outline-none"
              />
              <button
                type="button"
                onClick={() => void handleAskLens()}
                disabled={isAsking || (!isStreaming && !uploadedBase64)}
                className="px-4 py-2 rounded-xl bg-cyan-500/20 hover:bg-cyan-500/30 disabled:opacity-40 border border-cyan-400/50 text-cyan-200 text-xs font-semibold flex items-center gap-1.5 cursor-pointer"
              >
                <Send className="w-3.5 h-3.5" />
                {isAsking ? 'Thinking...' : 'Ask'}
              </button>
            </div>

            <div className="flex flex-wrap gap-1.5">
              {QUICK_LENS_PROMPTS.map((prompt) => (
                <button
                  key={prompt}
                  type="button"
                  disabled={isAsking || (!isStreaming && !uploadedBase64)}
                  onClick={() => void handleAskLens(prompt)}
                  className="px-2.5 py-1 rounded-full bg-slate-900 hover:bg-slate-800 disabled:opacity-40 border border-slate-700/70 text-[11px] text-slate-300 transition-colors cursor-pointer"
                >
                  {prompt}
                </button>
              ))}
            </div>

            {lensAnswer && (
              <div className="rounded-xl bg-cyan-950/30 border border-cyan-500/30 p-3 flex items-start justify-between gap-3">
                <p className="text-xs text-slate-100 leading-relaxed">{lensAnswer}</p>
                <button
                  type="button"
                  onClick={() => void speakText(lensAnswer)}
                  title="Speak answer aloud"
                  className="p-1.5 rounded-lg bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-400/40 text-cyan-300 shrink-0 cursor-pointer"
                >
                  <Volume2 className="w-3.5 h-3.5" />
                </button>
              </div>
            )}
          </div>
        </div>

        {/* Right Column: Live Telemetry Sidebar */}
        <div className="space-y-4">
          {/* Detected Objects */}
          <div className="glass-panel rounded-2xl border border-cyan-500/25 bg-slate-950/80 p-4 space-y-2.5">
            <div className="flex items-center justify-between">
              <h3 className="text-xs font-tech font-bold uppercase tracking-wider text-cyan-300 flex items-center gap-1.5">
                <Scan className="w-3.5 h-3.5" />
                Detected Objects
              </h3>
              <span className="text-[11px] font-mono text-slate-400">
                {result?.objects?.length || 0}
              </span>
            </div>

            {result?.objects && result.objects.length > 0 ? (
              <div className="space-y-2 max-h-60 overflow-y-auto pr-1">
                {result.objects.map((obj, idx) => (
                  <div
                    key={`${obj.label}-${obj.track_id ?? idx}`}
                    className="rounded-lg bg-slate-900/80 border border-slate-800 px-3 py-2 space-y-1"
                  >
                    <div className="flex items-center justify-between text-xs">
                      <span className="font-semibold text-slate-100 capitalize">
                        {obj.label}
                        {obj.track_id != null ? (
                          <span className="ml-1.5 text-[10px] font-mono text-cyan-400">
                            #{obj.track_id}
                          </span>
                        ) : null}
                      </span>
                      <span className="font-mono text-[11px] text-cyan-300">
                        {Math.round(obj.confidence * 100)}%
                      </span>
                    </div>
                    <div className="w-full h-1 rounded-full bg-slate-800 overflow-hidden">
                      <div
                        className="h-full bg-cyan-400"
                        style={{ width: `${Math.min(100, Math.round(obj.confidence * 100))}%` }}
                      />
                    </div>
                  </div>
                ))}
              </div>
            ) : (
              <p className="text-xs text-slate-500">No objects detected yet.</p>
            )}
          </div>

          {/* QR & Barcodes */}
          <div className="glass-panel rounded-2xl border border-emerald-500/25 bg-slate-950/80 p-4 space-y-2.5">
            <div className="flex items-center justify-between">
              <h3 className="text-xs font-tech font-bold uppercase tracking-wider text-emerald-300 flex items-center gap-1.5">
                <QrCode className="w-3.5 h-3.5" />
                QR &amp; Barcodes
              </h3>
              <span className="text-[11px] font-mono text-slate-400">{allCodes.length}</span>
            </div>

            {allCodes.length > 0 ? (
              <div className="space-y-2 max-h-48 overflow-y-auto pr-1">
                {allCodes.map((code, idx) => {
                  const isUrl = /^https?:\/\//i.test(code.data);
                  const copyId = `code-${idx}`;
                  return (
                    <div
                      key={`${code.kind}-${code.data}-${idx}`}
                      className="rounded-lg bg-emerald-950/25 border border-emerald-500/30 p-2.5 space-y-1.5"
                    >
                      <div className="flex items-center justify-between">
                        <span className="text-[10px] font-mono uppercase text-emerald-300">
                          {code.kind === 'qr' ? 'QR CODE' : code.code_type || 'BARCODE'}
                        </span>
                        <div className="flex items-center gap-1">
                          <button
                            type="button"
                            onClick={() => void handleCopy(code.data, copyId)}
                            className="p-1 rounded hover:bg-emerald-900/40 text-emerald-300 cursor-pointer"
                            title="Copy value"
                          >
                            {copiedKey === copyId ? (
                              <Check className="w-3 h-3" />
                            ) : (
                              <Copy className="w-3 h-3" />
                            )}
                          </button>
                          {isUrl && (
                            <a
                              href={code.data}
                              target="_blank"
                              rel="noreferrer"
                              className="p-1 rounded hover:bg-emerald-900/40 text-emerald-300"
                              title="Open URL"
                            >
                              <ExternalLink className="w-3 h-3" />
                            </a>
                          )}
                        </div>
                      </div>
                      <p className="text-xs font-mono text-slate-100 break-all">{code.data}</p>
                    </div>
                  );
                })}
              </div>
            ) : (
              <p className="text-xs text-slate-500">No QR codes or barcodes scanned yet.</p>
            )}
          </div>

          {/* Live OCR Text */}
          <div className="glass-panel rounded-2xl border border-cyan-500/25 bg-slate-950/80 p-4 space-y-2.5">
            <div className="flex items-center justify-between">
              <h3 className="text-xs font-tech font-bold uppercase tracking-wider text-cyan-300 flex items-center gap-1.5">
                <FileText className="w-3.5 h-3.5" />
                Live OCR Text
              </h3>
              {result?.ocr_text && (
                <button
                  type="button"
                  onClick={() => void handleCopy(result.ocr_text, 'ocr')}
                  className="text-[11px] text-cyan-300 hover:text-cyan-200 flex items-center gap-1 cursor-pointer"
                >
                  {copiedKey === 'ocr' ? (
                    <>
                      <Check className="w-3 h-3" /> Copied
                    </>
                  ) : (
                    <>
                      <Copy className="w-3 h-3" /> Copy
                    </>
                  )}
                </button>
              )}
            </div>

            {result?.ocr_text ? (
              <pre className="text-xs font-mono text-slate-200 whitespace-pre-wrap break-words bg-slate-900/80 border border-slate-800 rounded-lg p-2.5 max-h-48 overflow-y-auto">
                {result.ocr_text}
              </pre>
            ) : (
              <p className="text-xs text-slate-500">
                Enable <span className="text-slate-300">Live OCR</span> or click{' '}
                <span className="text-slate-300">Snap + OCR</span> to extract visible text.
              </p>
            )}
          </div>
        </div>
      </div>
    </div>
  );
};
