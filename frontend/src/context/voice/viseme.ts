export interface VisemeFrame {
  level: number;    // 0..1 loudness envelope
  openness: number; // 0..1 vertical jaw/mouth openness
  width: number;    // 0..1 horizontal lip spread (0 = rounded 'oo', 0.5 = neutral, 1 = wide 'ee')
}

export const SILENT_VISEME: VisemeFrame = {
  level: 0,
  openness: 0,
  width: 0.5,
};

const CLOSE_THRESHOLD = 0.04; // -28 dB floor so stop consonants visibly close

/**
 * Extract 20ms lip-sync viseme frames directly from PCM float32 audio samples.
 * Low zero-crossing rate + high energy maps to open vowels ('ah'/'oh').
 * Higher zero-crossing rate maps to spread vowels/sibilants ('ee'/'ss').
 */
export function extractVisemeFramesFromPcm(
  samples: Float32Array,
  sampleRate = 24000,
  hopMs = 20
): VisemeFrame[] {
  if (!samples || samples.length === 0) return [];
  const hopSize = Math.max(64, Math.round((sampleRate * hopMs) / 1000));
  const frames: VisemeFrame[] = [];

  for (let start = 0; start < samples.length; start += hopSize) {
    const end = Math.min(samples.length, start + hopSize);
    const len = end - start;
    if (len < 16) break;

    let sumSq = 0;
    let zeroCrossings = 0;
    let prev = samples[start];
    for (let i = start; i < end; i++) {
      const s = samples[i];
      sumSq += s * s;
      if ((s >= 0 && prev < 0) || (s < 0 && prev >= 0)) {
        zeroCrossings += 1;
      }
      prev = s;
    }

    const rms = Math.sqrt(sumSq / len);
    if (rms < CLOSE_THRESHOLD * 0.45) {
      frames.push({ level: 0, openness: 0, width: 0.5 });
      continue;
    }

    // Normalize RMS smoothly into 0..1 range (typical speech RMS is 0.05..0.28)
    const level = Math.max(0, Math.min(1, (rms - 0.015) / 0.22));
    // Zero-crossing rate normalized roughly against 4.5kHz band
    const zcrRate = (zeroCrossings / len) * sampleRate; // crossings per second
    const zcrNorm = Math.max(0, Math.min(1, zcrRate / 3800));

    // Vowels have strong energy and low-to-mid ZCR -> taller mouth opening
    const vowelFactor = Math.max(0.15, 1 - zcrNorm * 0.78);
    const openness = Math.max(0, Math.min(1, level * vowelFactor * 1.15));

    // High ZCR spreads lips wider ('ee', 'ss'); low ZCR rounds lips ('oo', 'oh')
    const width = Math.max(0.18, Math.min(0.95, 0.34 + zcrNorm * 0.56));

    frames.push({
      level: Number(level.toFixed(3)),
      openness: Number(openness.toFixed(3)),
      width: Number(width.toFixed(3)),
    });
  }

  return frames;
}

interface ScheduledBatch {
  startTime: number;
  hopSec: number;
  frames: VisemeFrame[];
}

/**
 * Time-aligned ring queue of viseme batches anchored to AudioContext.currentTime
 * so the 3D holographic mouth moves strictly in sync with speaker output.
 */
export class VisemeScheduler {
  private batches: ScheduledBatch[] = [];

  push(frames: VisemeFrame[], startTimeSec: number, hopSec = 0.02): void {
    if (!frames || frames.length === 0) return;
    this.batches.push({
      startTime: startTimeSec,
      hopSec: Math.max(0.005, hopSec),
      frames,
    });
    // Guard against unbounded queue growth on unusual clock stalls
    if (this.batches.length > 240) {
      this.batches.splice(0, this.batches.length - 240);
    }
  }

  sample(nowSec: number): VisemeFrame | null {
    while (this.batches.length > 0) {
      const head = this.batches[0];
      const endTime = head.startTime + head.frames.length * head.hopSec;
      if (nowSec > endTime) {
        this.batches.shift();
        continue;
      }
      if (nowSec < head.startTime) {
        return SILENT_VISEME;
      }
      const idx = Math.min(
        head.frames.length - 1,
        Math.max(0, Math.floor((nowSec - head.startTime) / head.hopSec))
      );
      return head.frames[idx];
    }
    return null;
  }

  clear(): void {
    this.batches = [];
  }
}

/**
 * Natural syllabic lip-sync fallback when classic/offline TTS (WinRT/Edge/SAPI5)
 * plays through HTMLAudioElement without raw PCM access.
 */
export function synthesizeCadenceViseme(nowSec: number): VisemeFrame {
  const wordGate = Math.max(0, Math.sin(nowSec * 3.1) * 0.65 + 0.55);
  const syllable =
    0.5 +
    0.32 * Math.sin(nowSec * 14.5) +
    0.18 * Math.sin(nowSec * 23.0 + 1.1);
  const raw = Math.max(0, Math.min(1, wordGate * syllable));
  if (raw < 0.14) return SILENT_VISEME;
  const width = 0.42 + 0.24 * Math.sin(nowSec * 6.2 + 0.4);
  return {
    level: raw,
    openness: Math.max(0, Math.min(1, raw * 0.92)),
    width: Math.max(0.25, Math.min(0.85, width)),
  };
}
