import { apiClient } from './client';

export interface DocumentRecentFile {
  filename: string;
  ext: string;
  size_bytes: number;
  modified_ts: number;
}

export interface DocumentStatusResponse {
  libraries: {
    pymupdf: boolean;
    pdfplumber: boolean;
    reportlab: boolean;
    python_docx: boolean;
    openpyxl: boolean;
    python_pptx: boolean;
  };
  ocr_available: boolean;
  output_dir: string;
  recent_files: DocumentRecentFile[];
  file_permission: {
    mode: string;
    granted: boolean;
  };
}

export interface DocumentTable {
  page?: number;
  slide?: number;
  table_index?: number;
  rows: string[][];
}

export interface DocumentSheet {
  name: string;
  headers: string[];
  rows: string[][];
  row_count: number;
}

export interface DocumentReadResponse {
  success: boolean;
  filename: string;
  doc_type: string;
  page_count: number;
  word_count: number;
  char_count: number;
  text: string;
  tables: DocumentTable[];
  sheets: DocumentSheet[];
  used_ocr: boolean;
  metadata: Record<string, unknown>;
  duration_ms: number;
  error: string | null;
}

export interface DocumentAIProcessResponse {
  success: boolean;
  mode: string;
  result: string;
  used_ai: boolean;
  model_used: string;
  truncated: boolean;
}

export interface DocumentCompareResponse {
  success: boolean;
  name_a: string;
  name_b: string;
  similarity_percent: number;
  added_lines: string[];
  removed_lines: string[];
  diff_preview: string;
  ai_summary: string;
  error: string | null;
}

export interface DocumentCreatePayload {
  doc_type: 'docx' | 'xlsx' | 'pptx' | 'pdf';
  title: string;
  topic?: string;
  instructions?: string;
  subtitle?: string;
  filename?: string;
  use_ai?: boolean;
}

export interface DocumentCreateResponse {
  success: boolean;
  filename: string;
  file_path: string;
  doc_type: string;
  size_bytes: number;
  summary: string;
  used_ai: boolean;
  download_url: string;
  error: string | null;
}

export const documentsApi = {
  async getDocumentStatus(): Promise<DocumentStatusResponse> {
    const res = await apiClient.get('/documents/status', { timeout: 10000 });
    return res.data;
  },

  async readUploadedDocument(
    file: File,
    runOcrIfScanned = true
  ): Promise<DocumentReadResponse> {
    const form = new FormData();
    form.append('file', file);
    form.append('run_ocr_if_scanned', String(runOcrIfScanned));
    const res = await apiClient.post('/documents/read', form, {
      headers: { 'Content-Type': 'multipart/form-data' },
      timeout: 45000,
    });
    return res.data;
  },

  async readDocumentByPath(
    filePath: string,
    runOcrIfScanned = true
  ): Promise<DocumentReadResponse> {
    const res = await apiClient.post(
      '/documents/read-path',
      { file_path: filePath, run_ocr_if_scanned: runOcrIfScanned },
      { timeout: 45000 }
    );
    return res.data;
  },

  async aiProcessDocument(payload: {
    text: string;
    mode: 'summarize' | 'key_points' | 'rewrite' | 'qa';
    instruction?: string;
    language?: string;
  }): Promise<DocumentAIProcessResponse> {
    const res = await apiClient.post('/documents/ai-process', payload, {
      timeout: 35000,
    });
    return res.data;
  },

  async compareDocuments(payload: {
    text_a: string;
    name_a: string;
    text_b: string;
    name_b: string;
    use_ai?: boolean;
  }): Promise<DocumentCompareResponse> {
    const res = await apiClient.post('/documents/compare', payload, {
      timeout: 35000,
    });
    return res.data;
  },

  async createOfficeDocument(
    payload: DocumentCreatePayload
  ): Promise<DocumentCreateResponse> {
    const res = await apiClient.post('/documents/create', payload, {
      timeout: 35000,
    });
    return res.data;
  },

  async convertDocument(
    file: File,
    targetFormat: 'pdf' | 'docx' | 'txt' | 'md' | 'csv' | 'xlsx'
  ): Promise<DocumentCreateResponse> {
    const form = new FormData();
    form.append('file', file);
    form.append('target_format', targetFormat);
    const res = await apiClient.post('/documents/convert', form, {
      headers: { 'Content-Type': 'multipart/form-data' },
      timeout: 45000,
    });
    return res.data;
  },

  async downloadDocument(filename: string): Promise<void> {
    const res = await apiClient.get(
      `/documents/download/${encodeURIComponent(filename)}`,
      { responseType: 'blob', timeout: 30000 }
    );
    const url = URL.createObjectURL(res.data as Blob);
    const anchor = document.createElement('a');
    anchor.href = url;
    anchor.download = filename;
    document.body.appendChild(anchor);
    anchor.click();
    anchor.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  },
};
