import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  Globe,
  Search,
  ArrowLeft,
  ArrowRight,
  RotateCw,
  Plus,
  X,
  PowerOff,
  MousePointerClick,
  Keyboard,
  ArrowUp,
  ArrowDown,
  FileText,
  Sparkles,
  Volume2,
  Copy,
  Check,
  ExternalLink,
  Trash2,
  ShieldAlert,
  RefreshCw,
  AlertCircle,
  BookOpen,
  Download,
} from 'lucide-react';
import { api } from '../../services/api';
import { useVoice } from '../../context/VoiceContext';
import type {
  BrowserPageContentResponse,
  BrowserStatusResponse,
  BrowserTabItem,
  ResearchHistoryItem,
  ResearchResultData,
} from '../../services/api/browser';

type StudioTab = 'browser' | 'research';

const QUICK_RESEARCH_TOPICS = [
  'Latest open-source AI agents 2026',
  'Playwright vs Selenium performance',
  'Edge AI inference on Windows laptops',
];

function formatErr(err: unknown, fallback: string): string {
  const e = err as { code?: string; response?: { data?: { detail?: string } }; message?: string };
  const detail = e?.response?.data?.detail || e?.message || fallback;
  if (e?.code === 'ECONNABORTED' || /timeout/i.test(String(detail))) {
    return 'Request timed out — check that the backend server is running and responsive.';
  }
  return String(detail);
}

