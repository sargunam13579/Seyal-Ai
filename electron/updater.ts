/**
 * Seyal AI Electron Auto-Updater Manager.
 *
 * Checks GitHub Releases metadata cleanly without requiring network access at startup,
 * exposing status and update checks via Electron IPC.
 */

export interface UpdateStatus {
  currentVersion: string;
  latestVersion: string | null;
  updateAvailable: boolean;
  releaseUrl: string | null;
  checkedAt: string | null;
  error: string | null;
}

export interface GitHubReleasePayload {
  tag_name?: string;
  html_url?: string;
}

export function compareSemver(current: string, candidate: string): number {
  const norm = (v: string) =>
    v
      .replace(/^v/i, '')
      .split('.')
      .map((part) => Number.parseInt(part, 10) || 0);
  const a = norm(current);
  const b = norm(candidate);
  const len = Math.max(a.length, b.length);
  for (let i = 0; i < len; i++) {
    const av = a[i] ?? 0;
    const bv = b[i] ?? 0;
    if (bv > av) return 1;
    if (bv < av) return -1;
  }
  return 0;
}

export async function checkForUpdates(
  currentVersion: string,
  repoSlug = 'sargunam13579/Seyal-Ai'
): Promise<UpdateStatus> {
  const checkedAt = new Date().toISOString();
  try {
    const resp = await fetch(`https://api.github.com/repos/${repoSlug}/releases/latest`, {
      headers: { Accept: 'application/vnd.github+json', 'User-Agent': 'Seyal-AI-Desktop' },
    });
    if (!resp.ok) {
      return {
        currentVersion,
        latestVersion: null,
        updateAvailable: false,
        releaseUrl: null,
        checkedAt,
        error: `Release check returned HTTP ${resp.status}`,
      };
    }
    const payload = (await resp.json()) as GitHubReleasePayload;
    const latestVersion = (payload.tag_name ?? '').replace(/^v/i, '') || null;
    const updateAvailable = latestVersion !== null && compareSemver(currentVersion, latestVersion) > 0;
    return {
      currentVersion,
      latestVersion,
      updateAvailable,
      releaseUrl: payload.html_url ?? null,
      checkedAt,
      error: null,
    };
  } catch (err) {
    return {
      currentVersion,
      latestVersion: null,
      updateAvailable: false,
      releaseUrl: null,
      checkedAt,
      error: err instanceof Error ? err.message : 'Update check failed',
    };
  }
}
