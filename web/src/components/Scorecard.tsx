import { type CallView, type Metric, type Status, median } from "../state";
import { Panel } from "./Panel";

export const STATUS: Record<Status, { label: string; color: string; icon: string }> = {
  pending: { label: "Waiting", color: "var(--color-pending)", icon: "○" },
  pass: { label: "Pass", color: "var(--color-pass)", icon: "✓" },
  warn: { label: "Check", color: "var(--color-warn)", icon: "!" },
  fail: { label: "Fail", color: "var(--color-fail)", icon: "✕" },
};

const EXPLAIN: Record<string, string> = {
  tool_correctness: "Every tool call matched its schema and used real menu items and options.",
  slot_accuracy: "When you changed your mind, the agent changed the order in the same turn.",
  task_completion: "Every item is complete, the order was read back, and you said yes before it was placed.",
  faithfulness: "Everything the agent said exists on the menu, and every price it said matches the computed total.",
  interruption_recovery: "Talking over the agent stops it fast; coughs and noise don't derail the order.",
};

function Ring({ score, status }: { score: number | null; status: Status }) {
  const r = 30;
  const c = 2 * Math.PI * r;
  const pct = score ?? 0;
  return (
    <svg viewBox="0 0 72 72" className="size-20 shrink-0" role="img" aria-label={`Score ${score ?? "pending"}`}>
      <circle cx="36" cy="36" r={r} fill="none" stroke="var(--color-line)" strokeWidth="7" />
      <circle
        cx="36" cy="36" r={r} fill="none" stroke={STATUS[status].color} strokeWidth="7" strokeLinecap="round"
        strokeDasharray={`${(pct / 100) * c} ${c}`} transform="rotate(-90 36 36)"
        style={{ transition: "stroke-dasharray .6s ease, stroke .3s" }}
      />
      <text x="36" y="41" textAnchor="middle" className="fill-ink font-mono text-[17px] font-bold">
        {score == null ? "–" : Math.round(score)}
      </text>
    </svg>
  );
}

function MetricRow({ m }: { m: Metric }) {
  const s = STATUS[m.status];
  return (
    <li className="border-b border-line last:border-0">
      <details className="group">
        <summary className="flex cursor-pointer list-none items-start gap-3 px-4 py-3 hover:bg-paper/60">
          <span
            className="mt-0.5 grid size-5 shrink-0 place-items-center rounded-full text-[11px] font-bold text-white transition-colors"
            style={{ background: s.color }}
            aria-label={s.label}
          >
            {s.icon}
          </span>
          <span className="min-w-0 flex-1">
            <span className="flex items-center justify-between gap-2">
              <span className="text-sm font-medium">{m.name}</span>
              <span className="text-[11px] font-medium" style={{ color: s.color }}>{s.label}</span>
            </span>
            <span className="block text-xs text-muted">{m.summary}</span>
          </span>
        </summary>
        <div className="space-y-1.5 px-4 pb-3 pl-12 text-xs text-muted">
          <p className="text-ink/70">{EXPLAIN[m.key]}</p>
          {m.details.map((d, i) => (
            <p key={i} className="font-mono text-[11px]">{d}</p>
          ))}
        </div>
      </details>
    </li>
  );
}

function Latency({ label, ms }: { label: string; ms: number | null }) {
  return (
    <div className="flex-1 px-3 py-2.5 text-center">
      <div className="font-mono text-sm font-semibold tabular-nums">{ms == null ? "–" : `${(ms / 1000).toFixed(2)}s`}</div>
      <div className="text-[10px] uppercase tracking-wide text-muted">{label}</div>
    </div>
  );
}

export function Scorecard({ view }: { view: CallView }) {
  const card = view.scorecard;
  const overall = card?.overall ?? "pending";
  return (
    <Panel
      title="Live scorecard"
      hint="Deterministic checks on the event log, no AI judge"
      right={
        card?.final ? (
          <span className="rounded-full bg-ink px-2 py-0.5 text-[11px] font-medium text-white">Final</span>
        ) : (
          <span className="flex items-center gap-1.5 text-[11px] text-muted">
            <span className="size-1.5 animate-pulse rounded-full bg-crema" /> Live
          </span>
        )
      }
    >
      <div className="flex min-h-0 flex-1 flex-col overflow-y-auto">
        <div className="flex items-center gap-4 px-4 py-4">
          <Ring score={card?.score ?? null} status={overall} />
          <div>
            <div className="text-lg font-semibold" style={{ color: STATUS[overall].color }}>
              {card ? { pending: "Getting started", pass: "All good", warn: "Worth a look", fail: "Something went wrong" }[overall] : "Waiting for the call"}
            </div>
            <p className="text-xs text-muted">Pass counts 1, check ½, fail 0, over the checks that have started.</p>
          </div>
        </div>
        <ul className="border-t border-line">
          {(card?.metrics ?? []).map((m) => (
            <MetricRow key={m.key} m={m} />
          ))}
          {!card && <li className="px-4 py-6 text-center text-sm text-muted">The checks appear once the call starts.</li>}
        </ul>
        <div className="mt-auto border-t border-line">
          <div className="px-4 pt-2.5 text-[11px] font-medium text-muted">Typical response time (median)</div>
          <div className="flex divide-x divide-line">
            <Latency label="End of turn" ms={median(view.latency.end_of_turn)} />
            <Latency label="LLM first token" ms={median(view.latency.llm_ttft)} />
            <Latency label="Voice starts" ms={median(view.latency.tts_ttfb)} />
          </div>
        </div>
      </div>
    </Panel>
  );
}
