import { useEffect, useRef, useState } from "react";
import { hideCamera, useRecording } from "../recording";
import { Icon } from "./Icon";

const SIZES = [160, 220, 300];
const POS_KEY = "cafe.cameraBubble";
const MARGIN = 16;

type Saved = { x: number; y: number; size: number }; // x and y as fractions of the free space

function load(): Saved {
  try {
    const s = JSON.parse(localStorage.getItem(POS_KEY) ?? "");
    if (typeof s.x === "number" && typeof s.y === "number" && SIZES.includes(s.size)) return s;
  } catch {
    /* first time */
  }
  return { x: 0, y: 1, size: SIZES[1] }; // bottom left
}

/**
 * Your camera, floating over the page while a demo video records. The recording captures this tab,
 * so the bubble is in the video exactly where you see it. Drag it anywhere; its place is remembered.
 */
export function CameraBubble() {
  const rec = useRecording();
  const stream = rec.status === "recording" ? rec.camera : null;
  const video = useRef<HTMLVideoElement>(null);
  const [pos, setPos] = useState(load);
  const [viewport, setViewport] = useState({ w: window.innerWidth, h: window.innerHeight });
  const drag = useRef<{ dx: number; dy: number } | null>(null);

  useEffect(() => {
    if (video.current && stream) video.current.srcObject = stream;
  }, [stream]);

  useEffect(() => {
    const on = () => setViewport({ w: window.innerWidth, h: window.innerHeight });
    window.addEventListener("resize", on);
    return () => window.removeEventListener("resize", on);
  }, []);

  useEffect(() => localStorage.setItem(POS_KEY, JSON.stringify(pos)), [pos]);

  if (!stream) return null;

  const freeW = Math.max(0, viewport.w - pos.size - 2 * MARGIN);
  const freeH = Math.max(0, viewport.h - pos.size - 2 * MARGIN);
  const left = MARGIN + pos.x * freeW;
  const top = MARGIN + pos.y * freeH;

  const onPointerDown = (e: React.PointerEvent) => {
    if ((e.target as HTMLElement).closest("button")) return;
    e.currentTarget.setPointerCapture(e.pointerId);
    drag.current = { dx: e.clientX - left, dy: e.clientY - top };
  };
  const onPointerMove = (e: React.PointerEvent) => {
    if (!drag.current) return;
    const x = freeW ? (e.clientX - drag.current.dx - MARGIN) / freeW : 0;
    const y = freeH ? (e.clientY - drag.current.dy - MARGIN) / freeH : 0;
    setPos((p) => ({ ...p, x: Math.min(1, Math.max(0, x)), y: Math.min(1, Math.max(0, y)) }));
  };
  const onPointerUp = () => (drag.current = null);
  const nextSize = () => setPos((p) => ({ ...p, size: SIZES[(SIZES.indexOf(p.size) + 1) % SIZES.length] }));

  return (
    <div
      className="group fixed z-40 cursor-grab touch-none select-none active:cursor-grabbing"
      style={{ left, top, width: pos.size, height: pos.size }}
      onPointerDown={onPointerDown}
      onPointerMove={onPointerMove}
      onPointerUp={onPointerUp}
      onPointerCancel={onPointerUp}
      aria-label="Your camera, in the recording. Drag to move it."
      role="figure"
    >
      <video
        ref={video}
        autoPlay
        muted
        playsInline
        className="size-full rounded-full border-[3px] border-accent-bright bg-shell object-cover shadow-[0_10px_30px_-8px_rgb(29_23_20/0.55)] [transform:scaleX(-1)]"
      />
      <div className="absolute inset-x-0 bottom-1 flex justify-center gap-1.5 opacity-0 transition-opacity duration-150 group-hover:opacity-100 group-focus-within:opacity-100 pointer-coarse:opacity-100">
        <button
          type="button"
          onClick={(e) => {
            nextSize();
            if (e.detail > 0) e.currentTarget.blur(); // a mouse click: let the controls fade so they stay out of the video
          }}
          className="grid size-8 place-items-center rounded-full bg-shell/85 text-on-shell hover:bg-shell"
          aria-label="Change the camera size"
          title="Size"
        >
          <span className="text-xs font-bold">{["S", "M", "L"][SIZES.indexOf(pos.size)]}</span>
        </button>
        <button
          type="button"
          onClick={hideCamera}
          className="grid size-8 place-items-center rounded-full bg-shell/85 text-on-shell hover:bg-shell"
          aria-label="Turn the camera off for the rest of the recording"
          title="Hide camera"
        >
          <Icon name="close" className="size-4" />
        </button>
      </div>
    </div>
  );
}
