// The dashboard's view of a call, built only from the agent's event stream (the same events
// saved in logs/<run>.jsonl). One pure reducer serves live calls and replays alike.

export type AgentEvent = { seq: number; t_ms: number; type: string; data: Record<string, any> };

export type CartLine = {
  line_id: string;
  item_id: string;
  name: string;
  quantity: number;
  size: string | null;
  milk: string | null;
  temperature: string | null;
  modifiers: string[];
  unit_price_cents: number;
  line_total_cents: number;
  description: string;
};

export type Phase = "ordering" | "awaiting_confirmation" | "confirmed";
export type Cart = { version: number; phase: Phase; lines: CartLine[]; total_cents: number };

export type Status = "pending" | "pass" | "warn" | "fail";
export type Metric = {
  key: string;
  name: string;
  status: Status;
  summary: string;
  details: string[];
  value: number | null;
};
export type Scorecard = { overall: Status; score: number | null; final: boolean; metrics: Metric[] };

// The voice lock's verdict on one phrase: score is null when the phrase wasn't compared.
export type VoiceCheck = { text: string; status: "enrolling" | "match" | "other" | "too_short" | "untimed"; score: number | null };

export type Entry =
  | { kind: "user"; id: string; t_ms: number; text: string; ignored?: boolean; voice?: VoiceCheck[] }
  | { kind: "other_voice"; id: string; t_ms: number; text: string; score: number | null }
  | { kind: "agent"; id: string; t_ms: number; text: string; interrupted: boolean }
  | { kind: "tool"; id: string; t_ms: number; name: string; state: "running" | "ok" | "error"; summary: string }
  | { kind: "note"; id: string; t_ms: number; text: string; tone: "info" | "warn" };

export type AgentState = "connecting" | "initializing" | "listening" | "thinking" | "speaking" | "idle";

export type CallView = {
  callId: string | null;
  label: string;
  startMs: number | null; // t_ms of call.start
  lastMs: number;
  entries: Entry[];
  partial: string | null;
  voiceThreshold: number | null; // score a phrase needs; null when the voice lock is off
  voiceChecks: VoiceCheck[]; // verdicts whose phrase hasn't reached the transcript yet
  userSpeaking: boolean;
  agentState: AgentState;
  cart: Cart | null;
  changedLines: string[]; // line ids added or changed by the latest cart update
  scorecard: Scorecard | null;
  latency: Record<string, number[]>;
  endReason: string | null;
};

export const emptyView: CallView = {
  callId: null,
  label: "",
  startMs: null,
  lastMs: 0,
  entries: [],
  partial: null,
  voiceThreshold: null,
  voiceChecks: [],
  userSpeaking: false,
  agentState: "connecting",
  cart: null,
  changedLines: [],
  scorecard: null,
  latency: {},
  endReason: null,
};

export const money = (cents: number) => `$${(cents / 100).toFixed(2)}`;

