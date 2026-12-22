import { type CallView, type CartLine, type Phase, money } from "../state";
import { Panel } from "./Panel";

const PHASE: Record<Phase, { label: string; className: string }> = {
  ordering: { label: "Taking order", className: "bg-line/60 text-ink/70" },
  awaiting_confirmation: { label: "Read back, waiting for yes", className: "bg-warn/15 text-warn" },
  confirmed: { label: "Confirmed", className: "bg-pass/15 text-pass" },
};

function details(l: CartLine): string {
  const parts = [l.size, l.temperature === "iced" ? "iced" : null, l.milk ? `${l.milk} milk` : null, ...l.modifiers];
  return parts.filter(Boolean).join(" · ").replaceAll("_", " ");
}

export function Ticket({ view }: { view: CallView }) {
  const cart = view.cart;
  const phase = cart ? PHASE[cart.phase] : null;
  return (
    <Panel
      title="Order ticket"
      hint="Changed only by the agent's tools"
      right={phase && <span className={`rounded-full px-2 py-0.5 text-[11px] font-medium ${phase.className}`}>{phase.label}</span>}
    >
      <div className="flex min-h-0 flex-1 flex-col overflow-y-auto p-4">
        <div className="relative rounded-t-md bg-card font-mono text-[13px] shadow-[0_1px_0_var(--color-line),0_6px_16px_-8px_rgb(42_29_21/0.25)]">
          <div className="border-b border-dashed border-line px-4 pb-3 pt-4 text-center">
            <div className="text-xs font-bold tracking-[0.2em]">SICHEEN'S CAFÉ</div>
            <div className="mt-0.5 text-[11px] text-muted">order {view.callId ? `#${view.callId.slice(0, 6)}` : "—"}</div>
          </div>

          <ul className="divide-y divide-dashed divide-line px-4">
            {(!cart || cart.lines.length === 0) && (
              <li className="py-6 text-center text-xs leading-relaxed text-muted">
                Nothing yet.
                <br />
                Try “a large oat latte and a croissant”.
              </li>
            )}
            {cart?.lines.map((l) => (
              <li
                key={`${l.line_id}-${view.changedLines.includes(l.line_id) ? cart.version : 0}`}
                className={`-mx-4 flex gap-3 px-4 py-2.5 ${view.changedLines.includes(l.line_id) ? "flash" : ""}`}
              >
                <span className="w-6 shrink-0 text-right font-bold">{l.quantity}×</span>
                <span className="min-w-0 flex-1">
                  <span className="block font-semibold">{l.name}</span>
                  {details(l) && <span className="block text-[11px] text-muted">{details(l)}</span>}
                </span>
                <span className="tabular-nums">{money(l.line_total_cents)}</span>
              </li>
            ))}
          </ul>

          <div className="flex items-baseline justify-between border-t-2 border-ink/80 px-4 py-3">
            <span className="text-xs font-bold tracking-widest">TOTAL</span>
            <span className="text-lg font-bold tabular-nums">{money(cart?.total_cents ?? 0)}</span>
          </div>

          {cart?.phase === "confirmed" && (
            <div className="pointer-events-none absolute right-3 top-3 rotate-[-10deg] rounded border-2 border-pass bg-card/80 px-1.5 py-0.5 text-[11px] font-bold tracking-widest text-pass opacity-80">
              CONFIRMED
            </div>
          )}
        </div>
        <div className="perforated rotate-180" />
      </div>
    </Panel>
  );
}
