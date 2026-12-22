import type { ReactNode } from "react";
import type { CallView } from "../state";
import { Icon } from "./Icon";
import { Scorecard } from "./Scorecard";
import { Ticket } from "./Ticket";
import { Transcript } from "./Transcript";

function statusOf(view: CallView, live: boolean): { text: string; tone: string } {
  if (view.endReason) return { text: "Call ended", tone: "bg-on-shell-muted" };
  if (!view.callId) return { text: live ? "Connecting" : "Ready to play", tone: "bg-on-shell-muted" };
  if (view.userSpeaking) return { text: live ? "You're speaking" : "Customer speaking", tone: "bg-on-shell" };
  switch (view.agentState) {
    case "speaking":
      return { text: "Agent speaking", tone: "bg-accent-bright" };
    case "thinking":
      return { text: "Agent thinking", tone: "bg-accent-bright" };
    case "listening":
      return { text: "Listening", tone: "bg-[#7fc79b]" };
    default:
      return { text: "Starting", tone: "bg-on-shell-muted" };
  }
}

export function Dashboard({
  view, live, controls, meter, below,
}: { view: CallView; live: boolean; controls: ReactNode; meter?: ReactNode; below?: ReactNode }) {
  const status = statusOf(view, live);
  return (
    <div className="flex h-full flex-col">
      <header className="on-shell flex flex-wrap items-center gap-x-5 gap-y-3 bg-shell px-4 py-3 text-on-shell sm:px-6">
        <a
          href="#/"
          className="grid size-9 place-items-center rounded-full text-on-shell-muted transition-colors hover:bg-shell-line hover:text-on-shell pointer-coarse:size-11"
          aria-label="Back to the start page"
        >
          <Icon name="back" className="size-5" />
        </a>
        <div className="min-w-0">
          <h1 className="font-display text-lg leading-tight">Sicheen's Café</h1>
          <p className="truncate text-xs text-on-shell-muted">
            {live ? "Live call" : "Replay"}
            {view.label && <> · <span className="text-on-shell">{view.label}</span></>}
          </p>
        </div>
        <div className="flex items-center gap-3 text-sm" aria-live="polite">
          <span className={`size-2 rounded-full ${status.tone}`} aria-hidden />
          <span className="font-medium">{status.text}</span>
          {meter}
        </div>
        <div className="ml-auto flex flex-wrap items-center gap-2">{controls}</div>
      </header>

      {below}

      <main className="grid min-h-0 flex-1 gap-4 overflow-y-auto p-4 sm:p-5 lg:grid-cols-[minmax(0,5fr)_minmax(0,3.4fr)_minmax(0,4fr)] lg:overflow-hidden">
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

type Kind = "primary" | "danger" | "ghost";

/** Buttons for the espresso header. */
export function Button({
  children, onClick, kind = "ghost", disabled, title, label, pressed,
}: {
  children: ReactNode; onClick?: () => void; kind?: Kind; disabled?: boolean; title?: string; label?: string; pressed?: boolean;
}) {
  const styles: Record<Kind, string> = {
    primary: "bg-accent-bright text-shell hover:bg-[#f0b884]",
    danger: "bg-fail text-white hover:bg-[#9a1d13]",
    ghost: "border border-shell-line text-on-shell hover:bg-shell-line",
  };
  return (
    <button
      type="button"
      title={title}
      aria-label={label}
      aria-pressed={pressed}
      onClick={onClick}
      disabled={disabled}
      className={`inline-flex h-9 items-center gap-2 rounded-full px-4 text-sm font-semibold transition-colors duration-150 active:translate-y-px disabled:cursor-not-allowed disabled:opacity-50 pointer-coarse:h-11 ${styles[kind]}`}
    >
      {children}
    </button>
  );
}

export function Centered({ children }: { children: ReactNode }) {
  return <div className="grid h-full place-items-center p-6 text-center"><div className="max-w-md">{children}</div></div>;
}