export function clock(ms: number): string {
  const s = Math.max(0, Math.floor(ms / 1000));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

const SERVICE_ERRORS: Record<string, string> = {
  tts_error: "The agent's voice service failed, so it can't speak",
  stt_error: "The speech-to-text service failed, so the agent can't hear you",
  llm_error: "The AI model failed, so the agent can't answer",
};

export const END_REASONS: Record<string, string> = {
  order_complete: "Order placed, the agent hung up",
  time_limit: "Time limit reached",
  user_hangup: "You hung up",
  participant_disconnected: "You hung up",
  shutdown: "Call closed",
  error: "Call ended: a service the agent needs stopped working",
};

function toolSummary(name: string, data: Record<string, any>, before: Cart | null): string {
  const r = data.result ?? {};
  const line = (id?: string) => r.cart?.lines?.find((l: CartLine) => l.line_id === id);
  switch (name) {
    case "add_item":
      return `added ${line(r.line_id)?.description ?? r.line_id}`;
    case "modify_item":
      return `changed to ${line(r.line_id)?.description ?? r.line_id}`;
    case "remove_item":
      return `removed ${before?.lines.find((l) => l.line_id === r.removed)?.description ?? r.removed}`;
    case "review_order":
      return `read back, total ${money(r.total_cents ?? 0)}`;
    case "confirm_order":
      return `order confirmed, ${money(r.total_cents ?? 0)}`;
    case "get_cart":
      return "checked the order";
    default:
      return "done";
  }
}

/** The held voice verdict for this phrase, and the list without it. */
function takeVoiceCheck(held: VoiceCheck[], text: string): [VoiceCheck | undefined, VoiceCheck[]] {
  const i = held.findIndex((c) => c.text === text);
  return i < 0 ? [undefined, held] : [held[i], held.filter((_, j) => j !== i)];
}

function changedLineIds(before: Cart | null, after: Cart): string[] {
  const old = new Map((before?.lines ?? []).map((l) => [l.line_id, l.description]));
  return after.lines.filter((l) => old.get(l.line_id) !== l.description).map((l) => l.line_id);
}

export function applyEvent(v: CallView, e: AgentEvent): CallView {
  const d = e.data ?? {};
  const id = `${e.seq}`;
  const next: CallView = { ...v, lastMs: Math.max(v.lastMs, e.t_ms) };
  switch (e.type) {
    case "call.start":
      return {
        ...next, callId: d.call_id ?? null, label: d.label ?? "", startMs: e.t_ms, agentState: "initializing",
        voiceThreshold: d.settings?.voice_lock ?? null,
      };

    case "user.vad.start":
      return { ...next, userSpeaking: true };
    case "user.vad.stop":
      return { ...next, userSpeaking: false };

    case "stt.partial":
      return { ...next, partial: d.text || null };

    case "stt.final": {
      const text = (d.text ?? "").trim();
      if (!text) return { ...next, partial: null };
      const [check, voiceChecks] = takeVoiceCheck(v.voiceChecks, text);
      const voice = check ? [check] : [];
      const last = v.entries[v.entries.length - 1];
      // Speech-to-text often splits one turn into several finals: keep them in one bubble.
      if (last?.kind === "user" && !last.ignored) {
        const merged = { ...last, text: `${last.text} ${text}`, voice: [...(last.voice ?? []), ...voice] };
        return { ...next, partial: null, voiceChecks, entries: [...v.entries.slice(0, -1), merged] };
      }
      return { ...next, partial: null, voiceChecks, entries: [...v.entries, { kind: "user", id, t_ms: e.t_ms, text, voice }] };
    }

    case "voice.check":
      // Arrives just before the phrase itself (stt.final) or its turn.ignored: hold it until then.
      return { ...next, voiceChecks: [...v.voiceChecks, { text: (d.text ?? "").trim(), status: d.status, score: d.score ?? null }].slice(-8) };

    case "turn.ignored": {
      const text = (d.text ?? "").trim();
      if (d.reason === "other_voice") {
        const [check, voiceChecks] = takeVoiceCheck(v.voiceChecks, text);
        const entry: Entry = { kind: "other_voice", id, t_ms: e.t_ms, text, score: check?.score ?? null };
        return { ...next, voiceChecks, entries: [...v.entries, entry] };
      }
      const i = v.entries.findLastIndex((x) => x.kind === "user");
      const last = v.entries[i];
      if (last?.kind === "user" && last.text === text) {
        const entries = [...v.entries];
        entries[i] = { ...last, ignored: true };
        return { ...next, entries };
      }
      return { ...next, entries: [...v.entries, { kind: "note", id, t_ms: e.t_ms, tone: "info", text: `Ignored as noise: “${text}”` }] };
    }

    case "agent.state":
      return { ...next, agentState: d.state as AgentState };

    case "agent.text":
      return {
        ...next,
        entries: [...v.entries, { kind: "agent", id, t_ms: e.t_ms, text: d.text ?? "", interrupted: !!d.interrupted }],
      };

    case "false_interruption":
      return d.resumed
        ? { ...next, entries: [...v.entries, { kind: "note", id, t_ms: e.t_ms, tone: "info", text: "Noise paused the agent, it picked up where it left off" }] }
        : next;

    case "tool.call":
      return {
        ...next,
        entries: [...v.entries, { kind: "tool", id: `tool-${d.call_id}`, t_ms: e.t_ms, name: d.name, state: "running", summary: "…" }],
      };

    case "tool.result":
    case "tool.error": {
      const ok = e.type === "tool.result";
      const summary = ok ? toolSummary(d.name, d, v.cart) : d.message || d.error || "failed";
      const key = `tool-${d.call_id}`;
      const exists = v.entries.some((x) => x.id === key);
      const entry: Entry = { kind: "tool", id: key, t_ms: e.t_ms, name: d.name, state: ok ? "ok" : "error", summary };
      return {
        ...next,
        entries: exists ? v.entries.map((x) => (x.id === key ? { ...entry, t_ms: x.t_ms } : x)) : [...v.entries, entry],
      };
    }

    case "cart.snapshot": {
      const cart = d as Cart;
      return { ...next, cart, changedLines: changedLineIds(v.cart, cart) };
    }

    case "metric.update":
      return { ...next, scorecard: d.scorecard as Scorecard };

    case "latency": {
      if (typeof d.ms !== "number") return next;
      const list = [...(v.latency[d.kind] ?? []), d.ms];
      return { ...next, latency: { ...v.latency, [d.kind]: list } };
    }

    case "service.error": {
      const text = SERVICE_ERRORS[d.service] ?? "One of the agent's services failed";
      return { ...next, entries: [...v.entries, { kind: "note", id, t_ms: e.t_ms, tone: "warn", text }] };
    }

    case "call.end":
      return {
        ...next,
        endReason: d.reason ?? "ended",
        agentState: "idle",
        partial: null,
        entries: [...v.entries, { kind: "note", id, t_ms: e.t_ms, tone: "info", text: END_REASONS[d.reason] ?? "Call ended" }],
      };

    default:
      return next;
  }
}

export const buildView = (events: AgentEvent[]) => events.reduce(applyEvent, emptyView);

export function median(xs: number[] | undefined): number | null {
  if (!xs?.length) return null;
  const s = [...xs].sort((a, b) => a - b);
  const m = Math.floor(s.length / 2);
  return s.length % 2 ? s[m] : Math.round((s[m - 1] + s[m]) / 2);
}
