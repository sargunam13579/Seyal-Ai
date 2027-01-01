import { describe, it, expect } from 'vitest';
import {
  extractVisemeFramesFromPcm,
  SILENT_VISEME,
  VisemeScheduler,
  synthesizeCadenceViseme,
} from '../context/voice/viseme';

function makeSine(freqHz: number, amp: number, durationSec: number, sampleRate = 24000): Float32Array {
  const count = Math.round(durationSec * sampleRate);
  const out = new Float32Array(count);
  for (let i = 0; i < count; i++) {
    out[i] = Math.sin((2 * Math.PI * freqHz * i) / sampleRate) * amp;
  }
  return out;
}

describe('viseme lip-sync extractor and scheduler', () => {
  it('returns silent frames for near-zero audio', () => {
    const quiet = new Float32Array(2400);
    const frames = extractVisemeFramesFromPcm(quiet, 24000, 20);
    expect(frames.length).toBe(5);
    frames.forEach((f) => {
      expect(f.level).toBe(0);
      expect(f.openness).toBe(0);
    });
  });

  it('produces higher openness for loud vowel-like low frequency than high-freq sibilant', () => {
    const lowVowel = extractVisemeFramesFromPcm(makeSine(260, 0.25, 0.06), 24000, 20);
    const highSib = extractVisemeFramesFromPcm(makeSine(3200, 0.25, 0.06), 24000, 20);

    expect(lowVowel[0].openness).toBeGreaterThan(0.5);
    expect(lowVowel[0].openness).toBeGreaterThan(highSib[0].openness);
    expect(highSib[0].width).toBeGreaterThan(lowVowel[0].width);
  });

  it('samples scheduled frames at exact playback timestamps and clears on interrupt', () => {
    const sched = new VisemeScheduler();
    const f1 = { level: 0.2, openness: 0.2, width: 0.4 };
    const f2 = { level: 0.8, openness: 0.75, width: 0.6 };
    sched.push([f1, f2], 1.0, 0.02);

    expect(sched.sample(0.5)).toEqual(SILENT_VISEME);
    expect(sched.sample(1.005)).toEqual(f1);
    expect(sched.sample(1.025)).toEqual(f2);
    expect(sched.sample(1.1)).toBeNull();

    sched.push([f1], 2.0, 0.02);
    sched.clear();
    expect(sched.sample(2.005)).toBeNull();
  });

  it('produces bounded cadence frames for classic/offline TTS fallback', () => {
    const v = synthesizeCadenceViseme(1.23);
    expect(v.level).toBeGreaterThanOrEqual(0);
    expect(v.level).toBeLessThanOrEqual(1);
    expect(v.openness).toBeGreaterThanOrEqual(0);
    expect(v.openness).toBeLessThanOrEqual(1);
    expect(v.width).toBeGreaterThanOrEqual(0);
    expect(v.width).toBeLessThanOrEqual(1);
  });
});
