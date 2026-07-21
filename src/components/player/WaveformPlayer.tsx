import { useEffect, useRef, useState } from "react";
import WaveSurfer from "wavesurfer.js";

interface Props {
  audioUrl: string;
  onRegenerate: () => void;
  onSaveAs: () => void;
}

function cssVar(name: string, fallback: string): string {
  const v = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  return v || fallback;
}

export function WaveformPlayer({ audioUrl, onRegenerate, onSaveAs }: Props) {
  const containerRef = useRef<HTMLDivElement>(null);
  const wsRef = useRef<WaveSurfer | null>(null);
  const [playing, setPlaying] = useState(false);

  useEffect(() => {
    if (!containerRef.current) return;
    const accent = cssVar("--accent", "#f2764b");
    const ws = WaveSurfer.create({
      container: containerRef.current,
      waveColor: cssVar("--border-strong", "#ddcdb9"),
      progressColor: accent,
      cursorColor: accent,
      barWidth: 2,
      barGap: 2,
      barRadius: 2,
      height: 68,
      url: audioUrl,
    });
    wsRef.current = ws;
    ws.on("play", () => setPlaying(true));
    ws.on("pause", () => setPlaying(false));
    ws.on("finish", () => setPlaying(false));

    return () => {
      ws.destroy();
      wsRef.current = null;
    };
  }, [audioUrl]);

  return (
    <div className="card waveform-player">
      <div ref={containerRef} className="waveform-container" />
      <div className="row">
        <button className="btn-primary" onClick={() => wsRef.current?.playPause()}>
          {playing ? "⏸ Pause" : "▶ Play"}
        </button>
        <button onClick={onRegenerate}>↻ Regenerate</button>
        <button onClick={onSaveAs}>⤓ Save As…</button>
      </div>
    </div>
  );
}
