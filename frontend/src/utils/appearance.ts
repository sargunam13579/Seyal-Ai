export interface AppearanceSettings {
  theme?: 'cyber-dark' | 'oled-black' | 'deep-slate';
  accentColor?: 'cyan' | 'emerald' | 'violet' | 'amber';
  uiDensity?: 'compact' | 'standard' | 'spacious';
  timeFormat?: '12h' | '24h';
}

export const GENERAL_SETTINGS_EVENT = 'seyal-general-settings-changed';

export function applyAppearanceSettings(cfg: AppearanceSettings): void {
  if (typeof document === 'undefined') return;
  const root = document.documentElement;
  if (cfg.theme) root.setAttribute('data-theme', cfg.theme);
  if (cfg.accentColor) root.setAttribute('data-accent', cfg.accentColor);
  if (cfg.uiDensity) root.setAttribute('data-density', cfg.uiDensity);

  if (typeof window !== 'undefined') {
    window.dispatchEvent(new CustomEvent(GENERAL_SETTINGS_EVENT, { detail: cfg }));
  }
}

export function initAppearanceFromStorage(): void {
  if (typeof window === 'undefined') return;
  try {
    const raw = localStorage.getItem('seyal_general_config');
    if (raw) {
      const parsed = JSON.parse(raw);
      applyAppearanceSettings({
        theme: parsed.theme || 'cyber-dark',
        accentColor: parsed.accentColor || 'cyan',
        uiDensity: parsed.uiDensity || 'standard',
        timeFormat: parsed.timeFormat || '12h',
      });
      return;
    }
  } catch {
    // ignore invalid cache
  }
  applyAppearanceSettings({ theme: 'cyber-dark', accentColor: 'cyan', uiDensity: 'standard', timeFormat: '12h' });
}
