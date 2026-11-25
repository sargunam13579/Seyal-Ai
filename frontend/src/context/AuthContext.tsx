import React, { createContext, useContext, useEffect, useState } from 'react';
import type { User, Session } from '@supabase/supabase-js';
import { supabase, withTimeout } from '../services/supabase';

import { api } from '../services/api';

interface AuthContextType {
  user: User | null;
  session: Session | null;
  loading: boolean;
  signIn: (email: string, password: string) => Promise<{ error: Error | null }>;
  signUp: (
    email: string,
    password: string,
    metadata?: { name: string; age?: number; gender?: string; mother_tongue?: string; known_languages?: string[] }
  ) => Promise<{ error: Error | null; user: User | null; session: Session | null }>;
  verifyOtp: (email: string, token: string) => Promise<{ error: Error | null; session: Session | null }>;
  resendOtp: (email: string) => Promise<{ error: Error | null }>;
  signInWithOtp: (email: string, shouldCreateUser?: boolean) => Promise<{ error: Error | null }>;
  checkUserExists: (email: string) => Promise<boolean>;
  resetPassword: (email: string) => Promise<{ error: Error | null }>;
  setPassword: (newPassword: string) => Promise<{ error: Error | null }>;
  signInWithGoogle: () => Promise<{ error: Error | null }>;
  signInAsLocalGuest: () => Promise<void>;
  signOut: () => Promise<void>;
}

const AuthContext = createContext<AuthContextType | undefined>(undefined);

const getCachedSession = (): Session | null => {
  try {
    const localGuest = localStorage.getItem('seyal_local_guest_session');
    if (localGuest) {
      try {
        const parsed = JSON.parse(localGuest);
        if (parsed?.access_token && parsed?.user) {
          return parsed as Session;
        }
      } catch {}
    }

    for (let i = 0; i < localStorage.length; i++) {
      const key = localStorage.key(i);
      if (key && (key.startsWith('sb-') || key.includes('supabase')) && key.endsWith('-auth-token')) {
        const raw = localStorage.getItem(key);
        if (raw) {
          const parsed = JSON.parse(raw);
          if (parsed?.access_token && parsed?.user) {
            return parsed as Session;
          }
          if (parsed?.currentSession?.access_token && parsed?.currentSession?.user) {
            return parsed.currentSession as Session;
          }
        }
      }
    }
  } catch (err) {
    console.warn('[AUTH] Error reading cached session:', err);
  }
  return null;
};

const PRESERVED_USER_PREFERENCES = new Set([
  'seyal_theme',
  'seyal_mic_muted',
  'seyal_auto_listen',
  'seyal_recognition_lang',
  'seyal_speech_speed',
  'seyal_selected_voice',
  'seyal_storage_config',
  'seyal_security_config',
  'seyal_safety_config',
  'seyal_personalization_config',
  'seyal_notification_config',
  'seyal_notif_history',
  'seyal_pinned_actions',
  'seyal_sidebar_collapsed',
  'seyal_simple_sidebar_collapsed',
  'seyal_convo_sidebar_collapsed',
  'seyal_active_view',
]);

