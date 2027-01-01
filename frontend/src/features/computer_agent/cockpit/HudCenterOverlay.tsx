import React, { useEffect, useState } from 'react';
import { X, Newspaper, PlayCircle, HelpCircle, FileText, ExternalLink, CheckCircle2, XCircle } from 'lucide-react';
import { api } from '../../../services/api';
import type { HudOverlayPayload } from '../../../services/api/hudOverlay';

interface HudCenterOverlayProps {
  overlay: HudOverlayPayload | null;
  onDismiss: (overlayId?: string) => void;
}

const QuizPanel: React.FC<{ overlay: HudOverlayPayload }> = ({ overlay }) => {
  const questions = overlay.questions || [];
  const [idx, setIdx] = useState(0);
  const [selected, setSelected] = useState<string | null>(null);
  const [score, setScore] = useState(0);
  const [finished, setFinished] = useState(false);

  useEffect(() => {
    setIdx(0);
    setSelected(null);
    setScore(0);
    setFinished(false);
  }, [overlay.id]);

  if (questions.length === 0) {
    return <p className="font-mono text-[10px] text-slate-400">No quiz questions available.</p>;
  }

  if (finished) {
    const pct = Math.round((score / questions.length) * 100);
    return (
      <div className="flex flex-col items-center justify-center gap-2 py-4 text-center">
        <CheckCircle2 className="w-8 h-8 text-emerald-400" />
        <div className="font-display text-sm tracking-[0.18em] text-cyan-100 uppercase">
          Score: {score} / {questions.length} ({pct}%)
        </div>
        <p className="font-mono text-[10px] text-slate-400">
          Quiz result recorded on Seyal AI.
        </p>
      </div>
    );
  }

  const q = questions[idx];
  const handlePick = (opt: string) => {
    if (selected !== null) return;
    setSelected(opt);
    const isCorrect = opt === q.answer;
    const nextScore = isCorrect ? score + 1 : score;
    if (isCorrect) setScore(nextScore);

    window.setTimeout(() => {
      if (idx + 1 >= questions.length) {
        setFinished(true);
        if (typeof api.submitHudQuizResult === 'function') {
          api.submitHudQuizResult(overlay.id, nextScore, questions.length).catch(() => {});
        }
      } else {
        setIdx((n) => n + 1);
        setSelected(null);
      }
    }, 950);
  };

  return (
    <div className="space-y-2.5">
      <div className="flex items-center justify-between font-mono text-[9px] text-cyan-300/80 uppercase">
        <span>Question {idx + 1} / {questions.length}</span>
        <span>Score: {score}</span>
      </div>
      <div className="text-xs font-medium text-cyan-50 leading-snug">{q.question}</div>
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-1.5">
        {q.options.map((opt) => {
          const picked = selected === opt;
          const isAnswer = opt === q.answer;
          let cls = 'border-cyan-500/25 bg-[#01131e]/80 text-slate-200 hover:border-cyan-400/60 hover:bg-cyan-500/12';
          if (selected !== null) {
            if (isAnswer) {
              cls = 'border-emerald-400/70 bg-emerald-500/20 text-emerald-200';
            } else if (picked) {
              cls = 'border-rose-400/70 bg-rose-500/20 text-rose-200';
            } else {
              cls = 'border-slate-700/50 bg-slate-900/50 text-slate-500';
            }
          }
          return (
            <button
              key={opt}
              type="button"
              onClick={() => handlePick(opt)}
              disabled={selected !== null}
              className={`flex items-center justify-between gap-2 px-2.5 py-1.5 rounded-[3px] border text-left font-mono text-[10px] transition-colors cursor-pointer disabled:cursor-default ${cls}`}
            >
              <span className="truncate">{opt}</span>
              {selected !== null && isAnswer && <CheckCircle2 className="w-3.5 h-3.5 shrink-0 text-emerald-300" />}
              {selected !== null && picked && !isAnswer && <XCircle className="w-3.5 h-3.5 shrink-0 text-rose-300" />}
            </button>
          );
        })}
      </div>
      {selected !== null && q.note && (
        <p className="font-mono text-[9px] text-cyan-200/80 border-l-2 border-cyan-500/45 pl-2">
          {q.note}
        </p>
      )}
    </div>
  );
};

