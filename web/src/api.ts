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

export type MenuItem = {
  id: string;
  name: string;
  category: "drink" | "food";
  sizes: { name: string; price_cents: number }[];
  price_cents: number | null;
  milk: boolean;
  temperatures: string[];
  modifiers: string[];
};
export type PricedOption = { id: string; name: string; price_cents: number };
export type Menu = { currency: string; items: MenuItem[]; milks: PricedOption[]; default_milk: string; modifiers: PricedOption[] };

let menuRequest: Promise<Menu> | null = null;
/** The menu never changes while the page is open, so it is fetched once. */
export function getMenu(): Promise<Menu> {
  menuRequest ??= fetch("/api/menu").then((r) => {
    if (!r.ok) throw new Error(`menu: ${r.status}`);
    return r.json();
  });
  menuRequest.catch(() => (menuRequest = null));
  return menuRequest;
}

export type Config = { show_saved_calls: boolean; can_delete: boolean };
export async function getConfig(): Promise<Config> {
  const r = await fetch("/api/config");
  if (!r.ok) throw new Error(`config: ${r.status}`);
  return r.json();
}

async function send(method: string, url: string): Promise<void> {
  const r = await fetch(url, { method });
  if (!r.ok) {
    const body = await r.json().catch(() => null);
    throw new Error(body?.detail ?? `${r.status} ${r.statusText}`);
  }
}

/** Moves the call's files to logs/deleted/ on the server; restoreCall undoes it. */
export const deleteCall = (id: string) => send("DELETE", `/api/calls/${id}`);
export const restoreCall = (id: string) => send("POST", `/api/calls/${id}/restore`);
