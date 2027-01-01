/**
 * Seyal AI Electron Auto-Updater Manager (CommonJS runtime module).
 *
 * Checks GitHub Releases metadata cleanly on demand without requiring network access at startup.
 */

function compareSemver(current, candidate) {
  const norm = (v) =>
    String(v || '0.0.0')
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

async function checkForUpdates(currentVersion, repoSlug = 'sargunam13579/Seyal-Ai') {
  const checkedAt = new Date().toISOString();
  try {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 5000);
    const resp = await fetch(`https://api.github.com/repos/${repoSlug}/releases/latest`, {
      headers: {
        Accept: 'application/vnd.github+json',
        'User-Agent': 'Seyal-AI-Desktop',
      },
      signal: controller.signal,
    });
    clearTimeout(timer);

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

    const payload = await resp.json();
    const latestVersion = (payload.tag_name || '').replace(/^v/i, '') || null;
    const updateAvailable =
      latestVersion !== null && compareSemver(currentVersion, latestVersion) > 0;
    return {
      currentVersion,
      latestVersion,
      updateAvailable,
      releaseUrl: payload.html_url || null,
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

module.exports = { compareSemver, checkForUpdates };
