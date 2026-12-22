import type { AgentEvent } from "./state";

export type CallSummary = {
  id: string;
  started: string;
  label: string;
  first_words: string;
  seconds: number;
  end_reason: string | null;
  overall: string | null;
  score: number | null;
  items: number;
  total_cents: number;
  has_audio: boolean;
};

export type SavedCall = {
  summary: CallSummary;
  events: AgentEvent[];
  audio_url: string | null;
  audio_offset_ms: number;
};

export type Connection = { url: string; token: string; room: string; identity: string; max_seconds: number };

async function json<T>(r: Response): Promise<T> {
  if (!r.ok) {
    let msg = `${r.status} ${r.statusText}`;
    try {
      msg = (await r.json()).detail ?? msg;
    } catch {}
    throw new Error(msg);
  }
  return r.json();
}

export const getToken = () => fetch("/api/token", { method: "POST" }).then((r) => json<Connection>(r));
export const listCalls = () => fetch("/api/calls").then((r) => json<CallSummary[]>(r));
export const getCall = (id: string) => fetch(`/api/calls/${id}`).then((r) => json<SavedCall>(r));
