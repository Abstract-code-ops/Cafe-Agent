import { useEffect, useMemo, useRef, useState } from "react";
import { type SavedCall, getCall } from "../api";
import { buildView, clock } from "../state";
import { Button, Centered, Dashboard } from "./Dashboard";

const SPEEDS = [1, 1.5, 2];

/** Plays a saved call back: its audio, with the transcript, ticket and scorecard in step. */
export function Replay({ id }: { id: string }) {
  const [call, setCall] = useState<SavedCall | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    let tries = 0;
    const load = () =>
      getCall(id)
        .then((c) => !cancelled && setCall(c))
        .catch((e) => {
          // the log is written a moment after the call ends: retry a few times
          if (!cancelled && tries++ < 5 && /no such call/.test(e.message)) setTimeout(load, 2000);
          else if (!cancelled) setError(e.message);
        });
    load();
    return () => {
      cancelled = true;
    };
  }, [id]);

  if (error) {
    return (
      <Centered>
        <h1 className="font-serif text-2xl">Can't open this call</h1>
        <p className="mt-2 text-sm text-muted">{error}</p>
        <a href="#/" className="mt-6 inline-block text-sm font-medium text-crema-dark underline">Back</a>
      </Centered>
    );
  }
  if (!call) return <Centered><p className="text-sm text-muted">Loading the call…</p></Centered>;
  return <Player call={call} />;
}

function Player({ call }: { call: SavedCall }) {
  const events = useMemo(() => [...call.events].sort((a, b) => a.t_ms - b.t_ms || a.seq - b.seq), [call]);
  const lastMs = events.length ? events[events.length - 1].t_ms : 0;
  const offset = call.audio_offset_ms;
  const audio = useRef<HTMLAudioElement>(null);
  const [pos, setPos] = useState(0); // position in the log's clock (ms)
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState(1);
  const [duration, setDuration] = useState(lastMs);

  // Drive the position from the audio clock, or from a timer when there's no audio.
  useEffect(() => {
    if (!playing) return;
    let frame = 0;
    let last = performance.now();
    const tick = (now: number) => {
      if (audio.current && call.audio_url) {
        setPos(audio.current.currentTime * 1000 + offset);
      } else {
        setPos((p) => {
          const n = p + (now - last) * speed;
          if (n >= lastMs) setPlaying(false);
          return Math.min(n, lastMs);
        });
      }
      last = now;
      frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame);
  }, [playing, speed, offset, lastMs, call.audio_url]);

  useEffect(() => {
    if (audio.current) audio.current.playbackRate = speed;
  }, [speed]);

  const shown = useMemo(() => {
    let n = 0;
    while (n < events.length && events[n].t_ms <= pos) n++;
    return n;
  }, [events, pos]);
  const view = useMemo(() => buildView(events.slice(0, shown)), [events, shown]);

  const toggle = async () => {
    const a = audio.current;
    if (a && call.audio_url) {
      if (a.paused) {
        if (pos >= duration) seek(0);
        await a.play();
      } else a.pause();
    } else {
      if (!playing && pos >= lastMs) setPos(0);
      setPlaying(!playing);
    }
  };

  const seek = (ms: number) => {
    setPos(ms);
    if (audio.current && call.audio_url) audio.current.currentTime = Math.max(0, (ms - offset) / 1000);
  };

  const start = view.startMs ?? events[0]?.t_ms ?? 0;
  return (
    <div className="flex h-full flex-col">
      {call.audio_url && (
        <audio
          ref={audio}
          src={call.audio_url}
          preload="auto"
          onPlay={() => setPlaying(true)}
          onPause={() => setPlaying(false)}
          onEnded={() => {
            setPlaying(false);
            setPos(lastMs);
          }}
          onLoadedMetadata={(e) => {
            const d = e.currentTarget.duration;
            if (Number.isFinite(d)) setDuration(Math.max(lastMs, d * 1000 + offset));
          }}
        />
      )}
      <Dashboard
        view={view}
        live={false}
        controls={
          <>
            <Button kind="primary" onClick={toggle}>{playing ? "Pause" : pos > 0 && pos < duration ? "Resume" : "Play"}</Button>
            <Button
              onClick={() => setSpeed(SPEEDS[(SPEEDS.indexOf(speed) + 1) % SPEEDS.length])}
              title="Playback speed"
            >
              {speed}×
            </Button>
            <Button onClick={() => seek(duration)} title="Jump to the end of the call">End</Button>
          </>
        }
        footer={
          <div className="flex items-center gap-3 border-b border-line bg-card/40 px-4 py-2 sm:px-6">
            <span className="w-10 font-mono text-xs tabular-nums text-muted">{clock(pos - start)}</span>
            <input
              type="range"
              min={0}
              max={duration}
              step={100}
              value={Math.min(pos, duration)}
              onChange={(e) => seek(Number(e.target.value))}
              className="flex-1 accent-[var(--color-crema)]"
              aria-label="Position in the call"
            />
            <span className="w-10 font-mono text-xs tabular-nums text-muted">{clock(duration - start)}</span>
            {!call.audio_url && <span className="text-xs text-muted">no audio saved for this call</span>}
          </div>
        }
      />
    </div>
  );
}
