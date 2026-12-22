import { type CallView, type CartLine, type Phase, money } from "../state";

const PHASE: Record<Phase, string> = {
  ordering: "Taking the order",
  awaiting_confirmation: "Read back, waiting for a yes",
  confirmed: "Confirmed by the customer",
};

function details(l: CartLine): string {
  const parts = [l.size, l.temperature === "iced" ? "iced" : null, l.milk ? `${l.milk} milk` : null, ...l.modifiers];
  return parts.filter(Boolean).join(" · ").replaceAll("_", " ");
}

/** The order ticket is the column itself: a receipt, changed only by the agent's tools. */
export function Ticket({ view }: { view: CallView }) {
  const cart = view.cart;
  return (
    <section aria-labelledby="ticket-title" className="flex min-h-0 flex-1 flex-col">
      <div className="relative flex min-h-0 flex-col overflow-hidden rounded-t-xl border border-b-0 border-line bg-surface shadow-[0_6px_14px_-10px_rgb(29_23_20/0.35)]">
        <header className="border-b border-dashed border-line px-5 pb-3.5 pt-4 text-center">
          <h2 id="ticket-title" className="font-display text-base">Order ticket</h2>
          <p className="mt-0.5 font-mono text-xs text-muted">
            {view.callId ? `#${view.callId.slice(0, 6)} · ` : ""}
            {cart ? PHASE[cart.phase] : "No order yet"}
          </p>
          {cart?.phase === "confirmed" && (
            <span className="pointer-events-none absolute right-3 top-3 rotate-[-8deg] rounded border-2 border-pass px-1.5 py-0.5 font-mono text-[11px] font-bold tracking-widest text-pass">
              CONFIRMED
            </span>
          )}
        </header>

        <ul className="min-h-0 flex-1 divide-y divide-dashed divide-line overflow-y-auto px-5 font-mono text-[13px]" aria-label="Items">
          {(!cart || cart.lines.length === 0) && (
            <li className="py-8 text-center font-sans text-sm leading-relaxed text-muted">
              Items appear here as the agent adds them.
              <br />
              Try “a large oat latte and a croissant”.
            </li>
          )}
          {cart?.lines.map((l) => {
            const changed = view.changedLines.includes(l.line_id);
            return (
              <li
                key={`${l.line_id}-${changed ? cart.version : 0}`}
                className={`-mx-5 flex gap-3 px-5 py-3 ${changed ? "flash" : ""}`}
              >
                <span className="w-7 shrink-0 text-right font-bold tabular-nums">{l.quantity}×</span>
                <span className="min-w-0 flex-1">
                  <span className="block font-semibold">{l.name}</span>
                  {details(l) && <span className="block text-xs text-muted">{details(l)}</span>}
                </span>
                <span className="tabular-nums">{money(l.line_total_cents)}</span>
              </li>
            );
          })}
        </ul>

        <div className="flex items-baseline justify-between border-t-2 border-ink px-5 py-3.5 font-mono">
          <span className="text-sm font-bold">Total</span>
          <span className="text-xl font-bold tabular-nums" aria-live="polite">{money(cart?.total_cents ?? 0)}</span>
        </div>
        <p className="px-5 pb-4 text-center text-xs text-muted text-pretty">Only the agent's tools can change this ticket.</p>
      </div>
      <div className="perforated" aria-hidden />
    </section>
  );
}
