import { useEffect, useRef } from "react";
import { type CallView, type Entry, type VoiceCheck, clock } from "../state";
import { Icon } from "./Icon";
import { Panel } from "./Panel";

function useStickToBottom(dep: unknown) {
  const ref = useRef<HTMLDivElement>(null);
  const stuck = useRef(true);
  useEffect(() => {
    const el = ref.current;
    if (el && stuck.current) el.scrollTop = el.scrollHeight;
  }, [dep]);
  const onScroll = () => {
    const el = ref.current;
    if (el) stuck.current = el.scrollHeight - el.scrollTop - el.clientHeight < 40;
  };
  return { ref, onScroll };
}

function Who({ name, ms, start, align }: { name: string; ms: number; start: number | null; align: "left" | "right" }) {
  const time = <time className="font-mono text-[11px] tabular-nums text-muted">{clock(ms - (start ?? 0))}</time>;
  return (
    <div className="flex items-baseline gap-2 text-xs">
      {align === "right" && time}
      <span className="font-semibold text-muted">{name}</span>
      {align === "left" && time}
    </div>
  );
}

const score = (n: number, needs: number | null) => `voice score ${n.toFixed(2)}${needs === null ? "" : ` of ${needs.toFixed(2)} needed`}`;

const UNSCORED: Record<VoiceCheck["status"], string> = {
  enrolling: "learning this voice",
  too_short: "too short to voice-check",
  untimed: "voice not checked",
  match: "",
  other: "",
};

/** One mark per phrase in the bubble: its voice score, or why it has none. */
function VoiceMarks({ checks, needs }: { checks: VoiceCheck[]; needs: number | null }) {
  const marks = checks.map((c) => (c.score === null ? UNSCORED[c.status] : score(c.score, needs)));
  return (
    <p className="flex max-w-[85%] flex-wrap justify-end gap-x-2 text-[11px] text-muted">
      {marks.filter((m, i) => m !== marks[i - 1]).map((m, i) => (
        <span key={i} className={m.startsWith("voice score") ? "font-semibold text-pass" : ""}>{m}</span>
      ))}
    </p>
  );
}

function Row({ e, start, customer, needs }: { e: Entry; start: number | null; customer: string; needs: number | null }) {
  switch (e.kind) {
    case "other_voice":
      return (
        <li className="rise flex flex-col items-end gap-1">
          <Who name="Another voice" ms={e.t_ms} start={start} align="right" />
          <p className="max-w-[85%] rounded-2xl rounded-tr-md border border-dashed border-line px-3.5 py-2 text-sm text-muted">
            <s>{e.text}</s>
          </p>
          <p className="max-w-[85%] text-right text-[11px] font-semibold text-fail">
            ignored, not the customer{e.score === null ? "" : ` · ${score(e.score, needs)}`}
          </p>
        </li>
      );
    case "user":
      return (
        <li className="rise flex flex-col items-end gap-1">
          <Who name={customer} ms={e.t_ms} start={start} align="right" />
          {e.ignored ? (
            <p className="max-w-[85%] rounded-2xl rounded-tr-md border border-dashed border-line px-3.5 py-2 text-sm text-muted">
              <s>{e.text}</s>
              <span className="ml-2 text-xs not-italic">ignored as a cough or noise</span>
            </p>
          ) : (
            <p className="max-w-[85%] rounded-2xl rounded-tr-md bg-user px-3.5 py-2 text-sm leading-relaxed text-white">{e.text}</p>
          )}
          {!!e.voice?.length && <VoiceMarks checks={e.voice} needs={needs} />}
        </li>
      );
    case "agent":
      return (
        <li className="rise flex flex-col items-start gap-1">
          <Who name="Agent" ms={e.t_ms} start={start} align="left" />
          <p className="max-w-[85%] rounded-2xl rounded-tl-md border border-line bg-ground px-3.5 py-2 text-sm leading-relaxed">
            {e.text}
            {e.interrupted && <span className="ml-1.5 text-xs font-semibold text-warn">(cut off)</span>}
          </p>
        </li>
      );
    case "tool": {
      const tone = e.state === "error" ? "text-fail" : e.state === "ok" ? "text-pass" : "text-muted";
      return (
        <li className="rise flex items-start gap-2 pl-1 text-xs text-muted">
          <span className={`mt-px ${tone}`}>
            {e.state === "running" ? <Icon name="pending" className="size-3.5" label="Running" />
              : e.state === "ok" ? <Icon name="check" className="size-3.5" label="Done" />
              : <Icon name="x" className="size-3.5" label="Failed" />}
          </span>
          <code className="font-mono text-[11px] text-ink/80">{e.name}</code>
          <span className={e.state === "error" ? "text-fail" : ""}>{e.summary}</span>
        </li>
      );
    }
    case "note":
      return <li className={`rise py-1 text-center text-xs ${e.tone === "warn" ? "text-warn" : "text-muted"}`}>{e.text}</li>;
  }
}

export function Transcript({ view, customer = "You", idle }: { view: CallView; customer?: string; idle?: string }) {
  const { ref, onScroll } = useStickToBottom(`${view.entries.length}-${view.partial}-${view.agentState}`);
  const empty = view.entries.length === 0 && !view.partial;
  return (
    <Panel title="Transcript" hint="What each side said, and each tool the agent used">
      <div ref={ref} onScroll={onScroll} className="flex min-h-0 flex-1 flex-col overflow-y-auto px-4 py-4">
        {empty ? (
          <p className="m-auto max-w-xs text-center text-sm text-muted">
            {view.callId ? "The agent is about to greet you." : idle ?? "Waiting for the agent to join."}
          </p>
        ) : (
          <ol role="log" aria-live="polite" aria-label="Conversation" className="flex flex-col gap-3.5">
            {view.entries.map((e) => (
              <Row key={e.id} e={e} start={view.startMs} customer={customer} needs={view.voiceThreshold} />
            ))}
          </ol>
        )}
        {view.partial && (
          <div className="mt-3.5 flex justify-end">
            <p className="max-w-[85%] rounded-2xl rounded-tr-md bg-user/70 px-3.5 py-2 text-sm text-white" aria-hidden>
              {view.partial}
            </p>
          </div>
        )}
        {!view.endReason && view.agentState === "thinking" && (
          <div className="dots mt-3 flex gap-1 pl-2 text-lg leading-none text-accent" role="status" aria-label="Agent is thinking">
            <span>•</span>
            <span>•</span>
            <span>•</span>
          </div>
        )}
      </div>
    </Panel>
  );
}
