import React, { useState, useEffect, useRef, useCallback } from 'react';
import { Sliders, Sparkles, CheckCircle2, AlertTriangle } from 'lucide-react';
import { useSeyalAi } from '../../../context/SeyalAiContext';
import { useVoice } from '../../../context/VoiceContext';
import { api } from '../../../services/api';
import type { VoiceStatusResponse } from '../../../types';
import { FrequentTaskShortcutsManager } from '../FrequentTaskShortcutsManager';
import {
  defaultPersonalizationConfig,
  CommunicationToneCard,
  CustomInstructionsCard,
  BehavioralProactivityCard,
  VoiceAliasesCard,
} from './personalization';
import type { PersonalizationConfig } from './personalization';

export const PersonalizationTab: React.FC = () => {
  const { identity, refreshState, addActivity } = useSeyalAi();
  const {
    isListening,
    startContinuousListening,
    stopListening,
    setIsMuted,
    setAutoListen,
  } = useVoice();

  const [voiceStatus, setVoiceStatus] = useState<VoiceStatusResponse | null>(null);
  const [voicePipelineActive, setVoicePipelineActive] = useState(false);
  const [newAlias, setNewAlias] = useState('');
  const [isAddingAlias, setIsAddingAlias] = useState(false);

  // Personalization settings
  const [config, setConfig] = useState<PersonalizationConfig>(() => {
    try {
      const saved = localStorage.getItem('seyal_personalization_config');
      return saved ? { ...defaultPersonalizationConfig, ...JSON.parse(saved) } : defaultPersonalizationConfig;
    } catch {
      return defaultPersonalizationConfig;
    }
  });

  const [instructionsInput, setInstructionsInput] = useState(() => config.customInstructions);
  const [isSavingInstructions, setIsSavingInstructions] = useState(false);
  const [feedback, setFeedback] = useState<{ type: 'success' | 'error' | 'info'; message: string } | null>(null);

  const feedbackTimerRef = useRef<number | null>(null);
  const configRef = useRef<PersonalizationConfig>(config);

  useEffect(() => {
    configRef.current = config;
  }, [config]);

  const showFeedback = useCallback(
    (message: string, type: 'success' | 'error' | 'info' = 'info', durationMs = 4000) => {
      if (feedbackTimerRef.current !== null) {
        window.clearTimeout(feedbackTimerRef.current);
      }
      setFeedback({ type, message });
      feedbackTimerRef.current = window.setTimeout(() => {
        setFeedback(null);
        feedbackTimerRef.current = null;
      }, durationMs);
    },
    []
  );

  useEffect(() => {
    let cancelled = false;

    api
      .getVoiceStatus()
      .then((res) => {
        if (cancelled) return;
        setVoiceStatus(res);
        setVoicePipelineActive(Boolean(res?.pipeline?.running));
      })
      .catch((err) => console.warn('Could not load voice status in personalization:', err));

    api
      .getPersonalization()
      .then((res) => {
        if (cancelled || !res) return;
        const merged = { ...defaultPersonalizationConfig, ...res } as PersonalizationConfig;
        setConfig(merged);
        configRef.current = merged;
        if (res.customInstructions !== undefined) {
          setInstructionsInput(res.customInstructions);
        }
        try {
          localStorage.setItem('seyal_personalization_config', JSON.stringify(merged));
        } catch {
          // ignore
        }
      })
      .catch((err) => console.warn('Could not load personalization config from backend:', err));

    return () => {
      cancelled = true;
      if (feedbackTimerRef.current !== null) window.clearTimeout(feedbackTimerRef.current);
    };
  }, []);

  const updateConfig = async <K extends keyof PersonalizationConfig>(
    key: K,
    val: PersonalizationConfig[K]
  ) => {
    const updated: PersonalizationConfig = { ...configRef.current, [key]: val };
    configRef.current = updated;
    setConfig(updated);
    try {
      localStorage.setItem('seyal_personalization_config', JSON.stringify(updated));
    } catch (e) {
      console.error('Failed to save personalization config locally:', e);
    }
    try {
      const saved = await api.updatePersonalization(updated);
      if (saved) {
        const merged = { ...updated, ...saved } as PersonalizationConfig;
        configRef.current = merged;
        setConfig(merged);
      }
      showFeedback('Personalization updated and synced with Seyal AI Brain.', 'success', 2500);
    } catch (err: any) {
      console.warn('Failed to sync personalization with backend:', err);
      showFeedback(
        `Saved locally, but backend sync failed: ${err?.response?.data?.detail || err?.message || err}`,
        'error',
        4500
      );
    }
  };

  const handleSaveInstructions = async () => {
    setIsSavingInstructions(true);
    const updated: PersonalizationConfig = {
      ...configRef.current,
      customInstructions: instructionsInput.trim(),
    };
    configRef.current = updated;
    setConfig(updated);
    try {
      localStorage.setItem('seyal_personalization_config', JSON.stringify(updated));
      await api.updatePersonalization(updated);
      showFeedback(
        'Custom instructions saved and injected into Seyal AI Brain & Computer-Use prompts.',
        'success',
        4000
      );
      addActivity({
        type: 'identity',
        title: 'Custom Instructions Updated',
        detail: 'Injected personal prompt rules into autonomous reasoning context',
        status: 'success',
      });
    } catch (err: any) {
      console.warn('Could not sync instructions to backend:', err);
      showFeedback(
        `Saved locally, backend sync failed: ${err?.response?.data?.detail || err?.message || err}`,
        'error',
        4500
      );
    } finally {
      setIsSavingInstructions(false);
    }
  };

  const effectiveVoiceActive = voicePipelineActive || isListening;

  const handleToggleVoicePipeline = async () => {
    try {
      if (effectiveVoiceActive) {
        stopListening();
        setIsMuted(true);
        setAutoListen(false);
        await api.stopVoice().catch(() => {});
        setVoicePipelineActive(false);
        showFeedback('Voice detection & laptop microphone stopped.', 'info', 3000);
      } else {
        setIsMuted(false);
        setAutoListen(true);
        startContinuousListening();
        await api.startVoice().catch(() => {});
        setVoicePipelineActive(true);
        showFeedback('Voice detection & laptop microphone activated.', 'success', 3000);
      }
      const updated = await api.getVoiceStatus().catch(() => null);
      if (updated) {
        setVoiceStatus(updated);
      }
    } catch (err: any) {
      showFeedback(
        `Voice toggle failed: ${err?.response?.data?.detail || err?.message || err}`,
        'error',
        4500
      );
    }
  };

  const handleAddAlias = async (aliasToAdd?: string) => {
    const alias = (aliasToAdd || newAlias).trim().toLowerCase();
    if (!alias) return;
    setIsAddingAlias(true);
    try {
      await api.addAlias(alias);
      setNewAlias('');
      addActivity({
        type: 'identity',
        title: 'Wake Word Alias Registered',
        detail: `Callsign alias '${alias}' registered with voice pipeline`,
        status: 'success',
      });
      await refreshState();
      showFeedback(`Alias '${alias}' registered.`, 'success', 3000);
    } catch (err: any) {
      showFeedback(
        `Add alias failed: ${err?.response?.data?.detail || err?.message || err}`,
        'error',
        4500
      );
    } finally {
      setIsAddingAlias(false);
    }
  };

  const handleRemoveAlias = async (alias: string) => {
    try {
      await api.removeAlias(alias);
      addActivity({
        type: 'identity',
        title: 'Wake Word Alias Removed',
        detail: `Alias '${alias}' revoked`,
        status: 'info',
      });
      await refreshState();
      showFeedback(`Alias '${alias}' revoked.`, 'info', 3000);
    } catch (err: any) {
      showFeedback(
        `Remove alias failed: ${err?.response?.data?.detail || err?.message || err}`,
        'error',
        4500
      );
    }
  };

  return (
    <div className="flex-1 flex flex-col h-full overflow-y-auto custom-scrollbar animate-fadeIn">
      {/* Sticky Header */}
      <div className="px-8 py-5 border-b border-cyan-500/20 shrink-0 sticky top-0 bg-[#080e1d]/95 backdrop-blur-md z-40 flex items-center justify-between gap-4">
        <div className="flex items-center gap-2.5">
          <div className="p-2 rounded-xl bg-indigo-500/10 border border-indigo-500/30 text-indigo-400 shadow-sm">
            <Sliders className="w-5 h-5" />
          </div>
          <div>
            <h2 className="text-base font-bold text-slate-100 flex items-center gap-2">
              <span>Personalization & Behavior Directives</span>
            </h2>
            <p className="text-xs text-slate-400">
              Customize AI communication tone, permanent prompt instructions, wake callsigns, and task macros
            </p>
          </div>
        </div>

        <span className="px-3 py-1 rounded-full text-[11px] font-bold bg-indigo-500/15 text-indigo-300 border border-indigo-500/30 font-mono flex items-center gap-1.5">
          <Sparkles className="w-3.5 h-3.5 text-indigo-400" />
          PERSONA ACTIVE
        </span>
      </div>

      <div className="p-8 sm:p-10 space-y-7 w-full max-w-5xl">
        {feedback && (
          <div
            className={`p-3.5 rounded-xl border text-xs font-mono flex items-center gap-2 animate-fadeIn shadow-md ${
              feedback.type === 'error'
                ? 'bg-rose-500/10 border-rose-500/30 text-rose-300'
                : feedback.type === 'success'
                  ? 'bg-emerald-500/10 border-emerald-500/30 text-emerald-300'
                  : 'bg-cyan-500/10 border-cyan-500/30 text-cyan-300'
            }`}
          >
            {feedback.type === 'error' ? (
              <AlertTriangle className="w-4 h-4 text-rose-400 shrink-0" />
            ) : (
              <CheckCircle2
                className={`w-4 h-4 shrink-0 ${
                  feedback.type === 'success' ? 'text-emerald-400' : 'text-cyan-400'
                }`}
              />
            )}
            <span>{feedback.message}</span>
          </div>
        )}

        {/* 1. COMMUNICATION TONE & BEHAVIOR PRESETS */}
        <CommunicationToneCard
          currentTone={config.communicationTone}
          onSelectTone={(tone) => void updateConfig('communicationTone', tone)}
        />

        {/* 2. CUSTOM INSTRUCTIONS (PERMANENT SYSTEM DIRECTIVES) */}
        <CustomInstructionsCard
          instructionsInput={instructionsInput}
          setInstructionsInput={setInstructionsInput}
          isSavingInstructions={isSavingInstructions}
          onSaveInstructions={handleSaveInstructions}
        />

        {/* 3. PROACTIVITY & BEHAVIORAL TOGGLES */}
        <BehavioralProactivityCard
          proactiveSuggestions={config.proactiveSuggestions}
          languageAutoSwitching={config.languageAutoSwitching}
          conciseCodeOnly={config.conciseCodeOnly}
          onToggleProactive={(val) => void updateConfig('proactiveSuggestions', val)}
          onToggleLanguageAutoSwitch={(val) => void updateConfig('languageAutoSwitching', val)}
          onToggleConciseCodeOnly={(val) => void updateConfig('conciseCodeOnly', val)}
        />

        {/* 4. WAKE WORD STATUS & CALLSIGN ALIASES */}
        <VoiceAliasesCard
          identity={identity}
          voiceStatus={voiceStatus}
          voicePipelineActive={effectiveVoiceActive}
          newAlias={newAlias}
          setNewAlias={setNewAlias}
          isAddingAlias={isAddingAlias}
          onToggleVoicePipeline={handleToggleVoicePipeline}
          onAddAlias={handleAddAlias}
          onRemoveAlias={handleRemoveAlias}
        />

        {/* 5. FREQUENT TASK SHORTCUTS & MACROS */}
        <div className="p-5 rounded-2xl bg-slate-900/80 border border-slate-800/80 shadow-sm space-y-4">
          <FrequentTaskShortcutsManager />
        </div>
      </div>
    </div>
  );
};
