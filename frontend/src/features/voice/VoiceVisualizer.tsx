import React, { useEffect, useRef, useState } from 'react';

export interface VoiceVisualizerProps {
  active?: boolean;
}

export const VoiceVisualizer: React.FC<VoiceVisualizerProps> = ({ active = false }) => {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const [isListening, setIsListening] = useState(active);

  useEffect(() => {
    setIsListening(active);
  }, [active]);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    canvas.width = canvas.clientWidth || 320;
    canvas.height = canvas.clientHeight || 64;

    let frameId = 0;
    let phase = 0;
    const barCount = 32;

    const draw = () => {
      phase += isListening ? 0.15 : 0.04;
      ctx.clearRect(0, 0, canvas.width, canvas.height);
      ctx.fillStyle = isListening ? '#ffa502' : '#00d4aa';
      const barWidth = canvas.width / barCount;

      for (let i = 0; i < barCount; i++) {
        const amp = isListening ? 0.35 + 0.55 * Math.abs(Math.sin(phase + i * 0.4)) : 0.12;
        const barHeight = amp * canvas.height;
        ctx.fillRect(i * barWidth + 1, (canvas.height - barHeight) / 2, Math.max(2, barWidth - 2), barHeight);
      }

      frameId = window.requestAnimationFrame(draw);
    };

    frameId = window.requestAnimationFrame(draw);
    return () => window.cancelAnimationFrame(frameId);
  }, [isListening]);

  return (
    <div className="voice-visualizer flex items-center gap-3">
      <canvas ref={canvasRef} className="h-16 w-64 rounded-md bg-black/20" />
      <button
        type="button"
        onClick={() => setIsListening((prev) => !prev)}
        className="rounded-md border border-card-border px-3 py-1 text-xs"
      >
        {isListening ? 'Pause' : 'Listen'}
      </button>
    </div>
  );
};
