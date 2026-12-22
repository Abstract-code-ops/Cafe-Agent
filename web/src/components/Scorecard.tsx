import { type CallView, type Metric, type Status, median } from "../state";
import { Icon, type IconName } from "./Icon";
import { Panel } from "./Panel";

export const STATUS: Record<Status, { label: string; text: string; bg: string; icon: IconName }> = {
  pending: { label: "Not yet", text: "text-muted", bg: "bg-pending", icon: "pending" },
  pass: { label: "Pass", text: "text-pass", bg: "bg-pass", icon: "check" },
  warn: { label: "Check", text: "text-warn", bg: "bg-warn", icon: "alert" },
  fail: { label: "Fail", text: "text-fail", bg: "bg-fail", icon: "x" },
};

const EXPLAIN: Record<string, string> = {
  tool_correctness: "Every tool call matched its schema and used real menu items and options.",
  slot_accuracy: "When the customer changed their mind, the agent changed the order in the same turn.",
  task_completion: "Every item is complete, the order was read back, and the customer said yes before it was placed.",
  faithfulness: "Every item the agent named is on the menu, and every price it said matches the computed total.",
  interruption_recovery: "Talking over the agent stops it quickly, and coughs or noise don't derail the order.",
};

export function StatusIcon({ status, size = "size-6" }: { status: Status; size?: string }) {
  const s = STATUS[status];
  return (
    <span className={`grid ${size} shrink-0 place-items-center rounded-full text-white transition-colors duration-200 ${s.bg}`}>
      <Icon name={s.icon} className="size-3.5" label={s.label} />
    </span>
  );
}

function verdict(metrics: Metric[]): string {
  const started = metrics.filter((m) => m.status !== "pending");
  if (!started.length) return "Checks start as the call goes";
  const pass = started.filter((m) => m.status === "pass").length;
  return `${pass} of ${started.length} checks pass`;
}

function MetricRow({ m }: { m: Metric }) {
  const s = STATUS[m.status];
  return (
    <li className="border-b border-line last:border-0">
      <details className="group">
        <summary className="flex cursor-pointer list-none items-start gap-3 px-4 py-3 transition-colors duration-150 hover:bg-ground">
          <StatusIcon status={m.status} />
          <span className="min-w-0 flex-1">
            <span className="flex items-baseline justify-between gap-2">
              <span className="text-sm font-semibold">{m.name}</span>
              <span className={`text-xs font-semibold ${s.text}`}>{s.label}</span>
            </span>
            <span className="block text-xs text-muted">{m.summary}</span>
          </span>
          <Icon name="chevron" className="chev mt-1 size-4 shrink-0 text-muted transition-transform duration-200" />
        </summary>
        <div className="space-y-1.5 pb-3.5 pl-13 pr-4 text-xs">
          <p className="text-ink/80">{EXPLAIN[m.key]}</p>
          {m.details.map((d, i) => (
            <p key={i} className="font-mono text-[11px] text-muted">{d}</p>
          ))}
        </div>
      </details>
    </li>
  );
}

function Latency({ label, ms }: { label: string; ms: number | null }) {
  return (
    <div className="flex flex-1 flex-col-reverse px-3 py-3">
      <dt className="text-xs text-muted">{label}</dt>
      <dd className="font-mono text-base font-semibold tabular-nums">{ms == null ? "–" : `${(ms / 1000).toFixed(2)} s`}</dd>
    </div>
  );
}

export function Scorecard({ view }: { view: CallView }) {
  const card = view.scorecard;
  const overall = card?.overall ?? "pending";
  return (
    <Panel
      title="Scorecard"
      hint="Rule-based checks on the call's event log, no AI judge"
      right={<span className="text-xs font-semibold text-muted">{card?.final ? "Final" : card ? "Updating" : ""}</span>}
    >
      <div className="flex min-h-0 flex-1 flex-col overflow-y-auto">
        <div className="flex items-center gap-3 px-4 py-4">
          <StatusIcon status={overall} size="size-9" />
          <div className="min-w-0 flex-1">
            <p className={`text-base font-semibold ${STATUS[overall].text}`}>{card ? verdict(card.metrics) : "Waiting for the call"}</p>
            <p className="text-xs text-muted" title="Pass counts 1, check ½, fail 0, averaged over the checks that have started">
              Score {card?.score == null ? "–" : Math.round(card.score)} / 100
            </p>
          </div>
        </div>
        <ul className="border-t border-line">
          {(card?.metrics ?? []).map((m) => (
            <MetricRow key={m.key} m={m} />
          ))}
          {!card && <li className="px-4 py-8 text-center text-sm text-muted">Five checks appear once the call starts.</li>}
        </ul>
        <div className="mt-auto border-t border-line">
          <p className="px-4 pt-3 text-xs font-semibold text-muted">Response time, median</p>
          <dl className="flex divide-x divide-line">
            <Latency label="End of turn" ms={median(view.latency.end_of_turn)} />
            <Latency label="First LLM token" ms={median(view.latency.llm_ttft)} />
            <Latency label="Voice starts" ms={median(view.latency.tts_ttfb)} />
          </dl>
        </div>
      </div>
    </Panel>
  );
}
