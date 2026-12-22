import type { ReactNode } from "react";
import type { CallView } from "../state";
import { Scorecard } from "./Scorecard";
import { Ticket } from "./Ticket";
import { Transcript } from "./Transcript";

function statusOf(view: CallView, live: boolean): { text: string; dot: string } {
  if (view.endReason) return { text: "Call ended", dot: "bg-pending" };
  if (!view.callId) return { text: live ? "Connecting…" : "Not started", dot: "bg-pending animate-pulse" };
  if (view.userSpeaking) return { text: live ? "You're speaking" : "Customer speaking", dot: "bg-espresso animate-pulse" };
  switch (view.agentState) {
    case "speaking":
      return { text: "Agent speaking", dot: "bg-crema animate-pulse" };
    case "thinking":
      return { text: "Agent thinking", dot: "bg-warn animate-pulse" };
    case "listening":
      return { text: "Listening", dot: "bg-pass" };
    default:
      return { text: "Starting…", dot: "bg-pending animate-pulse" };
  }
}

export function Dashboard({
  view, live, controls, badge, footer,
}: { view: CallView; live: boolean; controls: ReactNode; badge?: ReactNode; footer?: ReactNode }) {
  const status = statusOf(view, live);
  return (
    <div className="flex h-full flex-col">
      <header className="flex flex-wrap items-center gap-x-4 gap-y-2 border-b border-line bg-card/60 px-4 py-3 backdrop-blur sm:px-6">
        <a href="#/" className="text-sm text-muted hover:text-ink" aria-label="Back to start">←</a>
        <div className="min-w-0">
          <h1 className="font-serif text-lg leading-tight">Sicheen's Café</h1>
          <p className="truncate text-xs text-muted">
            {live ? "Live call" : "Replay"}
            {view.label && <> · <span className="font-medium text-ink/80">{view.label}</span></>}
          </p>
        </div>
        <div className="flex items-center gap-2 rounded-full border border-line bg-card px-3 py-1 text-xs font-medium" aria-live="polite">
          <span className={`size-2 rounded-full ${status.dot}`} />
          {status.text}
        </div>
        {badge}
        <div className="ml-auto flex items-center gap-2">{controls}</div>
      </header>

      {footer}

      <main className="grid min-h-0 flex-1 gap-4 overflow-y-auto p-4 sm:p-6 lg:grid-cols-[minmax(0,5fr)_minmax(0,3.4fr)_minmax(0,4fr)] lg:overflow-hidden">
        <div className="flex min-h-[420px] flex-col lg:min-h-0">
          <Transcript view={view} customer={live ? "You" : "Customer"} idle={live ? undefined : "Press Play to hear the call."} />
        </div>
        <div className="flex min-h-[320px] flex-col lg:min-h-0">
          <Ticket view={view} />
        </div>
        <div className="flex min-h-[420px] flex-col lg:min-h-0">
          <Scorecard view={view} />
        </div>
      </main>
    </div>
  );
}

export function Button({
  children, onClick, kind = "ghost", disabled, title,
}: { children: ReactNode; onClick?: () => void; kind?: "primary" | "danger" | "ghost"; disabled?: boolean; title?: string }) {
  const styles = {
    primary: "bg-crema text-white hover:bg-crema-dark",
    danger: "bg-fail text-white hover:bg-fail/90",
    ghost: "border border-line bg-card hover:bg-paper",
  }[kind];
  return (
    <button
      type="button"
      title={title}
      onClick={onClick}
      disabled={disabled}
      className={`inline-flex items-center gap-1.5 rounded-full px-3.5 py-1.5 text-sm font-medium transition-colors disabled:opacity-50 ${styles}`}
    >
      {children}
    </button>
  );
}

export function Centered({ children }: { children: ReactNode }) {
  return <div className="grid h-full place-items-center p-6 text-center"><div>{children}</div></div>;
}