export const HudCenterOverlay: React.FC<HudCenterOverlayProps> = ({ overlay, onDismiss }) => {
  if (!overlay) return null;

  const meta =
    overlay.kind === 'news'
      ? { label: 'NEWS', Icon: Newspaper }
      : overlay.kind === 'video'
      ? { label: 'VIDEO', Icon: PlayCircle }
      : overlay.kind === 'quiz'
      ? { label: 'QUIZ', Icon: HelpCircle }
      : { label: 'REVIEW', Icon: FileText };

  const Icon = meta.Icon;

  return (
    <div
      data-testid="hud-center-overlay"
      className="cockpit-panel w-full max-w-[600px] max-h-[300px] flex flex-col overflow-hidden z-20 mb-2 shadow-[0_0_32px_rgba(0,212,255,0.2)]"
    >
      <header className="flex items-center justify-between gap-2 px-3 py-1.5 border-b border-cyan-500/25 bg-cyan-950/30 shrink-0">
        <div className="flex items-center gap-2 min-w-0">
          <Icon className="w-3.5 h-3.5 text-cyan-300 shrink-0" />
          <span className="font-display text-[10px] tracking-[0.16em] text-cyan-100 uppercase truncate">
            {meta.label} — {overlay.title}
          </span>
        </div>
        <div className="flex items-center gap-2 shrink-0">
          <span className="font-mono text-[9px] text-amber-300/85">{overlay.timestamp}</span>
          <button
            type="button"
            onClick={() => onDismiss(overlay.id)}
            aria-label="Close overlay"
            className="p-0.5 rounded hover:bg-slate-800 text-slate-400 hover:text-cyan-200 cursor-pointer"
          >
            <X className="w-3.5 h-3.5" />
          </button>
        </div>
      </header>

      <div className="flex-1 min-h-0 overflow-y-auto p-3">
        {overlay.kind === 'news' && (
          <div className="space-y-1.5">
            {(!overlay.items || overlay.items.length === 0) ? (
              <p className="font-mono text-[10px] text-slate-400">
                No live headlines loaded right now (offline or RSS unreachable).
              </p>
            ) : (
              overlay.items.map((item, idx) => (
                <a
                  key={`${item.url}-${idx}`}
                  href={item.url}
                  target="_blank"
                  rel="noreferrer"
                  className="flex items-start justify-between gap-2 px-2.5 py-1.5 rounded-[3px] border border-cyan-500/18 bg-[#01131e]/65 hover:border-cyan-400/55 hover:bg-cyan-500/10 transition-colors group"
                >
                  <div className="min-w-0">
                    <div className="text-[11px] text-cyan-50 leading-snug group-hover:text-cyan-200">
                      <span className="font-mono text-cyan-400 mr-1.5">{idx + 1}.</span>
                      {item.headline}
                    </div>
                    <div className="font-mono text-[9px] text-slate-400 mt-0.5">
                      {item.source} {item.published ? `· ${item.published}` : ''}
                    </div>
                  </div>
                  <ExternalLink className="w-3 h-3 text-cyan-400/70 shrink-0 mt-0.5" />
                </a>
              ))
            )}
          </div>
        )}

        {overlay.kind === 'video' && (
          <div className="space-y-2">
            {overlay.youtube_id ? (
              <div className="w-full aspect-video rounded overflow-hidden border border-cyan-500/25 bg-black">
                <iframe
                  title={overlay.title}
                  src={`https://www.youtube-nocookie.com/embed/${overlay.youtube_id}?autoplay=1`}
                  className="w-full h-full border-0"
                  allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture"
                  allowFullScreen
                />
              </div>
            ) : overlay.video_url && /\.(mp4|webm|ogg)(\?|$)/i.test(overlay.video_url) ? (
              <video
                src={overlay.video_url}
                controls
                autoPlay
                className="w-full max-h-[220px] rounded border border-cyan-500/25 bg-black"
              />
            ) : (
              <div className="flex flex-col items-center gap-2 py-4 text-center">
                <PlayCircle className="w-7 h-7 text-cyan-400" />
                <p className="font-mono text-[10px] text-slate-300">
                  Could not auto-embed a video stream for this query.
                </p>
                {overlay.video_url && (
                  <a
                    href={overlay.video_url}
                    target="_blank"
                    rel="noreferrer"
                    className="inline-flex items-center gap-1.5 px-3 py-1 rounded border border-cyan-400/50 bg-cyan-500/15 font-mono text-[10px] text-cyan-100 hover:bg-cyan-500/25"
                  >
                    Open in Browser <ExternalLink className="w-3 h-3" />
                  </a>
                )}
              </div>
            )}
          </div>
        )}

        {overlay.kind === 'quiz' && <QuizPanel overlay={overlay} />}

        {overlay.kind === 'content' && (
          <div className="space-y-2">
            {overlay.subtitle && (
              <div className="font-mono text-[9px] tracking-[0.14em] uppercase text-cyan-400/80">
                {overlay.subtitle}
              </div>
            )}
            {overlay.body && (
              <p className="text-xs text-slate-200 whitespace-pre-wrap leading-relaxed">
                {overlay.body}
              </p>
            )}
            {overlay.findings && overlay.findings.length > 0 && (
              <div className="space-y-1 pt-1">
                {overlay.findings.map((f, i) => {
                  const tone =
                    f.severity === 'error'
                      ? 'border-rose-500/45 text-rose-200 bg-rose-950/25'
                      : f.severity === 'warn'
                      ? 'border-amber-500/45 text-amber-200 bg-amber-950/25'
                      : f.severity === 'ok'
                      ? 'border-emerald-500/45 text-emerald-200 bg-emerald-950/25'
                      : 'border-cyan-500/35 text-cyan-200 bg-cyan-950/20';
                  return (
                    <div key={`${f.label}-${i}`} className={`px-2.5 py-1 rounded-[2px] border font-mono text-[10px] ${tone}`}>
                      <span className="font-semibold uppercase mr-1.5">{f.label}:</span>
                      <span>{f.detail}</span>
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
};