export const AuthProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [session, setSession] = useState<Session | null>(() => getCachedSession());
  const [user, setUser] = useState<User | null>(() => {
    const cached = getCachedSession();
    return cached?.user || null;
  });
  const [loading, setLoading] = useState(false);

  const purgeLocalSession = async (purgeConversations = false) => {
    try {
      await supabase.auth.signOut().catch(() => {});
      setSession(null);
      setUser(null);

      const keysToRemove: string[] = [];
      for (let i = 0; i < localStorage.length; i++) {
        const k = localStorage.key(i);
        if (!k || PRESERVED_USER_PREFERENCES.has(k)) continue;
        if (
          k.startsWith('sb-') ||
          k.includes('supabase') ||
          k.includes('auth-token') ||
          k === 'seyal_local_guest_session' ||
          k === 'seyal_agent_conv_cache' ||
          k === 'seyal_user_avatar' ||
          k === 'seyal_pinned_agent_task_ids' ||
          k === 'seyal_pinned_conversation_ids'
        ) {
          keysToRemove.push(k);
        }
      }
      keysToRemove.forEach((k) => localStorage.removeItem(k));
      sessionStorage.clear();
      if (purgeConversations) {
        await api.purgeAllConversations().catch(() => {});
      }
    } catch (err) {
      console.warn('[AUTH] Session purge notice:', err);
    }
  };

  useEffect(() => {
    let isMounted = true;

    const initSession = async () => {
      try {
        // Skip network Supabase checks when running in Local Guest mode
        const cachedLocal = getCachedSession();
        if (cachedLocal?.user?.id === 'local-guest-user-0000') {
          if (isMounted) {
            setSession(cachedLocal);
            setUser(cachedLocal.user);
            setLoading(false);
          }
          return;
        }

        // 1. Recover / verify persistent session from Supabase client without hanging offline
        const { data: { session: existingSession } } = await withTimeout(
          supabase.auth.getSession(),
          2500,
          { data: { session: cachedLocal }, error: null } as any,
        );

        if (existingSession) {
          if (isMounted) {
            setSession(existingSession);
            setUser(existingSession.user);
            setLoading(false);
          }

          // 2. Background verification with short timeout so unreachable Supabase never blocks app startup
          try {
            const { data: userData, error: userError } = await withTimeout(
              supabase.auth.getUser(),
              2500,
              { data: { user: existingSession.user }, error: null } as any,
            );
            if (userError) {
              const { data: refreshData, error: refreshError } = await withTimeout(
                supabase.auth.refreshSession(),
                2500,
                { data: { session: null }, error: null } as any,
              );
              if (refreshError) {
                const msg = (refreshError.message || '').toLowerCase();
                if (
                  msg.includes('user not found') ||
                  msg.includes('does not exist') ||
                  msg.includes('invalid_grant') ||
                  msg.includes('revoked')
                ) {
                  console.warn('[AUTH] User confirmed deleted from DB. Signing out:', refreshError);
                  await purgeLocalSession(true);
                  if (isMounted) {
                    setSession(null);
                    setUser(null);
                    setLoading(false);
                  }
                }
              } else if (refreshData?.session && isMounted) {
                setSession(refreshData.session);
                setUser(refreshData.session.user);
              }
            } else if (userData?.user && isMounted) {
              setUser(userData.user);
            }
          } catch (bgErr) {
            console.warn('[AUTH] Non-blocking background user check notice:', bgErr);
          }
        } else {
          if (isMounted) {
            setSession(null);
            setUser(null);
            setLoading(false);
          }
        }
      } catch (err) {
        console.warn('[AUTH] Session init error:', err);
        if (isMounted) {
          setLoading(false);
        }
      }
    };

    initSession();

    // 3. Listen for authentication state changes
    const { data: { subscription } } = supabase.auth.onAuthStateChange(async (event, newSession) => {
      if (!isMounted) return;

      if (event === 'SIGNED_OUT') {
        setSession(null);
        setUser(null);
        setLoading(false);
        return;
      }

      if (newSession) {
        setSession(newSession);
        setUser(newSession.user);
        setLoading(false);
      }
    });

    return () => {
      isMounted = false;
      subscription.unsubscribe();
    };
  }, []);

  const signIn = async (email: string, password: string) => {
    const { error } = await supabase.auth.signInWithPassword({ email, password });
    return { error };
  };

  const signUp = async (
    email: string,
    password: string,
    metadata?: { name: string; age?: number; gender?: string; mother_tongue?: string; known_languages?: string[] }
  ) => {
    const res = await supabase.auth.signUp({
      email,
      password,
      options: {
        data: metadata,
      },
    });
    return { error: res.error, user: res.data.user, session: res.data.session };
  };

  const verifyOtp = async (email: string, token: string) => {
    let res = await supabase.auth.verifyOtp({
      email,
      token,
      type: 'signup',
    });
    if (res.error) {
      res = await supabase.auth.verifyOtp({
        email,
        token,
        type: 'email',
      });
    }
    if (res.error) {
      res = await supabase.auth.verifyOtp({
        email,
        token,
        type: 'magiclink',
      });
    }
    return { error: res.error, session: res.data.session };
  };

  const resendOtp = async (email: string) => {
    const { error } = await supabase.auth.resend({
      type: 'signup',
      email,
    });
    return { error };
  };

  const signInWithOtp = async (email: string, shouldCreateUser: boolean = true) => {
    const { error } = await supabase.auth.signInWithOtp({
      email: email.trim().toLowerCase(),
      options: {
        shouldCreateUser,
      },
    });
    return { error };
  };

  const checkUserExists = async (email: string): Promise<boolean> => {
    try {
      const { error } = await supabase.auth.signInWithOtp({
        email: email.trim().toLowerCase(),
        options: {
          shouldCreateUser: false,
        },
      });
      if (error) {
        const msg = (error.message || '').toLowerCase();
        if (
          msg.includes('signups not allowed') ||
          msg.includes('otp_disabled') ||
          msg.includes('user not found') ||
          msg.includes('does not exist')
        ) {
          return false;
        }
      }
      return true;
    } catch {
      return true;
    }
  };

  const resetPassword = async (email: string) => {
    const { error } = await supabase.auth.resetPasswordForEmail(email, {
      redirectTo: window.location.origin,
    });
    return { error };
  };

  const setPassword = async (newPassword: string) => {
    const { error } = await supabase.auth.updateUser({ password: newPassword });
    return { error };
  };

  const signInWithGoogle = async () => {
    try {
      const { data, error } = await supabase.auth.signInWithOAuth({
        provider: 'google',
        options: {
          queryParams: {
            prompt: 'select_account',
            access_type: 'offline',
          },
          redirectTo: window.location.origin,
          skipBrowserRedirect: true, // Prevents Electron webview from replacing the local app with a blank page
        },
      });

      if (error) {
        return { error };
      }

      if (data?.url) {
        const electronApi = (window as any).electronAPI;
        if (electronApi?.openExternalUrl) {
          await electronApi.openExternalUrl(data.url);
        } else {
          window.open(data.url, '_blank');
        }
      }
      return { error: null };
    } catch (err: any) {
      console.error('[AUTH] Google Sign-In error:', err);
      return {
        error: new Error(
          err?.message?.includes('Failed to fetch') || err?.message?.includes('network')
            ? 'Supabase server domain could not be resolved (offline or paused). You can continue in Local Mode below.'
            : err?.message || 'Google sign-in failed.'
        ),
      };
    }
  };

  const signInAsLocalGuest = async () => {
    const guestUser: User = {
      id: 'local-guest-user-0000',
      app_metadata: { provider: 'local' },
      user_metadata: { name: 'User', mother_tongue: 'ta-IN', known_languages: ['ta-IN', 'en-IN'] },
      aud: 'authenticated',
      created_at: new Date().toISOString(),
      email: 'user@seyal.local',
    } as User;

    const guestSession: Session = {
      access_token: 'local-offline-session-token',
      token_type: 'bearer',
      expires_in: 31536000,
      refresh_token: 'local-offline-refresh-token',
      user: guestUser,
    };

    localStorage.setItem('seyal_local_guest_session', JSON.stringify(guestSession));
    setSession(guestSession);
    setUser(guestUser);
    setLoading(false);
  };

  const signOut = async () => {
    await purgeLocalSession(true);
  };

  return (
    <AuthContext.Provider
      value={{
        user,
        session,
        loading,
        signIn,
        signUp,
        signOut,
        verifyOtp,
        resendOtp,
        signInWithOtp,
        checkUserExists,
        resetPassword,
        setPassword,
        signInWithGoogle,
        signInAsLocalGuest,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
};

export const useAuth = () => {
  const context = useContext(AuthContext);
  if (context === undefined) {
    throw new Error('useAuth must be used within an AuthProvider');
  }
  return context;
};
