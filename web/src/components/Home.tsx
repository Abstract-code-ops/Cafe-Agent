import { useEffect, useState } from "react";
import { type CallSummary, listCalls } from "../api";
import { type Status, END_REASONS, clock, money } from "../state";
import { Icon } from "./Icon";
import { StatusIcon } from "./Scorecard";

function when(iso: string): string {
  return new Date(iso).toLocaleString(undefined, { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });
}

function CallRow({ c }: { c: CallSummary }) {
  const status = (["pass", "warn", "fail"].includes(c.overall ?? "") ? c.overall : "pending") as Status;
  return (
    <li>
      <a
        href={`#/replay/${c.id}`}
        className="grid grid-cols-[auto_minmax(0,1fr)_auto] items-center gap-x-4 gap-y-1 px-4 py-3.5 transition-colors duration-150 hover:bg-ground sm:grid-cols-[auto_minmax(0,1fr)_auto_auto_auto]"
      >
        <StatusIcon status={status} />
        <span className="min-w-0">
          <span className="block truncate text-sm font-semibold">
            {c.label || (c.first_words ? `“${c.first_words}”` : "Unnamed call")}
          </span>
          <span className="block truncate text-xs text-muted">
            {when(c.started)} · {clock(c.seconds * 1000)} · {c.end_reason ? END_REASONS[c.end_reason] ?? "Ended" : "No end recorded"}
          </span>
        </span>
        <span className="hidden text-sm tabular-nums text-muted sm:block">
          {c.items ? `${c.items} item${c.items > 1 ? "s" : ""}, ${money(c.total_cents)}` : "No order"}
        </span>
        <span className="hidden w-14 text-right text-sm tabular-nums sm:block">
          {c.score == null ? "–" : <><b>{Math.round(c.score)}</b><span className="text-muted">/100</span></>}
        </span>
        <span className="flex items-center gap-1 text-xs font-semibold text-accent">
          <Icon name={c.has_audio ? "volume" : "play"} className="size-4" />
          {c.has_audio ? "Replay" : "Replay, no audio"}
        </span>
      </a>
    </li>
  );
}

export function Home() {
  const [calls, setCalls] = useState<CallSummary[] | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    listCalls().then(setCalls).catch(() => {
      setFailed(true);
      setCalls([]);
    });
  }, []);

  return (
    <div className="h-full overflow-y-auto">
      <div className="on-shell bg-shell text-on-shell">
        <div className="mx-auto max-w-5xl px-6 pb-14 pt-12 sm:pb-20 sm:pt-16">
          <h1 className="max-w-3xl font-display text-4xl leading-[1.1] text-balance sm:text-6xl">
            Order a coffee by voice at Sicheen's Café.
          </h1>
          <p className="mt-5 max-w-2xl text-lg leading-relaxed text-on-shell-muted text-pretty">
            Talk to the agent the way you would at the counter. Change your mind, talk over it, cough. The transcript, the
            order ticket and a rule-based scorecard update while you speak.
          </p>
          <div className="mt-8 flex flex-wrap items-center gap-x-5 gap-y-3">
            <a
              href="#/call"
              className="inline-flex h-12 items-center gap-2.5 rounded-full bg-accent-bright px-6 text-base font-semibold text-shell transition-colors duration-150 hover:bg-[#f0b884]"
            >
              <Icon name="mic" className="size-5" />
              Start a call
            </a>
            <span className="text-sm text-on-shell-muted">Uses your microphone. Calls end after 90 seconds.</span>
          </div>
        </div>
      </div>

      <div className="mx-auto max-w-5xl px-6 py-12">
        <dl className="grid gap-x-10 gap-y-6 border-b border-line pb-10 sm:grid-cols-3">
          <div>
            <dt className="font-semibold">Transcript</dt>
            <dd className="mt-1 text-sm leading-relaxed text-muted text-pretty">What you said, what the agent said, and every tool it used to change your order.</dd>
          </div>
          <div>
            <dt className="font-semibold">Order ticket</dt>
            <dd className="mt-1 text-sm leading-relaxed text-muted text-pretty">The real order, kept by the server. The AI can only change it through tools, never by talking.</dd>
          </div>
          <div>
            <dt className="font-semibold">Scorecard</dt>
            <dd className="mt-1 text-sm leading-relaxed text-muted text-pretty">Five checks computed from the call's event log. Same call in, same score out: no AI grades the AI.</dd>
          </div>
        </dl>

        <section className="pt-10" aria-labelledby="recorded">
          <h2 id="recorded" className="font-display text-2xl">Recorded calls</h2>
          <p className="mt-1 text-sm text-muted">Play a call back with its audio. The transcript, ticket and scorecard move with it.</p>
          {calls === null && <p className="mt-6 text-sm text-muted" role="status">Loading calls…</p>}
          {calls?.length === 0 && (
            <p className="mt-6 rounded-xl border border-dashed border-line px-5 py-6 text-sm text-muted">
              {failed
                ? "Couldn't load recorded calls. Is the web server running (python -m cafe_agent.web)?"
                : "No recorded calls yet. Each call you make is saved here when it ends."}
            </p>
          )}
          {calls && calls.length > 0 && (
            <ul className="mt-5 divide-y divide-line overflow-hidden rounded-xl border border-line bg-surface">
              {calls.map((c) => (
                <CallRow key={c.id} c={c} />
              ))}
            </ul>
          )}
        </section>
      </div>
    </div>
  );
}
