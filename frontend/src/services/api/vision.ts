import { apiClient } from './client';

export interface DetectedObjectItem {
  label: string;
  class_id: number;
  confidence: number;
  bbox: [number, number, number, number];
  track_id: number | null;
}

export interface DecodedCodeItem {
  kind: 'qr' | 'barcode';
  data: string;
  code_type: string;
  polygon: Array<[number, number]>;
}

export interface CameraStatusResponse {
  opencv_available: boolean;
  yolo_available: boolean;
  model_loaded: boolean;
  model_name: string;
  model_path: string;
  model_downloaded: boolean;
  model_load_error: string | null;
  qr_available: boolean;
  barcode_available: boolean;
  ocr_available: boolean;
  active_tracks_count: number;
  camera_permission: {
    mode: string;
    granted: boolean;
  };
}

export interface CameraAnalyzePayload {
  image_base64?: string;
  capture_local?: boolean;
  camera_index?: number;
  detect_objects?: boolean;
  track_objects?: boolean;
  scan_codes?: boolean;
  extract_ocr?: boolean;
  confidence?: number;
}

export interface CameraAnalyzeResponse {
  success: boolean;
  objects: DetectedObjectItem[];
  qr_codes: DecodedCodeItem[];
  barcodes: DecodedCodeItem[];
  ocr_text: string;
  ocr_blocks: Array<{
    text: string;
    x: number;
    y: number;
    width: number;
    height: number;
    line: number;
  }>;
  frame_width: number;
  frame_height: number;
  inference_ms: number;
  model_name: string;
  error: string | null;
}

export interface CameraAskPayload {
  question: string;
  image_base64?: string;
  capture_local?: boolean;
  camera_index?: number;
}

export interface CameraAskResponse {
  success: boolean;
  question: string;
  answer: string;
  used_vision_llm: boolean;
  model_used: string;
  analysis: CameraAnalyzeResponse | null;
}

export const visionApi = {
  async getCameraStatus(): Promise<CameraStatusResponse> {
    const res = await apiClient.get('/vision/camera/status', { timeout: 10000 });
    return res.data;
  },

  async analyzeCameraFrame(payload: CameraAnalyzePayload): Promise<CameraAnalyzeResponse> {
    const res = await apiClient.post('/vision/camera/analyze', payload, { timeout: 25000 });
    return res.data;
  },

  async askCameraVision(payload: CameraAskPayload): Promise<CameraAskResponse> {
    const res = await apiClient.post('/vision/camera/ask', payload, { timeout: 30000 });
    return res.data;
  },

  async resetCameraTracker(): Promise<{ status: string }> {
    const res = await apiClient.post('/vision/camera/reset', {}, { timeout: 10000 });
    return res.data;
  },
};
