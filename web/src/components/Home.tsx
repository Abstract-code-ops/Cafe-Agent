import { useEffect, useState } from "react";
import { type CallSummary, deleteCall, getConfig, listCalls, restoreCall } from "../api";
import { type Status, END_REASONS, clock, money } from "../state";
import { Icon } from "./Icon";
import { StatusIcon } from "./Scorecard";
import { cameraWanted, setCameraWanted, startRecording, useRecording } from "../recording";

function when(iso: string): string {
  return new Date(iso).toLocaleString(undefined, { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });
}

const title = (c: CallSummary) => c.label || (c.first_words ? `“${c.first_words}”` : "Unnamed call");

function CallRow({ c, canDelete, onDelete }: { c: CallSummary; canDelete: boolean; onDelete: (c: CallSummary) => Promise<void> }) {
  const status = (["pass", "warn", "fail"].includes(c.overall ?? "") ? c.overall : "pending") as Status;
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);

  if (confirming) {
    return (
      <li
        className="flex flex-wrap items-center gap-x-4 gap-y-2 bg-[#fdf1ef] px-4 py-3.5"
        onKeyDown={(e) => e.key === "Escape" && setConfirming(false)}
      >
        <p className="min-w-0 flex-1 text-sm">
          <b className="font-semibold">Delete this call?</b> <span className="text-muted">{title(c)}</span>
          <span className="block text-xs text-muted">Its log and audio move to logs/deleted/, so you can undo.</span>
        </p>
        <div className="flex gap-2">
          <button
            type="button"
            autoFocus
            onClick={() => setConfirming(false)}
            className="inline-flex h-9 items-center rounded-full border border-line bg-surface px-4 text-sm font-semibold hover:bg-ground pointer-coarse:h-11"
          >
            Cancel
          </button>
          <button
            type="button"
            disabled={busy}
            onClick={async () => {
              setBusy(true);
              await onDelete(c).finally(() => setBusy(false));
            }}
            className="inline-flex h-9 items-center gap-2 rounded-full bg-fail px-4 text-sm font-semibold text-white hover:bg-[#9a1d13] disabled:opacity-60 pointer-coarse:h-11"
          >
            <Icon name="trash" />
            {busy ? "Deleting…" : "Delete call"}
          </button>
        </div>
      </li>
    );
  }

  return (
    <li className="group flex items-stretch">
      <a
        href={`#/replay/${c.id}`}
        className="grid min-w-0 flex-1 grid-cols-[auto_minmax(0,1fr)_auto] items-center gap-x-4 gap-y-1 py-3.5 pl-4 pr-2 transition-colors duration-150 hover:bg-ground sm:grid-cols-[auto_minmax(0,1fr)_auto_auto_auto]"
      >
        <StatusIcon status={status} />
        <span className="min-w-0">
          <span className="block truncate text-sm font-semibold">{title(c)}</span>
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
      {canDelete && (
        <button
          type="button"
          onClick={() => setConfirming(true)}
          className="grid w-11 shrink-0 place-items-center text-muted transition-colors duration-150 hover:bg-[#fdf1ef] hover:text-fail"
          aria-label={`Delete ${title(c)}`}
          title="Delete this call"
        >
          <Icon name="trash" className="size-4" />
        </button>
      )}
    </li>
  );
}

export function Home() {
  const rec = useRecording();
  const [camera, setCamera] = useState(cameraWanted);
  const [calls, setCalls] = useState<CallSummary[] | null>(null);
  const [failed, setFailed] = useState(false);
  const [canDelete, setCanDelete] = useState(false);
  const [deleted, setDeleted] = useState<{ call: CallSummary; index: number } | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  useEffect(() => {
    getConfig().then((c) => setCanDelete(c.can_delete), () => setCanDelete(false));
    listCalls().then(setCalls).catch(() => {
      setFailed(true);
      setCalls([]);
    });
  }, []);

  const remove = async (c: CallSummary) => {
    setProblem(null);
    try {
      await deleteCall(c.id);
      setDeleted({ call: c, index: calls?.findIndex((x) => x.id === c.id) ?? 0 });
      setCalls((list) => list?.filter((x) => x.id !== c.id) ?? null);
    } catch (e) {
      setProblem(`Couldn't delete the call: ${(e as Error).message}`);
    }
  };

  const undo = async () => {
    if (!deleted) return;
    setProblem(null);
    try {
      await restoreCall(deleted.call.id);
      setCalls((list) => {
        const next = [...(list ?? [])];
        next.splice(Math.max(0, deleted.index), 0, deleted.call);
        return next;
      });
      setDeleted(null);
    } catch (e) {
      setProblem(`Couldn't restore the call: ${(e as Error).message}`);
    }
  };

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
            <button
              type="button"
              onClick={async () => {
                if (await startRecording()) window.location.hash = "#/call";
              }}
              className="inline-flex h-12 items-center gap-2.5 rounded-full border border-shell-line px-6 text-base font-semibold text-on-shell transition-colors duration-150 hover:bg-shell-line"
            >
              <Icon name="record" className="size-5 text-[#ff8a7a]" />
              Record a demo video
            </button>
            <label className="inline-flex cursor-pointer items-center gap-2 text-sm text-on-shell">
              <input
                type="checkbox"
                checked={camera}
                onChange={(e) => {
                  setCamera(e.target.checked);
                  setCameraWanted(e.target.checked);
                }}
                className="size-4 accent-[var(--color-accent-bright)]"
              />
              Include my camera
            </label>
          </div>
          <p className="mt-4 max-w-2xl text-sm leading-relaxed text-on-shell-muted text-pretty">
            Uses your microphone. Calls end after 90 seconds. A demo video records this tab with your microphone exactly as
            it hears the room, plus the agent's voice, and downloads when you stop. Your camera shows as a bubble you can
            drag anywhere.
          </p>
          {rec.status === "error" && (
            <p role="alert" className="mt-3 text-sm font-semibold text-[#ff8a7a]">{rec.message}</p>
          )}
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
          <div aria-live="polite">
            {deleted && (
              <div className="mt-5 flex flex-wrap items-center gap-x-4 gap-y-2 rounded-xl bg-shell px-4 py-2.5 text-sm text-on-shell on-shell">
                <span className="min-w-0 flex-1">
                  <b className="font-semibold">Call deleted</b>{" "}
                  <span className="text-on-shell-muted">{title(deleted.call)}</span>
                </span>
                <button
                  type="button"
                  onClick={undo}
                  className="inline-flex h-9 items-center gap-2 rounded-full px-3 font-semibold text-accent-bright hover:bg-shell-line pointer-coarse:h-11"
                >
                  <Icon name="undo" />
                  Undo
                </button>
                <button
                  type="button"
                  onClick={() => setDeleted(null)}
                  className="grid size-9 place-items-center rounded-full text-on-shell-muted hover:bg-shell-line hover:text-on-shell pointer-coarse:size-11"
                  aria-label="Dismiss"
                >
                  <Icon name="close" />
                </button>
              </div>
            )}
            {problem && (
              <p role="alert" className="mt-5 rounded-xl border border-fail/30 bg-[#fdf1ef] px-4 py-3 text-sm text-fail">
                {problem}
              </p>
            )}
          </div>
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
                <CallRow key={c.id} c={c} canDelete={canDelete} onDelete={remove} />
              ))}
            </ul>
          )}
        </section>
      </div>
    </div>
  );
}
