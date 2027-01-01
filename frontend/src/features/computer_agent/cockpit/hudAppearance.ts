export type HudAccentId = 'cyan' | 'emerald' | 'amber' | 'violet' | 'crimson';
export type HudBackdropStyle = 'grid' | 'hex' | 'stars' | 'clean';
export type HudMotionLevel = 'full' | 'calm' | 'off';

export interface HudLookSettings {
  accent: HudAccentId;
  backdrop: HudBackdropStyle;
  motion: HudMotionLevel;
  showFloor: boolean;
}

export interface HudAccentPalette {
  id: HudAccentId;
  label: string;
  hex: string;
  rgb: [number, number, number];
  glowHex: string;
}

export const HUD_ACCENTS: Record<HudAccentId, HudAccentPalette> = {
  cyan: {
    id: 'cyan',
    label: 'Cyan',
    hex: '#00d4ff',
    rgb: [0, 212, 255],
    glowHex: 'rgba(0, 212, 255, 0.25)',
  },
  emerald: {
    id: 'emerald',
    label: 'Emerald',
    hex: '#00ff88',
    rgb: [0, 255, 136],
    glowHex: 'rgba(0, 255, 136, 0.25)',
  },
  amber: {
    id: 'amber',
    label: 'Amber',
    hex: '#ffb547',
    rgb: [255, 181, 71],
    glowHex: 'rgba(255, 181, 71, 0.25)',
  },
  violet: {
    id: 'violet',
    label: 'Violet',
    hex: '#a855f7',
    rgb: [168, 85, 247],
    glowHex: 'rgba(168, 85, 247, 0.25)',
  },
  crimson: {
    id: 'crimson',
    label: 'Crimson',
    hex: '#ff3366',
    rgb: [255, 51, 102],
    glowHex: 'rgba(255, 51, 102, 0.25)',
  },
};

export const HUD_ACCENT_LIST: HudAccentPalette[] = [
  HUD_ACCENTS.cyan,
  HUD_ACCENTS.emerald,
  HUD_ACCENTS.amber,
  HUD_ACCENTS.violet,
  HUD_ACCENTS.crimson,
];

export const DEFAULT_HUD_LOOK: HudLookSettings = {
  accent: 'cyan',
  backdrop: 'grid',
  motion: 'full',
  showFloor: true,
};

const STORAGE_KEY = 'seyal_hud_look_v2';

export function loadHudLookSettings(): HudLookSettings {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (!raw) return DEFAULT_HUD_LOOK;
    const parsed = JSON.parse(raw) as Partial<HudLookSettings>;
    const accent: HudAccentId =
      parsed.accent && parsed.accent in HUD_ACCENTS ? parsed.accent : 'cyan';
    const backdrop: HudBackdropStyle =
      parsed.backdrop && ['grid', 'hex', 'stars', 'clean'].includes(parsed.backdrop)
        ? parsed.backdrop
        : 'grid';
    const motion: HudMotionLevel =
      parsed.motion && ['full', 'calm', 'off'].includes(parsed.motion)
        ? parsed.motion
        : 'full';
    const showFloor = typeof parsed.showFloor === 'boolean' ? parsed.showFloor : true;
    return { accent, backdrop, motion, showFloor };
  } catch {
    return DEFAULT_HUD_LOOK;
  }
}

export function saveHudLookSettings(look: HudLookSettings): void {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(look));
  } catch {
    // ignore storage errors
  }
}

export function applyHudAccentCss(accent: HudAccentId): void {
  if (typeof document === 'undefined') return;
  const pal = HUD_ACCENTS[accent] ?? HUD_ACCENTS.cyan;
  const root = document.documentElement;
  root.style.setProperty('--cockpit-pri', pal.hex);
  root.style.setProperty('--cockpit-pri-rgb', pal.rgb.join(', '));
  root.style.setProperty('--cyan', pal.hex);
  root.style.setProperty('--border', `rgba(${pal.rgb.join(', ')}, 0.24)`);
  root.style.setProperty('--border-hover', `rgba(${pal.rgb.join(', ')}, 0.56)`);
  root.style.setProperty('--shadow-glow', `0 0 28px ${pal.glowHex}`);
}
