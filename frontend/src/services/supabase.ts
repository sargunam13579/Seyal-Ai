import { createClient } from '@supabase/supabase-js';

const supabaseUrl = import.meta.env.VITE_SUPABASE_URL || 'https://yxvwhewzbifgttmiasas.supabase.co';
const supabaseAnonKey = import.meta.env.VITE_SUPABASE_ANON_KEY || '';

export const supabase = createClient(supabaseUrl, supabaseAnonKey);

export function withTimeout<T>(promise: Promise<T>, ms: number, fallback: T): Promise<T> {
  let timer: ReturnType<typeof setTimeout> | undefined;
  return Promise.race([
    promise.finally(() => {
      if (timer) clearTimeout(timer);
    }),
    new Promise<T>((resolve) => {
      timer = setTimeout(() => resolve(fallback), ms);
    }),
  ]);
}

function readCachedSupabaseToken(): { token: string | null; fresh: boolean } {
  try {
    if (typeof localStorage === 'undefined') return { token: null, fresh: false };
    if (localStorage.getItem('seyal_local_guest_session')) {
      return { token: null, fresh: true };
    }
    for (let i = 0; i < localStorage.length; i++) {
      const key = localStorage.key(i);
      if (key && (key.startsWith('sb-') || key.includes('supabase')) && key.endsWith('-auth-token')) {
        const raw = localStorage.getItem(key);
        if (!raw) continue;
        const parsed = JSON.parse(raw);
        const sessionObj = parsed?.access_token ? parsed : parsed?.currentSession;
        const token = sessionObj?.access_token;
        if (!token) continue;
        const expiresAtMs = typeof sessionObj?.expires_at === 'number' ? sessionObj.expires_at * 1000 : 0;
        const fresh = expiresAtMs > Date.now() + 10000;
        return { token, fresh };
      }
    }
  } catch {
    // Ignore storage read errors
  }
  return { token: null, fresh: false };
}

/**
 * Retrieve a Bearer access token without blocking API calls when Supabase is offline.
 */
export async function getAccessTokenSafe(timeoutMs = 1500): Promise<string | null> {
  const cached = readCachedSupabaseToken();
  if (cached.fresh) {
    return cached.token;
  }

  try {
    const result = await withTimeout(
      supabase.auth.getSession(),
      timeoutMs,
      { data: { session: null }, error: null } as any,
    );
    return result?.data?.session?.access_token || cached.token;
  } catch {
    return cached.token;
  }
}
