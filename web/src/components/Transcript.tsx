import { useEffect, useRef } from "react";
import { type CallView, type Entry, clock } from "../state";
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

function Time({ ms, start }: { ms: number; start: number | null }) {
  return <span className="font-mono text-[10px] text-muted tabular-nums">{clock(ms - (start ?? 0))}</span>;
}

function Row({ e, start, customer }: { e: Entry; start: number | null; customer: string }) {
  switch (e.kind) {
    case "user":
      return (
        <div className="rise flex flex-col items-end gap-1">
          <div className="flex items-center gap-2">
            <Time ms={e.t_ms} start={start} />
            <span className="text-xs font-medium text-muted">{customer}</span>
          </div>
          <p
            className={
              e.ignored
                ? "max-w-[85%] rounded-2xl rounded-tr-sm border border-dashed border-line px-3.5 py-2 text-sm text-muted line-through decoration-muted/50"
                : "max-w-[85%] rounded-2xl rounded-tr-sm bg-espresso px-3.5 py-2 text-sm text-white"
            }
          >
            {e.text}
          </p>
          {e.ignored && <span className="text-[11px] text-muted">cough or noise, ignored</span>}
        </div>
      );
    case "agent":
      return (
        <div className="rise flex flex-col items-start gap-1">
          <div className="flex items-center gap-2">
            <span className="text-xs font-medium text-crema-dark">Agent</span>
            <Time ms={e.t_ms} start={start} />
          </div>
          <p className="max-w-[85%] rounded-2xl rounded-tl-sm border border-line bg-card px-3.5 py-2 text-sm">
            {e.text}
            {e.interrupted && (
              <span className="ml-1.5 rounded bg-warn/10 px-1.5 py-0.5 text-[11px] font-medium text-warn">cut off</span>
            )}
          </p>
        </div>
      );
    case "tool": {
      const icon = e.state === "running" ? "…" : e.state === "ok" ? "✓" : "✕";
      const tone = e.state === "error" ? "text-fail" : e.state === "ok" ? "text-pass" : "text-muted";
      return (
        <div className="rise flex items-center gap-2 pl-1 font-mono text-[11px] text-muted">
          <span className={`w-3 text-center ${tone}`}>{icon}</span>
          <span className="text-ink/70">{e.name}</span>
          <span className={e.state === "error" ? "text-fail" : ""}>{e.summary}</span>
        </div>
      );
    }
    case "note":
      return (
        <div className={`rise text-center text-xs italic ${e.tone === "warn" ? "text-warn" : "text-muted"}`}>{e.text}</div>
      );
  }
}

export function Transcript({ view, customer = "You", idle }: { view: CallView; customer?: string; idle?: string }) {
  const { ref, onScroll } = useStickToBottom(`${view.entries.length}-${view.partial}-${view.agentState}`);
  const empty = view.entries.length === 0 && !view.partial;
  return (
    <Panel title="Transcript" hint="What each side said, and the tools the agent used">
      <div ref={ref} onScroll={onScroll} className="flex min-h-0 flex-1 flex-col gap-3 overflow-y-auto px-4 py-4">
        {empty && (
          <p className="m-auto max-w-xs text-center text-sm text-muted">
            {view.callId ? "The agent is about to greet you…" : idle ?? "Waiting for the agent to join…"}
          </p>
        )}
        {view.entries.map((e) => (
          <Row key={e.id} e={e} start={view.startMs} customer={customer} />
        ))}
        {view.partial && (
          <div className="flex justify-end">
            <p className="max-w-[85%] rounded-2xl rounded-tr-sm bg-espresso/60 px-3.5 py-2 text-sm text-white">
              {view.partial}
            </p>
          </div>
        )}
        {!view.endReason && view.agentState === "thinking" && (
          <div className="dots flex gap-1 pl-2 text-lg leading-none text-crema" aria-label="Agent is thinking">
            <span>•</span>
            <span>•</span>
            <span>•</span>
          </div>
        )}
      </div>
    </Panel>
  );
}
