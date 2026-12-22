import { useEffect, useRef } from "react";

export type Voice = { label: string; analyser: AnalyserNode | null };

const LOW_HZ = 80;
const HIGH_HZ = 8000;
const STEP_PX = 2; // how far the picture scrolls each frame

// Espresso to crema to milk foam: quiet stays dark, loud glows.
const STOPS: [number, [number, number, number]][] = [
  [0, [42, 28, 21]],
  [0.35, [92, 50, 30]],
  [0.6, [164, 80, 26]],
  [0.82, [232, 163, 106]],
  [1, [253, 241, 226]],
];
const COLORS = (() => {
  const out = new Uint8ClampedArray(256 * 3);
  for (let i = 0; i < 256; i++) {
    const v = Math.pow(i / 255, 1.4);
    let k = 0;
    while (k < STOPS.length - 2 && v > STOPS[k + 1][0]) k++;
    const [a, ca] = STOPS[k];
    const [b, cb] = STOPS[k + 1];
    const f = Math.min(1, Math.max(0, (v - a) / (b - a)));
    for (let j = 0; j < 3; j++) out[i * 3 + j] = ca[j] + (cb[j] - ca[j]) * f;
  }
  return out;
})();

/**
 * A scrolling spectrogram, one row per voice: time runs left to right, pitch bottom to top on a log scale
 * from 80 Hz to 8 kHz, brightness is loudness. It keeps the last picture while paused.
 */
export function Spectrogram({ voices, running, note }: { voices: Voice[]; running: boolean; note?: string }) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const voicesRef = useRef(voices);
  voicesRef.current = voices;

  // Keep the canvas at the element's pixel size.
  useEffect(() => {
    const el = canvas.current;
    if (!el) return;
    const fit = () => {
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      const w = Math.round(el.clientWidth * dpr);
      const h = Math.round(el.clientHeight * dpr);
      if (el.width === w && el.height === h) return;
      el.width = w;
      el.height = h;
      const g = el.getContext("2d")!;
      g.fillStyle = "rgb(42 28 21)";
      g.fillRect(0, 0, w, h);
    };
    fit();
    const ro = new ResizeObserver(fit);
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  useEffect(() => {
    if (!running) return;
    const el = canvas.current;
    if (!el) return;
    const g = el.getContext("2d", { willReadFrequently: false })!;
    let frame = 0;
    let bins: Uint8Array<ArrayBuffer> | null = null;
    let column: ImageData | null = null;

    const draw = () => {
      const { width: w, height: h } = el;
      const step = Math.max(1, Math.round(STEP_PX * (w / el.clientWidth || 1)));
      const rows = voicesRef.current;
      if (!column || column.height !== h || column.width !== step) column = g.createImageData(step, h);
      const px = column.data;
      const gap = 1;
      const rowH = Math.floor((h - gap * (rows.length - 1)) / rows.length);

      rows.forEach((voice, r) => {
        const top = r * (rowH + gap);
        const a = voice.analyser;
        if (a) {
          if (!bins || bins.length !== a.frequencyBinCount) bins = new Uint8Array(a.frequencyBinCount);
          a.getByteFrequencyData(bins);
        }
        const hzPerBin = a ? a.context.sampleRate / a.fftSize : 1;
        for (let y = 0; y < rowH; y++) {
          // top of the row is the highest pitch
          const t = 1 - y / (rowH - 1);
          const hz = LOW_HZ * Math.pow(HIGH_HZ / LOW_HZ, t);
          const v = a && bins ? bins[Math.min(bins.length - 1, Math.round(hz / hzPerBin))] : 0;
          for (let x = 0; x < step; x++) {
            const o = ((top + y) * step + x) * 4;
            px[o] = COLORS[v * 3];
            px[o + 1] = COLORS[v * 3 + 1];
            px[o + 2] = COLORS[v * 3 + 2];
            px[o + 3] = 255;
          }
        }
        if (r < rows.length - 1) {
          for (let y = top + rowH; y < top + rowH + gap; y++)
            for (let x = 0; x < step; x++) {
              const o = (y * step + x) * 4;
              px[o] = 70; px[o + 1] = 52; px[o + 2] = 42; px[o + 3] = 255;
            }
        }
      });

      g.drawImage(el, -step, 0);
      g.putImageData(column, w - step, 0);
      frame = requestAnimationFrame(draw);
    };
    frame = requestAnimationFrame(draw);
    return () => cancelAnimationFrame(frame);
  }, [running]);

  return (
    <figure className="relative h-20 overflow-hidden rounded-lg border border-shell-line sm:h-24" aria-label="Spectrogram of both voices">
      <canvas ref={canvas} className="block h-full w-full" aria-hidden />
      <figcaption className="pointer-events-none absolute inset-0 flex flex-col text-xs font-semibold text-on-shell-muted">
        {voices.map((v) => (
          <span key={v.label} className="flex flex-1 items-start px-2 pt-1">
            <span className="rounded bg-shell/80 px-1.5 py-0.5">{v.label}</span>
          </span>
        ))}
      </figcaption>
      <span className="pointer-events-none absolute bottom-1 right-2 rounded bg-shell/80 px-1.5 py-0.5 text-xs text-on-shell-muted">
        {note ?? "80 Hz to 8 kHz, log scale"}
      </span>
    </figure>
  );
}