export const BrowserResearchView: React.FC = () => {
  const { speakText } = useVoice();

  const [tab, setTab] = useState<StudioTab>('browser');
  const [status, setStatus] = useState<BrowserStatusResponse | null>(null);
  const [statusLoading, setStatusLoading] = useState<boolean>(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [infoMsg, setInfoMsg] = useState<string | null>(null);
  const [copiedKey, setCopiedKey] = useState<string | null>(null);

  // Live Playwright Browser state
  const [tabs, setTabs] = useState<BrowserTabItem[]>([]);
  const [urlInput, setUrlInput] = useState<string>('https://example.com');
  const [searchEngine, setSearchEngine] = useState<'duckduckgo' | 'google' | 'bing'>('duckduckgo');
  const [screenshot, setScreenshot] = useState<string | null>(null);
  const [pageTitle, setPageTitle] = useState<string>('');
  const [pageUrl, setPageUrl] = useState<string>('');
  const [busyBrowser, setBusyBrowser] = useState<boolean>(false);

  const [clickTarget, setClickTarget] = useState<string>('');
  const [typeTarget, setTypeTarget] = useState<string>('');
  const [typeText, setTypeText] = useState<string>('');
  const [pageContent, setPageContent] = useState<BrowserPageContentResponse | null>(null);
  const [summaryQuestion, setSummaryQuestion] = useState<string>('');
  const [summaryText, setSummaryText] = useState<string>('');
  const [summaryMeta, setSummaryMeta] = useState<string>('');

  // Deep Web Research state
  const [researchTopic, setResearchTopic] = useState<string>('');
  const [researchBusy, setResearchBusy] = useState<boolean>(false);
  const [researchStatusText, setResearchStatusText] = useState<string>('');
  const [researchResult, setResearchResult] = useState<ResearchResultData | null>(null);
  const [history, setHistory] = useState<ResearchHistoryItem[]>([]);
  const [savingDoc, setSavingDoc] = useState<boolean>(false);

  const isMountedRef = useRef<boolean>(true);
  const pollTimerRef = useRef<number | null>(null);

  const fetchStatus = useCallback(async () => {
    setStatusLoading(true);
    try {
      const info = await api.getBrowserStatus();
      if (isMountedRef.current) {
        setStatus(info);
        setStatusLoading(false);
      }
    } catch {
      if (isMountedRef.current) setStatusLoading(false);
    }
  }, []);

  const fetchHistory = useCallback(async () => {
    try {
      const items = await api.getResearchHistory();
      if (isMountedRef.current) setHistory(Array.isArray(items) ? items : []);
    } catch {
      // ignore
    }
  }, []);

  useEffect(() => {
    isMountedRef.current = true;
    void fetchStatus();
    void fetchHistory();
    return () => {
      isMountedRef.current = false;
      if (pollTimerRef.current !== null) {
        window.clearTimeout(pollTimerRef.current);
        pollTimerRef.current = null;
      }
    };
  }, [fetchStatus, fetchHistory]);

  const refreshView = useCallback(async () => {
    try {
      const [shot, tabRes] = await Promise.all([
        api.getBrowserScreenshot(false),
        api.manageBrowserTabs('list'),
      ]);
      if (!isMountedRef.current) return;
      setScreenshot(`data:${shot.mime};base64,${shot.image_base64}`);
      setPageTitle(shot.title);
      setPageUrl(shot.url);
      if (shot.url && shot.url !== 'about:blank') setUrlInput(shot.url);
      setTabs(tabRes.tabs || []);
      void fetchStatus();
    } catch (err: unknown) {
      if (isMountedRef.current) setErrorMsg(formatErr(err, 'Failed to refresh browser viewport.'));
    }
  }, [fetchStatus]);

  const handleEnablePermission = async () => {
    setErrorMsg(null);
    try {
      await api.setPermissionMode('browser_automation', 'allow');
      setInfoMsg('Browser Automation permission enabled.');
      await fetchStatus();
    } catch (err: unknown) {
      setErrorMsg(formatErr(err, 'Failed to update browser permission.'));
    }
  };

  const handleNavigate = async () => {
    if (!urlInput.trim()) return;
    setBusyBrowser(true);
    setErrorMsg(null);
    setInfoMsg(null);
    try {
      await api.navigateBrowser(urlInput.trim());
      await refreshView();
    } catch (err: unknown) {
      setErrorMsg(formatErr(err, 'Navigation failed.'));
    } finally {
      if (isMountedRef.current) setBusyBrowser(false);
    }
  };

  const handleSearch = async () => {
    if (!urlInput.trim()) return;
    setBusyBrowser(true);
    setErrorMsg(null);
    try {
      await api.searchBrowser(urlInput.trim(), searchEngine);
      await refreshView();
    } catch (err: unknown) {
      setErrorMsg(formatErr(err, 'Web search failed.'));
    } finally {
      if (isMountedRef.current) setBusyBrowser(false);
    }
  };

  const handleSimpleAction = async (fn: () => Promise<unknown>, label: string) => {
    setBusyBrowser(true);
    setErrorMsg(null);
    try {
      await fn();
      await refreshView();
    } catch (err: unknown) {
      setErrorMsg(formatErr(err, `${label} failed.`));
    } finally {
      if (isMountedRef.current) setBusyBrowser(false);
    }
  };

  const handleCloseBrowser = async () => {
    setBusyBrowser(true);
    setErrorMsg(null);
    try {
      await api.closeBrowser();
      setScreenshot(null);
      setTabs([]);
      setPageTitle('');
      setPageUrl('');
      setPageContent(null);
      await fetchStatus();
    } catch (err: unknown) {
      setErrorMsg(formatErr(err, 'Failed to close browser.'));
    } finally {
      if (isMountedRef.current) setBusyBrowser(false);
    }
  };

  const handleReadPage = async () => {
    setBusyBrowser(true);
    setErrorMsg(null);
    try {
      const content = await api.readBrowserContent(800);
      if (isMountedRef.current) setPageContent(content);
    } catch (err: unknown) {
      setErrorMsg(formatErr(err, 'Could not read page content.'));
    } finally {
      if (isMountedRef.current) setBusyBrowser(false);
    }
  };

  const handleSummarizePage = async () => {
    setBusyBrowser(true);
    setErrorMsg(null);
    try {
      const res = await api.summarizeBrowserPage(summaryQuestion.trim());
      if (!isMountedRef.current) return;
      setSummaryText(res.summary);
      setSummaryMeta(`${res.used_ai ? res.model_used : 'Offline excerpt'} · ${res.title}`);
      if (res.summary) void speakText(res.summary.slice(0, 320));
    } catch (err: unknown) {
      setErrorMsg(formatErr(err, 'Page summarize failed.'));
    } finally {
      if (isMountedRef.current) setBusyBrowser(false);
    }
  };

  const pollResearchTask = useCallback(
    async (taskId: string) => {
      if (!isMountedRef.current) return;
      try {
        const st = await api.getResearchStatus(taskId);
        if (!isMountedRef.current) return;
        if (st.status === 'running') {
          setResearchStatusText('Searching sources & synthesizing report...');
          pollTimerRef.current = window.setTimeout(() => void pollResearchTask(taskId), 1500);
        } else if (st.status === 'completed' && st.result) {
          setResearchBusy(false);
          setResearchStatusText('');
          setResearchResult(st.result);
          void fetchHistory();
          void speakText(`Research complete on ${st.topic}. Found ${st.result.sources_count} sources.`);
        } else {
          setResearchBusy(false);
          setResearchStatusText('');
          setErrorMsg(st.error || 'Research task failed.');
          void fetchHistory();
        }
      } catch (err: unknown) {
        if (!isMountedRef.current) return;
        setResearchBusy(false);
        setResearchStatusText('');
        setErrorMsg(formatErr(err, 'Failed to poll research status.'));
      }
    },
    [fetchHistory, speakText]
  );

  const handleStartResearch = async (overrideTopic?: string) => {
    const clean = (overrideTopic ?? researchTopic).trim();
    if (!clean) {
      setErrorMsg('Enter a topic to research.');
      return;
    }
    if (pollTimerRef.current !== null) {
      window.clearTimeout(pollTimerRef.current);
      pollTimerRef.current = null;
    }
    setResearchTopic(clean);
    setResearchBusy(true);
    setResearchStatusText('Launching multi-query research agent...');
    setErrorMsg(null);
    setInfoMsg(null);
    try {
      const started = await api.executeResearchAsync(clean);
      void pollResearchTask(started.task_id);
    } catch (err: unknown) {
      if (isMountedRef.current) {
        setResearchBusy(false);
        setResearchStatusText('');
        setErrorMsg(formatErr(err, 'Could not start research task.'));
      }
    }
  };

  const handleLoadHistoryItem = async (taskId: string) => {
    setErrorMsg(null);
    try {
      const st = await api.getResearchStatus(taskId);
      if (st.result) {
        setResearchResult(st.result);
        setResearchTopic(st.topic);
      } else {
        setErrorMsg(st.error || 'This research task has no completed report.');
      }
    } catch (err: unknown) {
      setErrorMsg(formatErr(err, 'Could not load research task.'));
    }
  };

  const handleDeleteHistoryItem = async (taskId: string) => {
    try {
      await api.deleteResearchHistory(taskId);
      void fetchHistory();
    } catch {
      // ignore
    }
  };

  const handleSaveReport = async (docType: 'pdf' | 'docx') => {
    if (!researchResult) return;
    setSavingDoc(true);
    setErrorMsg(null);
    try {
      const saved = await api.createOfficeDocument({
        doc_type: docType,
        title: researchResult.title || researchResult.topic,
        topic: researchResult.report_markdown,
        use_ai: false,
      });
      setInfoMsg(`Saved ${docType.toUpperCase()} report to ${saved.file_path}`);
    } catch (err: unknown) {
      setErrorMsg(formatErr(err, `Failed to export ${docType.toUpperCase()} report.`));
    } finally {
      if (isMountedRef.current) setSavingDoc(false);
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

  const permBlocked = status !== null && !status.browser_permission.granted;

  return (
    <div className="space-y-4">
      {/* Header Banner */}
      <div className="glass-panel p-4 border border-cyan-500/25 bg-slate-950/70 rounded-2xl flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <div className="w-10 h-10 rounded-xl bg-cyan-500/15 border border-cyan-400/40 flex items-center justify-center shadow-[0_0_20px_rgba(34,211,238,0.2)]">
            <Globe className="w-5 h-5 text-cyan-300" />
          </div>
          <div>
            <h2 className="font-display text-lg font-bold tracking-wider text-white">
              Smart Browser &amp; <span className="text-cyan-400">Research Agent</span>
            </h2>
            <p className="text-xs text-slate-400 font-mono">
              Playwright Chromium · Multi-Tab · Live Screenshot · Deep Web Research · Citations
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
                { label: 'PW', ok: status ? status.playwright_available : null },
                { label: 'CHROMIUM', ok: status ? status.chromium_installed : null },
                { label: 'SESSION', ok: status ? status.browser_running : null },
                { label: 'PERM', ok: status ? status.browser_permission.granted : null },
              ].map((pill) => (
                <span
                  key={pill.label}
                  className={`px-2 py-1 rounded-full border ${
                    pill.ok === null
                      ? 'bg-slate-900 border-slate-700 text-slate-400'
                      : pill.ok
                        ? 'bg-emerald-950/50 border-emerald-500/40 text-emerald-300'
                        : pill.label === 'SESSION'
                          ? 'bg-slate-900 border-slate-700 text-slate-400'
                          : 'bg-rose-950/50 border-rose-500/40 text-rose-300'
                  }`}
                >
                  {pill.label}:{' '}
                  {pill.ok === null
                    ? '...'
                    : pill.label === 'SESSION'
                      ? pill.ok
                        ? 'LIVE'
                        : 'IDLE'
                      : pill.ok
                        ? 'OK'
                        : 'BLOCKED'}
                </span>
              ))}
            </>
          )}
        </div>
      </div>

      {/* Permission Guardrail Banner */}
      {permBlocked && (
        <div className="rounded-xl border border-amber-500/40 bg-amber-950/40 px-4 py-3 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2 text-xs text-amber-200">
            <ShieldAlert className="w-4 h-4 shrink-0 text-amber-400" />
            <span>
              <strong>Browser Automation</strong> permission is currently blocked in Settings →
              Permissions. Enable it to control Playwright Chromium.
            </span>
          </div>
          <button
            type="button"
            onClick={() => void handleEnablePermission()}
            className="px-3.5 py-1.5 rounded-lg bg-amber-500/20 hover:bg-amber-500/30 border border-amber-400/60 text-amber-100 text-xs font-semibold cursor-pointer"
          >
            Enable Browser Automation
          </button>
        </div>
      )}

      {/* Tabs */}
      <div className="flex gap-2">
        <button
          type="button"
          onClick={() => setTab('browser')}
          className={`px-4 py-2 rounded-xl text-xs font-semibold flex items-center gap-1.5 border transition-all cursor-pointer ${
            tab === 'browser'
              ? 'bg-cyan-500/20 border-cyan-400/60 text-cyan-200'
              : 'bg-slate-950/70 border-slate-800 text-slate-300'
          }`}
        >
          <Globe className="w-3.5 h-3.5" />
          Live Playwright Browser
        </button>
        <button
          type="button"
          onClick={() => setTab('research')}
          className={`px-4 py-2 rounded-xl text-xs font-semibold flex items-center gap-1.5 border transition-all cursor-pointer ${
            tab === 'research'
              ? 'bg-cyan-500/20 border-cyan-400/60 text-cyan-200'
              : 'bg-slate-950/70 border-slate-800 text-slate-300'
          }`}
        >
          <BookOpen className="w-3.5 h-3.5" />
          Deep Web Research Agent
        </button>
      </div>

      {errorMsg && (
        <div className="rounded-xl border border-rose-500/40 bg-rose-950/40 px-4 py-2.5 text-xs text-rose-200 flex items-center gap-2">
          <AlertCircle className="w-4 h-4 shrink-0 text-rose-400" />
          <span>{errorMsg}</span>
        </div>
      )}
      {infoMsg && (
        <div className="rounded-xl border border-emerald-500/40 bg-emerald-950/40 px-4 py-2.5 text-xs text-emerald-200">
          {infoMsg}
        </div>
      )}

      {/* TAB 1: LIVE PLAYWRIGHT BROWSER */}
      {tab === 'browser' && (
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
          <div className="lg:col-span-2 space-y-3">
            {/* Tab Strip */}
            <div className="glass-panel rounded-2xl border border-cyan-500/25 bg-slate-950/80 overflow-hidden">
              <div className="px-3 py-2 border-b border-slate-800 flex items-center gap-1.5 overflow-x-auto bg-slate-950/95">
                {tabs.map((t) => (
                  <div
                    key={t.index}
                    className={`flex items-center gap-1.5 px-2.5 py-1 rounded-lg text-[11px] max-w-[180px] border cursor-pointer shrink-0 ${
                      t.active
                        ? 'bg-cyan-500/20 border-cyan-400/50 text-cyan-200'
                        : 'bg-slate-900 border-slate-800 text-slate-400'
                    }`}
                    onClick={() =>
                      void handleSimpleAction(
                        () => api.manageBrowserTabs('switch', t.index),
                        'Switch tab'
                      )
                    }
                  >
                    <span className="truncate">{t.title || 'Tab'}</span>
                    <button
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation();
                        void handleSimpleAction(
                          () => api.manageBrowserTabs('close', t.index),
                          'Close tab'
                        );
                      }}
                      className="hover:text-rose-300"
                    >
                      <X className="w-3 h-3" />
                    </button>
                  </div>
                ))}
                <button
                  type="button"
                  onClick={() =>
                    void handleSimpleAction(
                      () => api.manageBrowserTabs('new', undefined, 'https://example.com'),
                      'New tab'
                    )
                  }
                  className="p-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-cyan-300 shrink-0 cursor-pointer"
                  title="New tab"
                >
                  <Plus className="w-3 h-3" />
                </button>
                <button
                  type="button"
                  onClick={() => void handleCloseBrowser()}
                  className="ml-auto px-2 py-1 rounded-lg bg-rose-950/40 hover:bg-rose-900/50 border border-rose-500/30 text-[10px] text-rose-300 flex items-center gap-1 shrink-0 cursor-pointer"
                  title="Stop Chromium"
                >
                  <PowerOff className="w-3 h-3" /> Stop
                </button>
              </div>

              {/* Address / Search Bar */}
              <div className="p-2.5 border-b border-slate-800 flex flex-wrap items-center gap-2 bg-slate-950/80">
                <button
                  type="button"
                  onClick={() => void handleSimpleAction(() => api.goBackBrowser(), 'Back')}
                  className="p-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-300 cursor-pointer"
                  title="Back"
                >
                  <ArrowLeft className="w-3.5 h-3.5" />
                </button>
                <button
                  type="button"
                  onClick={() => void handleSimpleAction(() => api.goForwardBrowser(), 'Forward')}
                  className="p-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-300 cursor-pointer"
                  title="Forward"
                >
                  <ArrowRight className="w-3.5 h-3.5" />
                </button>
                <button
                  type="button"
                  onClick={() => void handleSimpleAction(() => api.reloadBrowser(), 'Reload')}
                  className="p-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-300 cursor-pointer"
                  title="Reload"
                >
                  <RotateCw className={`w-3.5 h-3.5 ${busyBrowser ? 'animate-spin' : ''}`} />
                </button>

                <input
                  type="text"
                  value={urlInput}
                  onChange={(e) => setUrlInput(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter') void handleNavigate();
                  }}
                  placeholder="Enter URL or search query..."
                  className="flex-1 min-w-[180px] bg-slate-900 border border-slate-700 focus:border-cyan-400 rounded-lg px-3 py-1.5 text-xs text-slate-100 outline-none"
                />

                <button
                  type="button"
                  disabled={busyBrowser}
                  onClick={() => void handleNavigate()}
                  className="px-3 py-1.5 rounded-lg bg-cyan-500/20 hover:bg-cyan-500/30 border border-cyan-400/50 text-xs font-semibold text-cyan-200 cursor-pointer"
                >
                  Go
                </button>

                <select
                  value={searchEngine}
                  onChange={(e) =>
                    setSearchEngine(e.target.value as 'duckduckgo' | 'google' | 'bing')
                  }
                  className="bg-slate-900 border border-slate-700 rounded-lg px-2 py-1.5 text-[11px] text-slate-200 outline-none"
                >
                  <option value="duckduckgo">DDG</option>
                  <option value="google">Google</option>
                  <option value="bing">Bing</option>
                </select>

                <button
                  type="button"
                  disabled={busyBrowser}
                  onClick={() => void handleSearch()}
                  className="px-2.5 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-xs text-cyan-300 flex items-center gap-1 cursor-pointer"
                >
                  <Search className="w-3.5 h-3.5" />
                </button>
              </div>

              {/* Viewport */}
              <div className="aspect-video bg-[#04070d] flex items-center justify-center relative overflow-hidden">
                {screenshot ? (
                  <img
                    src={screenshot}
                    alt={pageTitle || 'Playwright viewport'}
                    className="w-full h-full object-contain"
                  />
                ) : (
                  <div className="text-center p-6 space-y-2">
                    <Globe className="w-12 h-12 mx-auto text-cyan-500/40" />
                    <p className="text-xs text-slate-400">
                      Click <strong className="text-cyan-300">Go</strong> or{' '}
                      <strong className="text-cyan-300">Search</strong> to launch headless Chromium.
                    </p>
                  </div>
                )}
                {pageUrl && (
                  <div className="absolute bottom-2 left-2 right-2 px-2.5 py-1 rounded-lg bg-slate-950/80 border border-cyan-500/30 text-[10px] font-mono text-cyan-200 truncate">
                    {pageTitle ? `${pageTitle} — ` : ''}
                    {pageUrl}
                  </div>
                )}
              </div>
            </div>

            {pageContent && (
              <div className="glass-panel rounded-2xl border border-cyan-500/25 bg-slate-950/80 p-4 space-y-2">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-semibold text-cyan-300">
                    Extracted Page Text ({pageContent.total_words} words · {pageContent.links_count}{' '}
                    links)
                  </span>
                  <button
                    type="button"
                    onClick={() => void handleCopy(pageContent.text_content, 'page')}
                    className="text-[11px] text-cyan-300 flex items-center gap-1 cursor-pointer"
                  >
                    {copiedKey === 'page' ? <Check className="w-3 h-3" /> : <Copy className="w-3 h-3" />}
                    Copy
                  </button>
                </div>
                <pre className="text-[11px] font-mono text-slate-300 whitespace-pre-wrap bg-slate-900 border border-slate-800 rounded-xl p-3 max-h-60 overflow-y-auto">
                  {pageContent.text_content}
                </pre>
              </div>
            )}
          </div>

          {/* Interaction & AI Page Assistant Sidebar */}
          <div className="space-y-4">
            <div className="glass-panel rounded-2xl border border-cyan-500/25 bg-slate-950/80 p-4 space-y-3">
              <h3 className="text-xs font-tech font-bold uppercase tracking-wider text-cyan-300">
                Page Actions
              </h3>

              <div className="flex gap-1.5">
                <input
                  type="text"
                  value={clickTarget}
                  onChange={(e) => setClickTarget(e.target.value)}
                  placeholder="Button/link text or CSS..."
                  className="flex-1 bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-xs text-slate-100 outline-none"
                />
                <button
                  type="button"
                  disabled={busyBrowser || !clickTarget.trim()}
                  onClick={() =>
                    void handleSimpleAction(
                      () => api.clickBrowser(clickTarget.trim()),
                      'Click element'
                    )
                  }
                  className="px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-xs text-cyan-300 flex items-center gap-1 cursor-pointer disabled:opacity-40"
                >
                  <MousePointerClick className="w-3.5 h-3.5" /> Click
                </button>
              </div>

              <div className="space-y-1.5">
                <input
                  type="text"
                  value={typeTarget}
                  onChange={(e) => setTypeTarget(e.target.value)}
                  placeholder="Input field selector/label (optional)"
                  className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-xs text-slate-100 outline-none"
                />
                <div className="flex gap-1.5">
                  <input
                    type="text"
                    value={typeText}
                    onChange={(e) => setTypeText(e.target.value)}
                    placeholder="Text to type..."
                    className="flex-1 bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-xs text-slate-100 outline-none"
                  />
                  <button
                    type="button"
                    disabled={busyBrowser || !typeText}
                    onClick={() =>
                      void handleSimpleAction(
                        () => api.typeBrowser(typeText, typeTarget.trim() || undefined, true),
                        'Type text'
                      )
                    }
                    className="px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-xs text-cyan-300 flex items-center gap-1 cursor-pointer disabled:opacity-40"
                  >
                    <Keyboard className="w-3.5 h-3.5" /> Type
                  </button>
                </div>
              </div>

              <div className="grid grid-cols-3 gap-1.5">
                <button
                  type="button"
                  disabled={busyBrowser}
                  onClick={() =>
                    void handleSimpleAction(() => api.scrollBrowser('up', 500), 'Scroll up')
                  }
                  className="py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-xs text-slate-200 flex items-center justify-center gap-1 cursor-pointer"
                >
                  <ArrowUp className="w-3.5 h-3.5" /> Up
                </button>
                <button
                  type="button"
                  disabled={busyBrowser}
                  onClick={() =>
                    void handleSimpleAction(() => api.scrollBrowser('down', 500), 'Scroll down')
                  }
                  className="py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-xs text-slate-200 flex items-center justify-center gap-1 cursor-pointer"
                >
                  <ArrowDown className="w-3.5 h-3.5" /> Down
                </button>
                <button
                  type="button"
                  disabled={busyBrowser}
                  onClick={() => void handleReadPage()}
                  className="py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-xs text-cyan-300 flex items-center justify-center gap-1 cursor-pointer"
                >
                  <FileText className="w-3.5 h-3.5" /> Read
                </button>
              </div>
            </div>

            <div className="glass-panel rounded-2xl border border-cyan-500/25 bg-slate-950/80 p-4 space-y-2.5">
              <h3 className="text-xs font-tech font-bold uppercase tracking-wider text-cyan-300 flex items-center gap-1.5">
                <Sparkles className="w-3.5 h-3.5" />
                Ask / Summarize Page
              </h3>
              <input
                type="text"
                value={summaryQuestion}
                onChange={(e) => setSummaryQuestion(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter') void handleSummarizePage();
                }}
                placeholder="Optional question (leave blank to summarize)"
                className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-2 text-xs text-slate-100 outline-none"
              />
              <button
                type="button"
                disabled={busyBrowser}
                onClick={() => void handleSummarizePage()}
                className="w-full py-2 rounded-xl bg-cyan-500/20 hover:bg-cyan-500/30 border border-cyan-400/50 text-xs font-semibold text-cyan-200 cursor-pointer"
              >
                Summarize &amp; Speak
              </button>
              {summaryText && (
                <div className="rounded-xl bg-cyan-950/30 border border-cyan-500/30 p-3 space-y-1.5">
                  <div className="flex items-center justify-between text-[10px] font-mono text-slate-400">
                    <span className="truncate">{summaryMeta}</span>
                    <button
                      type="button"
                      onClick={() => void speakText(summaryText)}
                      className="p-1 rounded bg-cyan-500/15 text-cyan-300 shrink-0 cursor-pointer"
                    >
                      <Volume2 className="w-3.5 h-3.5" />
                    </button>
                  </div>
                  <p className="text-xs text-slate-100 leading-relaxed">{summaryText}</p>
                </div>
              )}
            </div>
          </div>
        </div>
      )}

      {/* TAB 2: DEEP WEB RESEARCH AGENT */}
      {tab === 'research' && (
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
          <div className="lg:col-span-2 space-y-4">
            <div className="glass-panel rounded-2xl border border-cyan-500/25 bg-slate-950/80 p-4 space-y-3">
              <div className="flex gap-2">
                <input
                  type="text"
                  value={researchTopic}
                  onChange={(e) => setResearchTopic(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter') void handleStartResearch();
                  }}
                  placeholder="Enter any topic for multi-source deep web research..."
                  className="flex-1 bg-slate-900 border border-slate-700 focus:border-cyan-400 rounded-xl px-3.5 py-2.5 text-xs text-slate-100 outline-none"
                />
                <button
                  type="button"
                  disabled={researchBusy || !researchTopic.trim()}
                  onClick={() => void handleStartResearch()}
                  className="px-4 py-2.5 rounded-xl bg-cyan-500/20 hover:bg-cyan-500/30 disabled:opacity-40 border border-cyan-400/60 text-xs font-bold text-cyan-200 flex items-center gap-1.5 cursor-pointer"
                >
                  <Sparkles className="w-4 h-4" />
                  {researchBusy ? 'Researching...' : 'Run Research'}
                </button>
              </div>
              <div className="flex flex-wrap gap-1.5">
                {QUICK_RESEARCH_TOPICS.map((t) => (
                  <button
                    key={t}
                    type="button"
                    disabled={researchBusy}
                    onClick={() => void handleStartResearch(t)}
                    className="px-2.5 py-1 rounded-full bg-slate-900 hover:bg-slate-800 border border-slate-700 text-[11px] text-slate-300 cursor-pointer"
                  >
                    {t}
                  </button>
                ))}
              </div>
              {researchStatusText && (
                <p className="text-xs font-mono text-cyan-300 animate-pulse">{researchStatusText}</p>
              )}
            </div>

            {researchResult && (
              <div className="glass-panel rounded-2xl border border-cyan-500/25 bg-slate-950/80 p-5 space-y-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <h3 className="text-sm font-bold text-white">{researchResult.title}</h3>
                    <p className="text-[11px] font-mono text-slate-400">
                      {researchResult.sources_count} source(s)
                      {researchResult.elapsed_seconds
                        ? ` · ${researchResult.elapsed_seconds}s`
                        : ''}
                    </p>
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    <button
                      type="button"
                      onClick={() => void handleCopy(researchResult.report_markdown, 'report')}
                      className="px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-[11px] text-cyan-300 flex items-center gap-1 cursor-pointer"
                    >
                      {copiedKey === 'report' ? (
                        <Check className="w-3 h-3" />
                      ) : (
                        <Copy className="w-3 h-3" />
                      )}
                      Copy
                    </button>
                    <button
                      type="button"
                      onClick={() => void speakText(researchResult.report_markdown.slice(0, 380))}
                      className="px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-[11px] text-cyan-300 flex items-center gap-1 cursor-pointer"
                    >
                      <Volume2 className="w-3 h-3" /> Speak
                    </button>
                    <button
                      type="button"
                      disabled={savingDoc}
                      onClick={() => void handleSaveReport('pdf')}
                      className="px-2.5 py-1.5 rounded-lg bg-emerald-500/15 border border-emerald-500/40 text-[11px] text-emerald-200 flex items-center gap-1 cursor-pointer"
                    >
                      <Download className="w-3 h-3" /> PDF
                    </button>
                    <button
                      type="button"
                      disabled={savingDoc}
                      onClick={() => void handleSaveReport('docx')}
                      className="px-2.5 py-1.5 rounded-lg bg-cyan-500/15 border border-cyan-500/40 text-[11px] text-cyan-200 flex items-center gap-1 cursor-pointer"
                    >
                      <Download className="w-3 h-3" /> DOCX
                    </button>
                  </div>
                </div>

                <pre className="text-xs text-slate-100 whitespace-pre-wrap leading-relaxed font-sans bg-slate-900/70 border border-slate-800 rounded-xl p-4 max-h-[420px] overflow-y-auto">
                  {researchResult.report_markdown}
                </pre>

                {researchResult.sources && researchResult.sources.length > 0 && (
                  <div className="space-y-2">
                    <h4 className="text-xs font-tech font-bold uppercase text-emerald-300">
                      Sources &amp; Citations
                    </h4>
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                      {researchResult.sources.map((src, idx) => (
                        <a
                          key={`${src.url}-${idx}`}
                          href={src.url}
                          target="_blank"
                          rel="noreferrer"
                          className="rounded-lg bg-slate-900/80 hover:bg-slate-800 border border-slate-800 p-2.5 block space-y-1 transition-colors"
                        >
                          <div className="flex items-center justify-between gap-2 text-xs text-cyan-300 font-semibold">
                            <span className="truncate">
                              [{idx + 1}] {src.title}
                            </span>
                            <ExternalLink className="w-3 h-3 shrink-0" />
                          </div>
                          <p className="text-[11px] text-slate-400 line-clamp-2">
                            {src.snippet || src.excerpt}
                          </p>
                        </a>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            )}
          </div>

          {/* Research History Sidebar */}
          <div className="glass-panel rounded-2xl border border-cyan-500/25 bg-slate-950/80 p-4 space-y-3 h-fit">
            <div className="flex items-center justify-between">
              <h3 className="text-xs font-tech font-bold uppercase tracking-wider text-cyan-300">
                Research History
              </h3>
              <button
                type="button"
                onClick={() => void fetchHistory()}
                className="p-1 rounded bg-slate-900 border border-slate-700 text-slate-300 cursor-pointer"
              >
                <RefreshCw className="w-3 h-3" />
              </button>
            </div>
            {history.length > 0 ? (
              <div className="space-y-2 max-h-[500px] overflow-y-auto pr-1">
                {history.map((h) => (
                  <div
                    key={h.task_id}
                    className="rounded-lg bg-slate-900/80 border border-slate-800 px-3 py-2 flex items-center justify-between gap-2"
                  >
                    <button
                      type="button"
                      onClick={() => void handleLoadHistoryItem(h.task_id)}
                      className="text-left min-w-0 flex-1 cursor-pointer"
                    >
                      <p className="text-xs text-slate-100 truncate">{h.topic}</p>
                      <p className="text-[10px] font-mono text-slate-400">
                        {h.status.toUpperCase()} · {h.sources_count} sources
                      </p>
                    </button>
                    <button
                      type="button"
                      onClick={() => void handleDeleteHistoryItem(h.task_id)}
                      className="p-1 rounded hover:bg-rose-950/50 text-slate-500 hover:text-rose-300 shrink-0 cursor-pointer"
                      title="Delete"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  </div>
                ))}
              </div>
            ) : (
              <p className="text-xs text-slate-500">No saved research tasks yet.</p>
            )}
          </div>
        </div>
      )}
    </div>
  );
};
