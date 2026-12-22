import { useEffect, useState } from "react";
import { type CallSummary, listCalls } from "../api";
import { type Status, clock, money } from "../state";
import { STATUS } from "./Scorecard";

const PANELS = [
  { title: "Transcript", text: "What you said, what the agent said, and each tool it used to change the order." },
  { title: "Order ticket", text: "The real order, kept by the server. The AI can only change it through tools." },
  { title: "Live scorecard", text: "Five checks scored from the event log as the call happens. No AI grades the AI." },
];

function when(iso: string): string {
  const d = new Date(iso);
  return d.toLocaleString(undefined, { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });
}

export function Home() {
  const [calls, setCalls] = useState<CallSummary[] | null>(null);
  useEffect(() => {
    listCalls().then(setCalls).catch(() => setCalls([]));
  }, []);

  return (
    <div className="h-full overflow-y-auto">
      <div className="mx-auto max-w-5xl px-6 py-12 sm:py-16">
        <p className="text-sm font-medium tracking-wide text-crema-dark">Voice ordering agent · demo</p>
        <h1 className="mt-2 font-serif text-4xl leading-tight sm:text-5xl">
          Order a coffee by voice at <span className="whitespace-nowrap">Sicheen's Café</span>.
        </h1>
        <p className="mt-4 max-w-2xl text-lg text-muted">
          Talk to the agent like you would at the counter: change your mind, interrupt it, cough. Watch the order and
          a live scorecard update as you speak.
        </p>

        <div className="mt-8 flex flex-wrap items-center gap-4">
          <a
            href="#/call"
            className="inline-flex items-center gap-2 rounded-full bg-crema px-6 py-3 text-base font-semibold text-white shadow-sm transition-colors hover:bg-crema-dark"
          >
            <svg viewBox="0 0 24 24" className="size-5" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden>
              <rect x="9" y="3" width="6" height="11" rx="3" />
              <path d="M5 11a7 7 0 0 0 14 0M12 18v3" strokeLinecap="round" />
            </svg>
            Start a call
          </a>
          <span className="text-sm text-muted">Needs your microphone · ends after 90 seconds</span>
        </div>

        <div className="mt-12 grid gap-4 sm:grid-cols-3">
          {PANELS.map((p, i) => (
            <div key={p.title} className="rounded-2xl border border-line bg-card/70 p-5">
              <div className="font-mono text-xs text-crema-dark">0{i + 1}</div>
              <h2 className="mt-1 font-semibold">{p.title}</h2>
              <p className="mt-1 text-sm text-muted">{p.text}</p>
            </div>
          ))}
        </div>

        {calls && calls.length > 0 && (
          <section className="mt-14">
            <h2 className="font-serif text-2xl">Recorded calls</h2>
            <p className="mt-1 text-sm text-muted">Play one back with its audio, transcript, ticket and scorecard in step.</p>
            <ul className="mt-4 divide-y divide-line overflow-hidden rounded-2xl border border-line bg-card/70">
              {calls.map((c) => {
                const s = STATUS[(c.overall as Status) ?? "pending"] ?? STATUS.pending;
                return (
                  <li key={c.id}>
                    <a href={`#/replay/${c.id}`} className="flex flex-wrap items-center gap-x-4 gap-y-1 px-4 py-3 hover:bg-paper/70">
                      <span
                        className="grid size-6 shrink-0 place-items-center rounded-full text-xs font-bold text-white"
                        style={{ background: s.color }}
                        title={s.label}
                      >
                        {s.icon}
                      </span>
                      <span className="min-w-0 flex-1">
                        <span className="block truncate text-sm font-medium">{c.label || <span className="text-muted">Unnamed call</span>}</span>
                        <span className="block text-xs text-muted">
                          {when(c.started)} · {clock(c.seconds * 1000)} · #{c.id.slice(0, 6)}
                        </span>
                      </span>
                      <span className="text-sm tabular-nums text-muted">
                        {c.items ? `${c.items} item${c.items > 1 ? "s" : ""} · ${money(c.total_cents)}` : "no order"}
                      </span>
                      <span className="w-12 text-right font-mono text-sm tabular-nums">{c.score == null ? "–" : Math.round(c.score)}</span>
                      <span className="text-xs text-muted">{c.has_audio ? "▶ audio" : "no audio"}</span>
                    </a>
                  </li>
                );
              })}
            </ul>
          </section>
        )}
      </div>
    </div>
  );
}
