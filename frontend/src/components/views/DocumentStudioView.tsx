import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  FileText,
  FileSpreadsheet,
  Presentation,
  FilePlus2,
  GitCompare,
  ArrowRightLeft,
  Upload,
  Download,
  Sparkles,
  Volume2,
  Copy,
  Check,
  RefreshCw,
  AlertCircle,
  FolderOpen,
} from 'lucide-react';
import { api } from '../../services/api';
import { useVoice } from '../../context/VoiceContext';
import type {
  DocumentAIProcessResponse,
  DocumentCompareResponse,
  DocumentCreateResponse,
  DocumentReadResponse,
  DocumentStatusResponse,
} from '../../services/api/documents';

type StudioTab = 'reader' | 'creator' | 'compare' | 'convert';
type CreateDocType = 'docx' | 'xlsx' | 'pptx' | 'pdf';
type ConvertTarget = 'pdf' | 'docx' | 'txt' | 'md' | 'csv' | 'xlsx';

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

function formatErr(err: unknown, fallback: string): string {
  const e = err as { code?: string; response?: { data?: { detail?: string } }; message?: string };
  const detail = e?.response?.data?.detail || e?.message || fallback;
  if (e?.code === 'ECONNABORTED' || /timeout/i.test(String(detail))) {
    return 'Request timed out — verify the backend server is running and responsive.';
  }
  return String(detail);
}

