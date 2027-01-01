import React, { useRef, useState } from 'react';
import { Upload, Mic, MicOff, Square, X, FileText, Image as ImageIcon } from 'lucide-react';
import { api } from '../../../services/api';
import type { NavView } from '../../../context/SeyalAiContext';

interface FileDropConsoleProps {
  isListening: boolean;
  isMuted: boolean;
  isSpeaking: boolean;
  isTaskExecuting: boolean;
  onToggleMic: () => void;
  onInterrupt: () => void;
  onNavigate?: (view: NavView) => void;
  onLog?: (title: string, detail: string, status?: 'info' | 'success' | 'warning' | 'error') => void;
  onSpeak?: (text: string) => void;
}

const ACCEPTED_TYPES = '.pdf,.docx,.xlsx,.pptx,.txt,.md,.csv,.png,.jpg,.jpeg,.webp';

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export const FileDropConsole: React.FC<FileDropConsoleProps> = ({
  isListening,
  isMuted,
  isSpeaking,
  isTaskExecuting,
  onToggleMic,
  onInterrupt,
  onNavigate,
  onLog,
  onSpeak,
}) => {
  const inputRef = useRef<HTMLInputElement | null>(null);
  const [dragging, setDragging] = useState(false);
  const [droppedFile, setDroppedFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [statusMsg, setStatusMsg] = useState<string>('No file loaded');

  const isImage = Boolean(droppedFile && droppedFile.type.startsWith('image/'));

  const handleFile = async (file: File) => {
    setDroppedFile(file);
    setStatusMsg(`${file.name} (${formatBytes(file.size)})`);
    onLog?.('File Loaded', `${file.name} ready in Command Console`, 'info');

    if (file.type.startsWith('image/')) {
      setStatusMsg('Image ready — click Open Camera Vision');
      return;
    }

    if (typeof api.readUploadedDocument === 'function') {
      setBusy(true);
      setStatusMsg('Reading document...');
      try {
        const res = await api.readUploadedDocument(file);
        const words = res?.word_count ?? 0;
        const msg = `Loaded ${file.name} (${words} words).`;
        setStatusMsg(msg);
        onLog?.('Document Parsed', msg, 'success');
        onSpeak?.(`Sago, ${file.name} read panniten. ${words} words irukku.`);
      } catch {
        setStatusMsg('Loaded locally — open Docs Studio to inspect.');
      } finally {
        setBusy(false);
      }
    }
  };

  const onDrop = (e: React.DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    setDragging(false);
    const f = e.dataTransfer.files?.[0];
    if (f) void handleFile(f);
  };

  const clearFile = () => {
    setDroppedFile(null);
    setStatusMsg('No file loaded');
    if (inputRef.current) inputRef.current.value = '';
  };

  const canInterrupt = isSpeaking || isTaskExecuting;

  return (
    <div className="flex flex-col gap-2.5 h-full justify-between">
      {/* Drag-and-Drop Zone */}
      <div
        role="button"
        tabIndex={0}
        onClick={() => inputRef.current?.click()}
        onKeyDown={(e) => {
          if (e.key === 'Enter' || e.key === ' ') {
            e.preventDefault();
            inputRef.current?.click();
          }
        }}
        onDragOver={(e) => {
          e.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={onDrop}
        className={`relative rounded border border-dashed px-3 py-3 text-center transition-all cursor-pointer ${
          dragging
            ? 'border-cyan-300 bg-cyan-500/15 shadow-[0_0_18px_rgba(0,212,255,0.2)]'
            : 'border-cyan-500/35 bg-[#01101a]/70 hover:border-cyan-400/65 hover:bg-cyan-500/8'
        }`}
      >
        <input
          ref={inputRef}
          type="file"
          accept={ACCEPTED_TYPES}
          className="hidden"
          onChange={(e) => {
            const f = e.target.files?.[0];
            if (f) void handleFile(f);
          }}
        />
        {droppedFile ? (
          <div className="flex items-center justify-between gap-2 text-left">
            <div className="flex items-center gap-2 min-w-0">
              {isImage ? (
                <ImageIcon className="w-4 h-4 text-cyan-300 shrink-0" />
              ) : (
                <FileText className="w-4 h-4 text-cyan-300 shrink-0" />
              )}
              <div className="min-w-0">
                <div className="font-mono text-[10px] text-cyan-100 truncate">{droppedFile.name}</div>
                <div className="font-mono text-[9px] text-slate-400 truncate">
                  {busy ? 'Analyzing...' : statusMsg}
                </div>
              </div>
            </div>
            <button
              type="button"
              onClick={(e) => {
                e.stopPropagation();
                clearFile();
              }}
              className="p-1 rounded hover:bg-slate-800 text-slate-400 hover:text-rose-300 shrink-0"
              aria-label="Clear file"
            >
              <X className="w-3.5 h-3.5" />
            </button>
          </div>
        ) : (
          <div className="flex flex-col items-center justify-center gap-1 py-0.5">
            <div className="flex items-center gap-1.5 font-display text-[10px] tracking-[0.14em] text-cyan-200 uppercase">
              <Upload className="w-3.5 h-3.5 text-cyan-400" />
              + Drop a file or click
            </div>
            <span className="font-mono text-[9px] text-slate-500">
              PDF · DOCX · XLSX · PPTX · Image
            </span>
          </div>
        )}
      </div>

      {/* Contextual studio jump button if file is loaded */}
      {droppedFile && onNavigate && (
        <button
          type="button"
          onClick={() => onNavigate(isImage ? 'camera' : 'documents')}
          className="w-full py-1 px-2 rounded border border-cyan-500/35 bg-cyan-500/10 hover:bg-cyan-500/20 font-mono text-[9px] tracking-[0.14em] uppercase text-cyan-200 transition-colors cursor-pointer"
        >
          {isImage ? 'Open Camera Vision Studio' : 'Open Document Studio'}
        </button>
      )}

      {/* Dual Tactile Controls: MIC ACTIVE + INTERRUPT */}
      <div className="grid grid-cols-2 gap-2 pt-0.5">
        <button
          type="button"
          onClick={onToggleMic}
          className={`flex items-center justify-center gap-1.5 py-2 px-2 rounded border font-display text-[9px] tracking-[0.15em] uppercase transition-all cursor-pointer ${
            isListening && !isMuted
              ? 'bg-emerald-500/18 border-emerald-400/65 text-emerald-300 shadow-[0_0_16px_rgba(0,255,136,0.2)]'
              : isMuted
              ? 'bg-rose-500/12 border-rose-500/45 text-rose-300 hover:bg-rose-500/20'
              : 'bg-cyan-500/12 border-cyan-500/45 text-cyan-200 hover:bg-cyan-500/22'
          }`}
        >
          {isListening && !isMuted ? (
            <>
              <Mic className="w-3.5 h-3.5 animate-pulse" />
              Mic Active
            </>
          ) : isMuted ? (
            <>
              <MicOff className="w-3.5 h-3.5" />
              Mic Muted
            </>
          ) : (
            <>
              <Mic className="w-3.5 h-3.5" />
              Mic Ready
            </>
          )}
        </button>

        <button
          type="button"
          onClick={onInterrupt}
          disabled={!canInterrupt}
          className={`flex items-center justify-center gap-1.5 py-2 px-2 rounded border font-display text-[9px] tracking-[0.15em] uppercase transition-all ${
            canInterrupt
              ? 'bg-rose-500/20 border-rose-400/70 text-rose-200 hover:bg-rose-500/30 cursor-pointer shadow-[0_0_14px_rgba(255,51,85,0.22)]'
              : 'bg-slate-900/60 border-rose-500/25 text-rose-300/45 cursor-not-allowed'
          }`}
        >
          <Square className="w-3 h-3 fill-current" />
          Interrupt
        </button>
      </div>
    </div>
  );
};
