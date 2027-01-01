import React, { useState, useEffect, useMemo, useRef, useCallback } from 'react';
import { CheckCircle2, AlertTriangle } from 'lucide-react';
import { api } from '../../../services/api';
import { useVoice } from '../../../context/VoiceContext';
import {
  PERMISSION_CONFIGS,
  PermissionsHeaderHUD,
  SecurityProfilesCard,
  PermissionsFilterToolbar,
  PermissionCardRow,
} from './permissions';

export const PermissionsTab: React.FC = () => {
  const { startContinuousListening, stopListening, setIsMuted, setAutoListen } = useVoice();
  const [permissionsState, setPermissionsState] = useState<Record<string, any>>({});
  const [isUpdatingPermission, setIsUpdatingPermission] = useState<Record<string, boolean>>({});
  const [openDropdownScope, setOpenDropdownScope] = useState<string | null>(null);

  // Filter & Search state
  const [searchQuery, setSearchQuery] = useState('');
  const [activeCategory, setActiveCategory] = useState<'all' | 'media' | 'os' | 'exec' | 'system'>('all');

  // Preset loading state & feedback
  const [isApplyingPreset, setIsApplyingPreset] = useState(false);
  const [feedback, setFeedback] = useState<{ type: 'success' | 'error' | 'info'; message: string } | null>(null);
  const [showRevokeConfirm, setShowRevokeConfirm] = useState(false);

  const feedbackTimerRef = useRef<number | null>(null);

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
    let active = true;
    (async () => {
      try {
        const perms = await api.getPermissions();
        if (active && perms && typeof perms === 'object') {
          setPermissionsState(perms);
        }
      } catch (err: any) {
        console.error('Failed to load permissions:', err);
        if (active) {
          showFeedback(
            `Could not load permissions from backend: ${err?.response?.data?.detail || err?.message || err}`,
            'error',
            5000
          );
        }
      }
    })();

    return () => {
      active = false;
      if (feedbackTimerRef.current !== null) window.clearTimeout(feedbackTimerRef.current);
    };
  }, [showFeedback]);

  // Close open permission dropdown on outside click or Escape key
  useEffect(() => {
    if (!openDropdownScope) return;
    const handlePointerDown = (e: MouseEvent) => {
      const target = e.target as HTMLElement | null;
      if (!target?.closest('[data-permission-dropdown]')) {
        setOpenDropdownScope(null);
      }
    };
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setOpenDropdownScope(null);
    };
    window.addEventListener('mousedown', handlePointerDown);
    window.addEventListener('keydown', handleKeyDown);
    return () => {
      window.removeEventListener('mousedown', handlePointerDown);
      window.removeEventListener('keydown', handleKeyDown);
    };
  }, [openDropdownScope]);

  const syncMicrophoneHardware = (mode: 'allow' | 'ask' | 'block') => {
    if (mode === 'allow') {
      setIsMuted(false);
      setAutoListen(true);
      startContinuousListening();
    } else if (mode === 'block') {
      stopListening();
      setIsMuted(true);
    } else {
      setAutoListen(false);
    }
  };

  const handleSetPermissionMode = async (scope: string, mode: 'allow' | 'ask' | 'block') => {
    setIsUpdatingPermission((prev) => ({ ...prev, [scope]: true }));
    try {
      const res = await api.setPermissionMode(scope, mode);
      setPermissionsState((prev) => ({
        ...prev,
        [scope]: {
          ...prev[scope],
          scope,
          granted: res?.granted ?? mode !== 'block',
          mode: res?.mode || mode,
          last_accessed_at: res?.last_accessed_at ?? prev[scope]?.last_accessed_at,
          last_accessed_by: res?.last_accessed_by ?? prev[scope]?.last_accessed_by,
        },
      }));

      // Immediately sync live laptop microphone hardware when 'microphone' scope changes
      if (scope === 'microphone') {
        syncMicrophoneHardware(mode);
        if (mode === 'allow') {
          showFeedback('Microphone allowed & laptop listening activated.', 'success', 3500);
        } else if (mode === 'block') {
          showFeedback('Microphone blocked & turned off.', 'info', 3500);
        } else {
          showFeedback('Microphone set to Ask (Push-to-Talk only).', 'info', 3500);
        }
      }
    } catch (err: any) {
      console.error(`Failed to set permission mode for ${scope}:`, err);
      showFeedback(
        `Failed to update '${scope}' permission: ${err?.response?.data?.detail || err?.message || err}`,
        'error',
        4500
      );
    } finally {
      setIsUpdatingPermission((prev) => ({ ...prev, [scope]: false }));
    }
  };

  // 1-Click Security Profiles (single atomic backend batch update)
  const handleApplySecurityProfile = async (preset: 'paranoid' | 'balanced' | 'autonomous') => {
    setIsApplyingPreset(true);
    setFeedback(null);

    const updates: Record<string, 'allow' | 'ask' | 'block'> = {};

    PERMISSION_CONFIGS.forEach((item) => {
      if (preset === 'paranoid') {
        updates[item.scope] = 'ask';
      } else if (preset === 'balanced') {
        updates[item.scope] = item.riskLevel === 'high' ? 'ask' : 'allow';
      } else {
        updates[item.scope] = 'allow';
      }
    });

    try {
      const res = await api.setPermissionsBatch(updates);
      if (res?.scopes && typeof res.scopes === 'object') {
        setPermissionsState(res.scopes);
      } else {
        setPermissionsState((prev) => {
          const nextState = { ...prev };
          Object.entries(updates).forEach(([scope, mode]) => {
            nextState[scope] = {
              ...nextState[scope],
              scope,
              granted: mode !== 'block',
              mode,
            };
          });
          return nextState;
        });
      }

      if (updates.microphone) {
        syncMicrophoneHardware(updates.microphone);
      }

      const presetNames = {
        paranoid: 'Zero-Trust Paranoid (Ask Every Time for all scopes)',
        balanced: 'Balanced Operator (High-risk commands require confirmation)',
        autonomous: 'Full Autonomous Power Mode (All capabilities allowed)',
      };
      showFeedback(`Security profile applied: ${presetNames[preset]}`, 'success', 4000);
    } catch (err: any) {
      console.error('Failed to apply preset:', err);
      showFeedback(
        `Failed to apply security profile: ${err?.response?.data?.detail || err?.message || err}`,
        'error',
        4500
      );
    } finally {
      setIsApplyingPreset(false);
    }
  };

  // Emergency Revoke All (single atomic backend reset)
  const handleRevokeAllPermissions = async () => {
    setIsApplyingPreset(true);
    setShowRevokeConfirm(false);
    try {
      const res = await api.resetPermissions();
      stopListening();
      setIsMuted(true);

      if (res?.scopes && typeof res.scopes === 'object') {
        setPermissionsState(res.scopes);
      } else {
        setPermissionsState((prev) => {
          const nextState = { ...prev };
          PERMISSION_CONFIGS.forEach((item) => {
            nextState[item.scope] = {
              ...nextState[item.scope],
              scope: item.scope,
              granted: false,
              mode: 'block',
            };
          });
          return nextState;
        });
      }

      showFeedback(
        'All autonomous permissions have been revoked. Agent actions are frozen.',
        'success',
        5000
      );
    } catch (err: any) {
      console.error('Revoke all error:', err);
      showFeedback(
        `Failed to revoke permissions: ${err?.response?.data?.detail || err?.message || err}`,
        'error',
        4500
      );
    } finally {
      setIsApplyingPreset(false);
    }
  };

  // Compute counts (fail-closed default matches backend)
  const counts = useMemo(() => {
    let allowed = 0;
    let ask = 0;
    let blocked = 0;

    PERMISSION_CONFIGS.forEach((c) => {
      const p = permissionsState[c.scope];
      const mode = p?.mode || (p?.granted ? 'allow' : 'block');
      if (mode === 'allow') allowed++;
      else if (mode === 'ask') ask++;
      else blocked++;
    });

    return { allowed, ask, blocked };
  }, [permissionsState]);

  // Filtered list
  const filteredConfigs = useMemo(() => {
    return PERMISSION_CONFIGS.filter((item) => {
      const matchesCategory = activeCategory === 'all' || item.category === activeCategory;
      const matchesSearch =
        !searchQuery.trim() ||
        item.name.toLowerCase().includes(searchQuery.toLowerCase()) ||
        item.scope.toLowerCase().includes(searchQuery.toLowerCase()) ||
        item.description.toLowerCase().includes(searchQuery.toLowerCase());
      return matchesCategory && matchesSearch;
    });
  }, [activeCategory, searchQuery]);

  return (
    <div className="flex-1 flex flex-col h-full overflow-y-auto custom-scrollbar animate-fadeIn">
      {/* Sticky Header Bar */}
      <PermissionsHeaderHUD counts={counts} />

      <div className="p-8 sm:p-10 space-y-7 w-full">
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

        {/* 1. 1-CLICK SECURITY PROFILES (PRESETS) */}
        <SecurityProfilesCard
          isApplyingPreset={isApplyingPreset}
          onApplyProfile={handleApplySecurityProfile}
        />

        {/* 2. FILTER PILLS & SEARCH BAR */}
        <PermissionsFilterToolbar
          activeCategory={activeCategory}
          setActiveCategory={setActiveCategory}
          searchQuery={searchQuery}
          setSearchQuery={setSearchQuery}
          showRevokeConfirm={showRevokeConfirm}
          setShowRevokeConfirm={setShowRevokeConfirm}
          onRevokeAll={handleRevokeAllPermissions}
        />

        {/* 3. PERMISSIONS LIST */}
        <div className="space-y-3">
          {filteredConfigs.length === 0 ? (
            <div className="p-8 text-center text-xs text-slate-500 border border-slate-800 rounded-2xl bg-slate-900/40">
              No permission scopes matched your search query.
            </div>
          ) : (
            filteredConfigs.map((item) => (
              <PermissionCardRow
                key={item.scope}
                item={item}
                permData={permissionsState[item.scope]}
                isBusy={!!isUpdatingPermission[item.scope]}
                isApplyingPreset={isApplyingPreset}
                isOpenDropdown={openDropdownScope === item.scope}
                onToggleDropdown={() =>
                  setOpenDropdownScope(openDropdownScope === item.scope ? null : item.scope)
                }
                onSetMode={(mode) => {
                  void handleSetPermissionMode(item.scope, mode);
                  setOpenDropdownScope(null);
                }}
              />
            ))
          )}
        </div>
      </div>
    </div>
  );
};