export const DocumentStudioView: React.FC = () => {
  const { speakText } = useVoice();

  const [tab, setTab] = useState<StudioTab>('reader');
  const [status, setStatus] = useState<DocumentStatusResponse | null>(null);
  const [statusLoading, setStatusLoading] = useState<boolean>(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [copiedKey, setCopiedKey] = useState<string | null>(null);

  // Reader & OCR state
  const readInputRef = useRef<HTMLInputElement | null>(null);
  const [localPath, setLocalPath] = useState<string>('');
  const [runOcr, setRunOcr] = useState<boolean>(true);
  const [reading, setReading] = useState<boolean>(false);
  const [readResult, setReadResult] = useState<DocumentReadResponse | null>(null);
  const [aiQuestion, setAiQuestion] = useState<string>('');
  const [aiBusy, setAiBusy] = useState<boolean>(false);
  const [aiResult, setAiResult] = useState<DocumentAIProcessResponse | null>(null);

  // AI Creator state
  const [docType, setDocType] = useState<CreateDocType>('docx');
  const [title, setTitle] = useState<string>('');
  const [subtitle, setSubtitle] = useState<string>('');
  const [topic, setTopic] = useState<string>('');
  const [instructions, setInstructions] = useState<string>('');
  const [useAiDraft, setUseAiDraft] = useState<boolean>(true);
  const [creating, setCreating] = useState<boolean>(false);
  const [createdDoc, setCreatedDoc] = useState<DocumentCreateResponse | null>(null);

  // Compare state
  const cmpFileARef = useRef<HTMLInputElement | null>(null);
  const cmpFileBRef = useRef<HTMLInputElement | null>(null);
  const [nameA, setNameA] = useState<string>('Document A');
  const [textA, setTextA] = useState<string>('');
  const [nameB, setNameB] = useState<string>('Document B');
  const [textB, setTextB] = useState<string>('');
  const [comparing, setComparing] = useState<boolean>(false);
  const [compareResult, setCompareResult] = useState<DocumentCompareResponse | null>(null);

  // Convert state
  const convInputRef = useRef<HTMLInputElement | null>(null);
  const [convFile, setConvFile] = useState<File | null>(null);
  const [targetFormat, setTargetFormat] = useState<ConvertTarget>('pdf');
  const [converting, setConverting] = useState<boolean>(false);
  const [convertedDoc, setConvertedDoc] = useState<DocumentCreateResponse | null>(null);

  const isMountedRef = useRef<boolean>(true);

  const fetchStatus = useCallback(async () => {
    setStatusLoading(true);
    try {
      const info = await api.getDocumentStatus();
      if (isMountedRef.current) {
        setStatus(info);
        setStatusLoading(false);
      }
    } catch {
      if (isMountedRef.current) {
        setStatusLoading(false);
      }
    }
  }, []);

  useEffect(() => {
    isMountedRef.current = true;
    void fetchStatus();
    return () => {
      isMountedRef.current = false;
    };
  }, [fetchStatus]);

  const handleCopy = async (text: string, key: string) => {
    try {
      await navigator.clipboard.writeText(text);
      setCopiedKey(key);
      window.setTimeout(() => setCopiedKey(null), 1500);
    } catch {
      // ignore
    }
  };

  const handleReadUpload = async (ev: React.ChangeEvent<HTMLInputElement>) => {
    const file = ev.target.files?.[0];
    ev.target.value = '';
    if (!file) return;
    setReading(true);
    setErrorMsg(null);
    setAiResult(null);
    try {
      const res = await api.readUploadedDocument(file, runOcr);
      if (isMountedRef.current) setReadResult(res);
    } catch (err: unknown) {
      if (isMountedRef.current) setErrorMsg(formatErr(err, 'Could not read uploaded document.'));
    } finally {
      if (isMountedRef.current) setReading(false);
    }
  };

  const handleReadPath = async () => {
    if (!localPath.trim()) {
      setErrorMsg('Enter a full local file path to read.');
      return;
    }
    setReading(true);
    setErrorMsg(null);
    setAiResult(null);
    try {
      const res = await api.readDocumentByPath(localPath.trim(), runOcr);
      if (isMountedRef.current) setReadResult(res);
    } catch (err: unknown) {
      if (isMountedRef.current) setErrorMsg(formatErr(err, 'Could not read file path.'));
    } finally {
      if (isMountedRef.current) setReading(false);
    }
  };

  const handleAiProcess = async (mode: 'summarize' | 'key_points' | 'rewrite' | 'qa') => {
    if (!readResult?.text?.trim()) {
      setErrorMsg('Load a document with extracted text first.');
      return;
    }
    setAiBusy(true);
    setErrorMsg(null);
    try {
      const res = await api.aiProcessDocument({
        text: readResult.text,
        mode,
        instruction: aiQuestion.trim(),
      });
      if (isMountedRef.current) {
        setAiResult(res);
        if (res.result && mode === 'summarize') {
          void speakText(res.result.slice(0, 320));
        }
      }
    } catch (err: unknown) {
      if (isMountedRef.current) setErrorMsg(formatErr(err, 'AI processing failed.'));
    } finally {
      if (isMountedRef.current) setAiBusy(false);
    }
  };

  const handleCreateDoc = async () => {
    if (!title.trim()) {
      setErrorMsg('Please enter a document title.');
      return;
    }
    setCreating(true);
    setErrorMsg(null);
    try {
      const res = await api.createOfficeDocument({
        doc_type: docType,
        title: title.trim(),
        subtitle: subtitle.trim(),
        topic: topic.trim(),
        instructions: instructions.trim(),
        use_ai: useAiDraft,
      });
      if (isMountedRef.current) {
        setCreatedDoc(res);
        void fetchStatus();
        void speakText(`${res.doc_type.toUpperCase()} document ready: ${res.filename}`);
      }
    } catch (err: unknown) {
      if (isMountedRef.current) setErrorMsg(formatErr(err, 'Failed to create document.'));
    } finally {
      if (isMountedRef.current) setCreating(false);
    }
  };

  const handleCompareUpload = async (
    ev: React.ChangeEvent<HTMLInputElement>,
    slot: 'A' | 'B'
  ) => {
    const file = ev.target.files?.[0];
    ev.target.value = '';
    if (!file) return;
    setErrorMsg(null);
    try {
      const res = await api.readUploadedDocument(file, true);
      if (!isMountedRef.current) return;
      if (slot === 'A') {
        setNameA(res.filename);
        setTextA(res.text);
      } else {
        setNameB(res.filename);
        setTextB(res.text);
      }
    } catch (err: unknown) {
      if (isMountedRef.current) setErrorMsg(formatErr(err, `Could not read Document ${slot}.`));
    }
  };

  const handleCompare = async () => {
    if (!textA.trim() || !textB.trim()) {
      setErrorMsg('Provide text or upload files for both Document A and Document B.');
      return;
    }
    setComparing(true);
    setErrorMsg(null);
    try {
      const res = await api.compareDocuments({
        text_a: textA,
        name_a: nameA,
        text_b: textB,
        name_b: nameB,
        use_ai: true,
      });
      if (isMountedRef.current) setCompareResult(res);
    } catch (err: unknown) {
      if (isMountedRef.current) setErrorMsg(formatErr(err, 'Document comparison failed.'));
    } finally {
      if (isMountedRef.current) setComparing(false);
    }
  };

  const handleConvert = async () => {
    if (!convFile) {
      setErrorMsg('Select a document or image file to convert.');
      return;
    }
    setConverting(true);
    setErrorMsg(null);
    try {
      const res = await api.convertDocument(convFile, targetFormat);
      if (isMountedRef.current) {
        setConvertedDoc(res);
        void fetchStatus();
      }
    } catch (err: unknown) {
      if (isMountedRef.current) setErrorMsg(formatErr(err, 'Conversion failed.'));
    } finally {
      if (isMountedRef.current) setConverting(false);
    }
  };

  const handleDownload = async (filename: string) => {
    setErrorMsg(null);
    try {
      await api.downloadDocument(filename);
    } catch (err: unknown) {
      setErrorMsg(formatErr(err, `Download failed for ${filename}.`));
    }
  };

  const libs = status?.libraries;

  return (
    <div className="space-y-4">
      {/* Top Banner */}
      <div className="glass-panel p-4 border border-cyan-500/25 bg-slate-950/70 rounded-2xl flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <div className="w-10 h-10 rounded-xl bg-cyan-500/15 border border-cyan-400/40 flex items-center justify-center shadow-[0_0_20px_rgba(34,211,238,0.2)]">
            <FileText className="w-5 h-5 text-cyan-300" />
          </div>
          <div>
            <h2 className="font-display text-lg font-bold tracking-wider text-white">
              Document &amp; Office <span className="text-cyan-400">AI Studio</span>
            </h2>
            <p className="text-xs text-slate-400 font-mono">
              PDF · Word (.docx) · Excel (.xlsx) · PowerPoint (.pptx) · OCR · Compare · Convert
            </p>
          </div>
        </div>

        {/* Status Pills */}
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
                { label: 'PDF', ok: libs ? libs.pymupdf && libs.reportlab : null },
                { label: 'DOCX', ok: libs ? libs.python_docx : null },
                { label: 'XLSX', ok: libs ? libs.openpyxl : null },
                { label: 'PPTX', ok: libs ? libs.python_pptx : null },
                { label: 'OCR', ok: status ? status.ocr_available : null },
                { label: 'PERM', ok: status ? status.file_permission.granted : null },
              ].map((pill) => (
                <span
                  key={pill.label}
                  className={`px-2 py-1 rounded-full border ${
                    pill.ok === null
                      ? 'bg-slate-900 border-slate-700 text-slate-400'
                      : pill.ok
                        ? 'bg-emerald-950/50 border-emerald-500/40 text-emerald-300'
                        : 'bg-rose-950/50 border-rose-500/40 text-rose-300'
                  }`}
                >
                  {pill.label}: {pill.ok === null ? '...' : pill.ok ? 'OK' : 'OFF'}
                </span>
              ))}
            </>
          )}
        </div>
      </div>

      {/* Tab Navigation */}
      <div className="flex flex-wrap gap-2">
        {[
          { id: 'reader', label: 'Reader & OCR', icon: FileText },
          { id: 'creator', label: 'AI Creator', icon: FilePlus2 },
          { id: 'compare', label: 'Compare', icon: GitCompare },
          { id: 'convert', label: 'Convert & Files', icon: ArrowRightLeft },
        ].map((item) => {
          const Icon = item.icon;
          const active = tab === item.id;
          return (
            <button
              key={item.id}
              type="button"
              onClick={() => setTab(item.id as StudioTab)}
              className={`px-3.5 py-2 rounded-xl text-xs font-semibold flex items-center gap-1.5 border transition-all cursor-pointer ${
                active
                  ? 'bg-cyan-500/20 border-cyan-400/60 text-cyan-200 shadow-[0_0_14px_rgba(34,211,238,0.18)]'
                  : 'bg-slate-950/70 border-slate-800 text-slate-300 hover:border-cyan-500/30'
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

      {/* TAB 1: READER & OCR */}
      {tab === 'reader' && (
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
          <div className="lg:col-span-2 space-y-4">
            <div className="glass-panel rounded-2xl border border-cyan-500/25 bg-slate-950/80 p-4 space-y-3">
              <div className="flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  onClick={() => readInputRef.current?.click()}
                  disabled={reading}
                  className="px-4 py-2 rounded-xl bg-cyan-500/20 hover:bg-cyan-500/30 border border-cyan-400/50 text-cyan-200 text-xs font-semibold flex items-center gap-1.5 cursor-pointer"
                >
                  <Upload className="w-3.5 h-3.5" />
                  {reading ? 'Reading...' : 'Upload PDF / Office / Image'}
                </button>
                <input
                  ref={readInputRef}
                  type="file"
                  accept=".pdf,.docx,.xlsx,.csv,.pptx,.txt,.md,.json,.png,.jpg,.jpeg,.webp,.bmp"
                  onChange={(e) => void handleReadUpload(e)}
                  className="hidden"
                />

                <label className="flex items-center gap-1.5 text-xs text-slate-300 ml-2 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={runOcr}
                    onChange={(e) => setRunOcr(e.target.checked)}
                    className="accent-cyan-400"
                  />
                  Auto WinRT OCR on scanned pages
                </label>
              </div>

              <div className="flex gap-2">
                <input
                  type="text"
                  value={localPath}
                  onChange={(e) => setLocalPath(e.target.value)}
                  placeholder="Or paste local file path (e.g. D:\docs\report.pdf)..."
                  className="flex-1 bg-slate-900 border border-slate-700 focus:border-cyan-400 rounded-xl px-3 py-2 text-xs text-slate-100 outline-none"
                />
                <button
                  type="button"
                  onClick={() => void handleReadPath()}
                  disabled={reading}
                  className="px-3.5 py-2 rounded-xl bg-slate-900 hover:bg-slate-800 border border-slate-700 text-slate-200 text-xs font-medium cursor-pointer"
                >
                  Read Path
                </button>
              </div>
            </div>

            {readResult && (
              <div className="glass-panel rounded-2xl border border-cyan-500/25 bg-slate-950/80 p-4 space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <h3 className="text-sm font-semibold text-white">{readResult.filename}</h3>
                    <p className="text-[11px] font-mono text-slate-400">
                      {readResult.doc_type.toUpperCase()} · {readResult.page_count} page/sheet(s) ·{' '}
                      {readResult.word_count} words · {readResult.duration_ms.toFixed(0)} ms
                      {readResult.used_ocr ? ' · WinRT OCR' : ''}
                    </p>
                  </div>
                  <button
                    type="button"
                    onClick={() => void handleCopy(readResult.text, 'read')}
                    className="px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-xs text-cyan-300 flex items-center gap-1 cursor-pointer"
                  >
                    {copiedKey === 'read' ? <Check className="w-3 h-3" /> : <Copy className="w-3 h-3" />}
                    {copiedKey === 'read' ? 'Copied' : 'Copy'}
                  </button>
                </div>

                <pre className="text-xs font-mono text-slate-200 whitespace-pre-wrap break-words bg-slate-900/80 border border-slate-800 rounded-xl p-3 max-h-96 overflow-y-auto">
                  {readResult.text || '(No text extracted)'}
                </pre>

                {readResult.sheets.length > 0 && (
                  <div className="space-y-2">
                    <h4 className="text-xs font-tech font-bold uppercase text-cyan-300">
                      Spreadsheet Preview ({readResult.sheets[0].name})
                    </h4>
                    <div className="overflow-x-auto border border-slate-800 rounded-xl">
                      <table className="w-full text-[11px] font-mono text-left">
                        <thead className="bg-slate-900 text-cyan-300">
                          <tr>
                            {readResult.sheets[0].headers.map((h, i) => (
                              <th key={i} className="px-2.5 py-1.5 border-b border-slate-800">
                                {h}
                              </th>
                            ))}
                          </tr>
                        </thead>
                        <tbody>
                          {readResult.sheets[0].rows.slice(0, 15).map((r, ri) => (
                            <tr key={ri} className="border-b border-slate-800/50 text-slate-300">
                              {r.map((c, ci) => (
                                <td key={ci} className="px-2.5 py-1.5">
                                  {c}
                                </td>
                              ))}
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </div>
                )}
              </div>
            )}
          </div>

          {/* AI Assistant Sidebar */}
          <div className="glass-panel rounded-2xl border border-cyan-500/25 bg-slate-950/80 p-4 space-y-3 h-fit">
            <h3 className="text-xs font-tech font-bold uppercase tracking-wider text-cyan-300 flex items-center gap-1.5">
              <Sparkles className="w-3.5 h-3.5" />
              AI Document Actions
            </h3>

            <div className="grid grid-cols-3 gap-1.5">
              {[
                { id: 'summarize', label: 'Summarize' },
                { id: 'key_points', label: 'Key Points' },
                { id: 'rewrite', label: 'Rewrite' },
              ].map((action) => (
                <button
                  key={action.id}
                  type="button"
                  disabled={aiBusy || !readResult?.text}
                  onClick={() =>
                    void handleAiProcess(action.id as 'summarize' | 'key_points' | 'rewrite')
                  }
                  className="px-2 py-2 rounded-lg bg-slate-900 hover:bg-slate-800 disabled:opacity-40 border border-slate-700 text-[11px] font-medium text-cyan-200 cursor-pointer"
                >
                  {action.label}
                </button>
              ))}
            </div>

            <div className="space-y-2">
              <input
                type="text"
                value={aiQuestion}
                onChange={(e) => setAiQuestion(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter') void handleAiProcess('qa');
                }}
                placeholder="Ask a question about this document..."
                className="w-full bg-slate-900 border border-slate-700 focus:border-cyan-400 rounded-xl px-3 py-2 text-xs text-slate-100 outline-none"
              />
              <button
                type="button"
                disabled={aiBusy || !readResult?.text}
                onClick={() => void handleAiProcess('qa')}
                className="w-full py-2 rounded-xl bg-cyan-500/20 hover:bg-cyan-500/30 disabled:opacity-40 border border-cyan-400/50 text-xs font-semibold text-cyan-200 cursor-pointer"
              >
                {aiBusy ? 'Analyzing...' : 'Ask Seyal'}
              </button>
            </div>

            {aiResult && (
              <div className="rounded-xl bg-cyan-950/30 border border-cyan-500/30 p-3 space-y-2">
                <div className="flex items-center justify-between text-[10px] font-mono text-slate-400">
                  <span>
                    {aiResult.mode.toUpperCase()} · {aiResult.used_ai ? aiResult.model_used : 'Offline fallback'}
                  </span>
                  <button
                    type="button"
                    onClick={() => void speakText(aiResult.result)}
                    className="p-1 rounded bg-cyan-500/15 text-cyan-300 cursor-pointer"
                    title="Speak aloud"
                  >
                    <Volume2 className="w-3.5 h-3.5" />
                  </button>
                </div>
                <p className="text-xs text-slate-100 whitespace-pre-wrap leading-relaxed">
                  {aiResult.result}
                </p>
              </div>
            )}
          </div>
        </div>
      )}

      {/* TAB 2: AI CREATOR */}
      {tab === 'creator' && (
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
          <div className="lg:col-span-2 glass-panel rounded-2xl border border-cyan-500/25 bg-slate-950/80 p-5 space-y-4">
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
              {[
                { id: 'docx', label: 'Word (.docx)', icon: FileText },
                { id: 'xlsx', label: 'Excel (.xlsx)', icon: FileSpreadsheet },
                { id: 'pptx', label: 'PowerPoint (.pptx)', icon: Presentation },
                { id: 'pdf', label: 'PDF (.pdf)', icon: FileText },
              ].map((opt) => {
                const Icon = opt.icon;
                const active = docType === opt.id;
                return (
                  <button
                    key={opt.id}
                    type="button"
                    onClick={() => setDocType(opt.id as CreateDocType)}
                    className={`p-3 rounded-xl border text-xs font-semibold flex flex-col items-center gap-1.5 cursor-pointer transition-all ${
                      active
                        ? 'bg-cyan-500/20 border-cyan-400 text-cyan-200'
                        : 'bg-slate-900/80 border-slate-800 text-slate-300 hover:border-cyan-500/30'
                    }`}
                  >
                    <Icon className="w-5 h-5" />
                    {opt.label}
                  </button>
                );
              })}
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div className="space-y-1">
                <label className="text-[11px] font-mono text-slate-400">Title *</label>
                <input
                  type="text"
                  value={title}
                  onChange={(e) => setTitle(e.target.value)}
                  placeholder="e.g. Seyal AI 2027 Roadmap"
                  className="w-full bg-slate-900 border border-slate-700 focus:border-cyan-400 rounded-xl px-3 py-2 text-xs text-slate-100 outline-none"
                />
              </div>
              <div className="space-y-1">
                <label className="text-[11px] font-mono text-slate-400">Subtitle (optional)</label>
                <input
                  type="text"
                  value={subtitle}
                  onChange={(e) => setSubtitle(e.target.value)}
                  placeholder="e.g. Prepared by Sago"
                  className="w-full bg-slate-900 border border-slate-700 focus:border-cyan-400 rounded-xl px-3 py-2 text-xs text-slate-100 outline-none"
                />
              </div>
            </div>

            <div className="space-y-1">
              <label className="text-[11px] font-mono text-slate-400">
                Topic / Content (or CSV rows for Excel)
              </label>
              <textarea
                rows={4}
                value={topic}
                onChange={(e) => setTopic(e.target.value)}
                placeholder="Describe what you want inside the document, or paste comma-separated rows for Excel..."
                className="w-full bg-slate-900 border border-slate-700 focus:border-cyan-400 rounded-xl px-3 py-2 text-xs text-slate-100 outline-none resize-none"
              />
            </div>

            <div className="space-y-1">
              <label className="text-[11px] font-mono text-slate-400">
                Extra Instructions (optional)
              </label>
              <textarea
                rows={2}
                value={instructions}
                onChange={(e) => setInstructions(e.target.value)}
                placeholder="e.g. 5 slides, professional tone, include Tamil summary..."
                className="w-full bg-slate-900 border border-slate-700 focus:border-cyan-400 rounded-xl px-3 py-2 text-xs text-slate-100 outline-none resize-none"
              />
            </div>

            <div className="flex flex-wrap items-center justify-between gap-3">
              <label className="flex items-center gap-2 text-xs text-slate-300 cursor-pointer">
                <input
                  type="checkbox"
                  checked={useAiDraft}
                  onChange={(e) => setUseAiDraft(e.target.checked)}
                  className="accent-cyan-400"
                />
                Draft structured content with AI (falls back to template offline)
              </label>

              <button
                type="button"
                onClick={() => void handleCreateDoc()}
                disabled={creating || !title.trim()}
                className="px-5 py-2.5 rounded-xl bg-cyan-500/20 hover:bg-cyan-500/30 disabled:opacity-40 border border-cyan-400/60 text-cyan-200 text-xs font-bold flex items-center gap-2 cursor-pointer"
              >
                <Sparkles className="w-4 h-4" />
                {creating ? 'Generating...' : `Generate ${docType.toUpperCase()}`}
              </button>
            </div>
          </div>

          <div className="glass-panel rounded-2xl border border-cyan-500/25 bg-slate-950/80 p-4 space-y-3 h-fit">
            <h3 className="text-xs font-tech font-bold uppercase tracking-wider text-cyan-300 flex items-center gap-1.5">
              <FolderOpen className="w-3.5 h-3.5" />
              Output Summary
            </h3>
            {createdDoc ? (
              <div className="rounded-xl bg-emerald-950/30 border border-emerald-500/35 p-3 space-y-2.5">
                <p className="text-xs font-semibold text-emerald-200">{createdDoc.filename}</p>
                <p className="text-[11px] text-slate-300">{createdDoc.summary}</p>
                <p className="text-[10px] font-mono text-slate-400 break-all">
                  {createdDoc.file_path}
                </p>
                <div className="flex items-center justify-between pt-1">
                  <span className="text-[10px] font-mono text-emerald-300">
                    {formatBytes(createdDoc.size_bytes)} · {createdDoc.used_ai ? 'AI Drafted' : 'Structured'}
                  </span>
                  <button
                    type="button"
                    onClick={() => void handleDownload(createdDoc.filename)}
                    className="px-3 py-1.5 rounded-lg bg-emerald-500/20 hover:bg-emerald-500/30 border border-emerald-400/50 text-xs text-emerald-200 flex items-center gap-1 cursor-pointer"
                  >
                    <Download className="w-3.5 h-3.5" /> Download
                  </button>
                </div>
              </div>
            ) : (
              <p className="text-xs text-slate-500">
                Generated files are saved in{' '}
                <span className="font-mono text-slate-300 break-all">
                  {status?.output_dir || 'Documents\\Seyal_AI_Docs'}
                </span>
              </p>
            )}
          </div>
        </div>
      )}

      {/* TAB 3: COMPARE */}
      {tab === 'compare' && (
        <div className="space-y-4">
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            <div className="glass-panel rounded-2xl border border-cyan-500/25 bg-slate-950/80 p-4 space-y-2.5">
              <div className="flex items-center justify-between">
                <span className="text-xs font-semibold text-cyan-300">{nameA}</span>
                <button
                  type="button"
                  onClick={() => cmpFileARef.current?.click()}
                  className="px-2.5 py-1 rounded-lg bg-slate-900 border border-slate-700 text-[11px] text-slate-200 flex items-center gap-1 cursor-pointer"
                >
                  <Upload className="w-3 h-3" /> Upload A
                </button>
                <input
                  ref={cmpFileARef}
                  type="file"
                  accept=".pdf,.docx,.xlsx,.csv,.pptx,.txt,.md,.png,.jpg,.jpeg"
                  onChange={(e) => void handleCompareUpload(e, 'A')}
                  className="hidden"
                />
              </div>
              <textarea
                rows={7}
                value={textA}
                onChange={(e) => setTextA(e.target.value)}
                placeholder="Upload Document A or paste text here..."
                className="w-full bg-slate-900 border border-slate-700 rounded-xl p-2.5 text-xs font-mono text-slate-100 outline-none resize-none"
              />
            </div>

            <div className="glass-panel rounded-2xl border border-cyan-500/25 bg-slate-950/80 p-4 space-y-2.5">
              <div className="flex items-center justify-between">
                <span className="text-xs font-semibold text-cyan-300">{nameB}</span>
                <button
                  type="button"
                  onClick={() => cmpFileBRef.current?.click()}
                  className="px-2.5 py-1 rounded-lg bg-slate-900 border border-slate-700 text-[11px] text-slate-200 flex items-center gap-1 cursor-pointer"
                >
                  <Upload className="w-3 h-3" /> Upload B
                </button>
                <input
                  ref={cmpFileBRef}
                  type="file"
                  accept=".pdf,.docx,.xlsx,.csv,.pptx,.txt,.md,.png,.jpg,.jpeg"
                  onChange={(e) => void handleCompareUpload(e, 'B')}
                  className="hidden"
                />
              </div>
              <textarea
                rows={7}
                value={textB}
                onChange={(e) => setTextB(e.target.value)}
                placeholder="Upload Document B or paste text here..."
                className="w-full bg-slate-900 border border-slate-700 rounded-xl p-2.5 text-xs font-mono text-slate-100 outline-none resize-none"
              />
            </div>
          </div>

          <button
            type="button"
            onClick={() => void handleCompare()}
            disabled={comparing || !textA.trim() || !textB.trim()}
            className="px-5 py-2.5 rounded-xl bg-cyan-500/20 hover:bg-cyan-500/30 disabled:opacity-40 border border-cyan-400/60 text-xs font-bold text-cyan-200 flex items-center gap-2 cursor-pointer"
          >
            <GitCompare className="w-4 h-4" />
            {comparing ? 'Comparing...' : 'Compare Documents'}
          </button>

          {compareResult && (
            <div className="glass-panel rounded-2xl border border-cyan-500/25 bg-slate-950/80 p-4 space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="text-sm font-semibold text-white">
                  Similarity:{' '}
                  <span className="text-cyan-400 font-mono">
                    {compareResult.similarity_percent.toFixed(1)}%
                  </span>
                </div>
                <div className="text-xs font-mono flex gap-3">
                  <span className="text-emerald-400">+{compareResult.added_lines.length} added</span>
                  <span className="text-rose-400">-{compareResult.removed_lines.length} removed</span>
                </div>
              </div>
              <div className="w-full h-2 rounded-full bg-slate-800 overflow-hidden">
                <div
                  className="h-full bg-cyan-400"
                  style={{ width: `${Math.min(100, compareResult.similarity_percent)}%` }}
                />
              </div>
              {compareResult.ai_summary && (
                <div className="rounded-xl bg-cyan-950/30 border border-cyan-500/30 p-3 text-xs text-slate-100 whitespace-pre-wrap">
                  {compareResult.ai_summary}
                </div>
              )}
              {compareResult.diff_preview && (
                <pre className="text-[11px] font-mono bg-slate-900 border border-slate-800 rounded-xl p-3 max-h-72 overflow-auto text-slate-300">
                  {compareResult.diff_preview}
                </pre>
              )}
            </div>
          )}
        </div>
      )}

      {/* TAB 4: CONVERT & RECENT FILES */}
      {tab === 'convert' && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          <div className="glass-panel rounded-2xl border border-cyan-500/25 bg-slate-950/80 p-5 space-y-4">
            <h3 className="text-xs font-tech font-bold uppercase tracking-wider text-cyan-300">
              Format Converter
            </h3>
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                onClick={() => convInputRef.current?.click()}
                className="px-4 py-2 rounded-xl bg-slate-900 hover:bg-slate-800 border border-slate-700 text-xs text-slate-200 flex items-center gap-1.5 cursor-pointer"
              >
                <Upload className="w-3.5 h-3.5 text-cyan-400" />
                {convFile ? convFile.name : 'Choose source file'}
              </button>
              <input
                ref={convInputRef}
                type="file"
                accept=".pdf,.docx,.xlsx,.csv,.pptx,.txt,.md,.png,.jpg,.jpeg,.webp"
                onChange={(e) => {
                  const f = e.target.files?.[0] || null;
                  setConvFile(f);
                  e.target.value = '';
                }}
                className="hidden"
              />
            </div>

            <div className="flex flex-wrap items-center gap-3">
              <span className="text-xs text-slate-400">Convert to:</span>
              <select
                value={targetFormat}
                onChange={(e) => setTargetFormat(e.target.value as ConvertTarget)}
                className="bg-slate-900 border border-slate-700 rounded-lg px-3 py-1.5 text-xs text-slate-100 outline-none focus:border-cyan-400"
              >
                <option value="pdf">PDF (.pdf)</option>
                <option value="docx">Word (.docx)</option>
                <option value="xlsx">Excel (.xlsx)</option>
                <option value="csv">CSV (.csv)</option>
                <option value="md">Markdown (.md)</option>
                <option value="txt">Plain Text (.txt)</option>
              </select>

              <button
                type="button"
                disabled={converting || !convFile}
                onClick={() => void handleConvert()}
                className="px-4 py-2 rounded-xl bg-cyan-500/20 hover:bg-cyan-500/30 disabled:opacity-40 border border-cyan-400/50 text-xs font-semibold text-cyan-200 cursor-pointer"
              >
                {converting ? 'Converting...' : 'Convert'}
              </button>
            </div>

            {convertedDoc && (
              <div className="rounded-xl bg-emerald-950/30 border border-emerald-500/35 p-3 flex items-center justify-between gap-2">
                <div>
                  <p className="text-xs font-semibold text-emerald-200">{convertedDoc.filename}</p>
                  <p className="text-[11px] text-slate-300">{formatBytes(convertedDoc.size_bytes)}</p>
                </div>
                <button
                  type="button"
                  onClick={() => void handleDownload(convertedDoc.filename)}
                  className="px-3 py-1.5 rounded-lg bg-emerald-500/20 border border-emerald-400/50 text-xs text-emerald-200 flex items-center gap-1 cursor-pointer"
                >
                  <Download className="w-3.5 h-3.5" /> Download
                </button>
              </div>
            )}
          </div>

          <div className="glass-panel rounded-2xl border border-cyan-500/25 bg-slate-950/80 p-5 space-y-3">
            <div className="flex items-center justify-between">
              <h3 className="text-xs font-tech font-bold uppercase tracking-wider text-cyan-300">
                Recent Generated Files
              </h3>
              <button
                type="button"
                onClick={() => void fetchStatus()}
                className="p-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-300 cursor-pointer"
                title="Refresh list"
              >
                <RefreshCw className="w-3.5 h-3.5" />
              </button>
            </div>

            {status?.recent_files && status.recent_files.length > 0 ? (
              <div className="space-y-2 max-h-80 overflow-y-auto pr-1">
                {status.recent_files.map((f) => (
                  <div
                    key={f.filename}
                    className="rounded-lg bg-slate-900/80 border border-slate-800 px-3 py-2 flex items-center justify-between gap-2"
                  >
                    <div className="min-w-0">
                      <p className="text-xs text-slate-100 truncate">{f.filename}</p>
                      <p className="text-[10px] font-mono text-slate-400">
                        {f.ext.toUpperCase()} · {formatBytes(f.size_bytes)}
                      </p>
                    </div>
                    <button
                      type="button"
                      onClick={() => void handleDownload(f.filename)}
                      className="p-1.5 rounded-lg bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-500/30 text-cyan-300 shrink-0 cursor-pointer"
                      title="Download"
                    >
                      <Download className="w-3.5 h-3.5" />
                    </button>
                  </div>
                ))}
              </div>
            ) : (
              <p className="text-xs text-slate-500">No generated files yet.</p>
            )}
          </div>
        </div>
      )}
    </div>
  );
};
