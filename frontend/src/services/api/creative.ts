import { apiClient } from './client';

export interface CreativeAssetItem {
  category: 'meshes' | 'images' | 'blender';
  filename: string;
  ext: string;
  size_bytes: number;
  modified_ts: number;
}

export interface CreativeStatusResponse {
  trimesh_available: boolean;
  pil_available: boolean;
  gemini_image_available: boolean;
  blender_installed: boolean;
  blender_path: string | null;
  presets: string[];
  image_models: string[];
  output_dir: string;
  recent_assets: CreativeAssetItem[];
  file_permission: {
    mode: string;
    granted: boolean;
  };
}

export interface MeshResultResponse {
  success: boolean;
  preset: string;
  filename: string;
  file_path: string;
  format: string;
  vertices_count: number;
  faces_count: number;
  bounds: number[][];
  is_watertight: boolean;
  size_bytes: number;
  summary: string;
  asset_url: string;
  error: string | null;
}

export interface ImageGenResponse {
  success: boolean;
  prompt: string;
  filename: string;
  file_path: string;
  mime: string;
  width: number;
  height: number;
  size_bytes: number;
  model_used: string;
  used_ai: boolean;
  image_base64: string;
  caption: string;
  asset_url: string;
  error: string | null;
}

export interface BlenderScriptResponse {
  success: boolean;
  preset: string;
  filename: string;
  file_path: string;
  script_code: string;
  used_ai: boolean;
  blender_executed: boolean;
  blender_output: string;
  asset_url: string;
  error: string | null;
}

export const creativeApi = {
  async getCreativeStatus(): Promise<CreativeStatusResponse> {
    const res = await apiClient.get('/creative/status', { timeout: 10000 });
    return res.data;
  },

  async generate3DMesh(payload: {
    preset: string;
    format: 'glb' | 'obj' | 'stl';
    scale?: number;
    detail?: number;
    filename?: string;
  }): Promise<MeshResultResponse> {
    const res = await apiClient.post('/creative/mesh/generate', payload, { timeout: 30000 });
    return res.data;
  },

  async convert3DMesh(file: File, targetFormat: 'glb' | 'obj' | 'stl'): Promise<MeshResultResponse> {
    const form = new FormData();
    form.append('file', file);
    form.append('target_format', targetFormat);
    const res = await apiClient.post('/creative/mesh/convert', form, {
      headers: { 'Content-Type': 'multipart/form-data' },
      timeout: 30000,
    });
    return res.data;
  },

  async generateBlenderScript(payload: {
    prompt?: string;
    preset?: string;
    use_ai?: boolean;
    execute_in_blender?: boolean;
  }): Promise<BlenderScriptResponse> {
    const res = await apiClient.post('/creative/blender/script', payload, { timeout: 35000 });
    return res.data;
  },

  async generateAIImage(payload: {
    prompt: string;
    style?: string;
    aspect_ratio?: '1:1' | '16:9' | '9:16';
  }): Promise<ImageGenResponse> {
    const res = await apiClient.post('/creative/image/generate', payload, { timeout: 45000 });
    return res.data;
  },

  async editImage(
    file: File,
    filterMode: 'none' | 'upscale_2x' | 'sharpen' | 'cyber_cyan' | 'grayscale',
    outputFormat: 'png' | 'jpg' | 'webp' = 'png'
  ): Promise<ImageGenResponse> {
    const form = new FormData();
    form.append('file', file);
    form.append('filter_mode', filterMode);
    form.append('output_format', outputFormat);
    const res = await apiClient.post('/creative/image/edit', form, {
      headers: { 'Content-Type': 'multipart/form-data' },
      timeout: 30000,
    });
    return res.data;
  },

  async fetchAssetBlob(category: 'meshes' | 'images' | 'blender', filename: string): Promise<Blob> {
    const res = await apiClient.get(
      `/creative/assets/${encodeURIComponent(category)}/${encodeURIComponent(filename)}`,
      { responseType: 'blob', timeout: 30000 }
    );
    return res.data as Blob;
  },

  async downloadAsset(category: 'meshes' | 'images' | 'blender', filename: string): Promise<void> {
    const blob = await creativeApi.fetchAssetBlob(category, filename);
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement('a');
    anchor.href = url;
    anchor.download = filename;
    document.body.appendChild(anchor);
    anchor.click();
    anchor.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  },
};
