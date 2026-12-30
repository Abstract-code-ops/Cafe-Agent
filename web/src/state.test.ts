import { describe, expect, it } from "vitest";
import { type AgentEvent, buildView, clock, median, money } from "./state";

let seq = 0;
const ev = (t_ms: number, type: string, data: Record<string, any> = {}): AgentEvent => ({ seq: seq++, t_ms, type, data });

const latte = {
  line_id: "L1", item_id: "latte", name: "Latte", quantity: 1, size: "medium", milk: "oat", temperature: "hot",
  modifiers: [], unit_price_cents: 535, line_total_cents: 535, description: "1 medium oat latte",
};
const croissant = {
  line_id: "L2", item_id: "croissant", name: "Butter Croissant", quantity: 2, size: null, milk: null, temperature: null,
  modifiers: [], unit_price_cents: 350, line_total_cents: 700, description: "2 butter croissants",
};
const cart = (version: number, lines: any[], phase = "ordering") => ({
  version, phase, lines, total_cents: lines.reduce((s, l) => s + l.line_total_cents, 0),
});

const call: AgentEvent[] = [
  ev(300, "call.start", { call_id: "abc123", label: "S01 noise=loud", settings: { voice_lock: 0.35 } }),
  ev(450, "agent.state", { state: "speaking" }),
  ev(4600, "agent.text", { text: "Hi, welcome to Sicheen's Café! How can I help you?", interrupted: false }),
  ev(6000, "user.vad.start", { agent_speaking: false }),
  ev(6500, "stt.partial", { text: "a medium" }),
  ev(7990, "voice.check", { text: "A medium oat latte", status: "enrolling", score: null, seconds: 3.1 }),
  ev(8000, "stt.final", { text: "A medium oat latte" }),
  ev(8990, "voice.check", { text: "and two croissants.", status: "match", score: 0.63, seconds: 1.2 }),
  ev(9000, "stt.final", { text: "and two croissants." }),
  ev(9100, "tool.call", { call_id: "c1", name: "add_item", args: { item_id: "latte" } }),
  ev(9150, "tool.result", { call_id: "c1", name: "add_item", result: { ok: true, line_id: "L1", cart: cart(1, [latte]) } }),
  ev(9160, "cart.snapshot", cart(1, [latte])),
  ev(9200, "tool.call", { call_id: "c2", name: "add_item", args: { item_id: "croissant" } }),
  ev(9250, "tool.result", { call_id: "c2", name: "add_item", result: { ok: true, line_id: "L2", cart: cart(2, [latte, croissant]) } }),
  ev(9260, "cart.snapshot", cart(2, [latte, croissant])),
  ev(9300, "latency", { kind: "llm_ttft", ms: 400 }),
  ev(9400, "latency", { kind: "llm_ttft", ms: 600 }),
  ev(9500, "latency", { kind: "tts_ttfb", ms: null }),
  ev(11000, "stt.final", { text: "Ahem." }),
  ev(11010, "turn.ignored", { text: "Ahem." }),
  ev(11500, "voice.check", { text: "A large mocha with caramel.", status: "other", score: 0.12, seconds: 2.6 }),
  ev(11510, "turn.ignored", { text: "A large mocha with caramel.", reason: "other_voice" }),
  ev(12000, "tool.call", { call_id: "c3", name: "remove_item", args: { line_id: "L2" } }),
  ev(12050, "tool.result", { call_id: "c3", name: "remove_item", result: { ok: true, removed: "L2", cart: cart(3, [latte]) } }),
  ev(12060, "cart.snapshot", cart(3, [latte])),
  ev(12100, "tool.call", { call_id: "c4", name: "add_item", args: { item_id: "matcha" } }),
  ev(12150, "tool.error", { call_id: "c4", name: "add_item", kind: "invalid", error: "unknown_item", message: "Matcha isn't on the menu." }),
  ev(13000, "metric.update", { scorecard: { overall: "warn", score: 80, final: false, metrics: [] } }),
  ev(14000, "agent.text", { text: "Your total will be", interrupted: true }),
  ev(20000, "call.end", { reason: "order_complete" }),
];

describe("buildView", () => {
  const v = buildView(call);

  it("keeps call identity and end", () => {
    expect(v.callId).toBe("abc123");
    expect(v.label).toBe("S01 noise=loud");
    expect(v.startMs).toBe(300);
    expect(v.endReason).toBe("order_complete");
    expect(v.agentState).toBe("idle");
    expect(v.partial).toBeNull();
  });

  it("merges finals of one turn and marks noise turns", () => {
    const users = v.entries.filter((e) => e.kind === "user");
    expect(users.map((u) => u.text)).toEqual(["A medium oat latte and two croissants.", "Ahem."]);
    expect(users[1]).toMatchObject({ ignored: true });
  });

  it("shows each phrase's voice score, and another voice's phrase as ignored", () => {
    expect(v.voiceThreshold).toBe(0.35);
    const users = v.entries.filter((e) => e.kind === "user");
    expect(users[0].voice?.map((c) => [c.status, c.score])).toEqual([["enrolling", null], ["match", 0.63]]);
    expect(users[1].voice).toEqual([]); // "Ahem." had no voice check
    expect(v.entries.filter((e) => e.kind === "other_voice")).toMatchObject([{ text: "A large mocha with caramel.", score: 0.12 }]);
    expect(v.voiceChecks).toEqual([]);
    expect(buildView([ev(1, "call.start", { call_id: "x" })]).voiceThreshold).toBeNull();
  });

  it("turns tool calls into readable steps", () => {
    const tools = v.entries.filter((e) => e.kind === "tool");
    expect(tools.map((t) => [t.state, t.summary])).toEqual([
      ["ok", "added 1 medium oat latte"],
      ["ok", "added 2 butter croissants"],
      ["ok", "removed 2 butter croissants"],
      ["error", "Matcha isn't on the menu."],
    ]);
  });

  it("tracks the cart and which lines just changed", () => {
    expect(v.cart?.total_cents).toBe(535);
    expect(buildView(call.slice(0, 15)).changedLines).toEqual(["L2"]);
    expect(v.changedLines).toEqual([]);
  });

  it("shows the live partial until the final arrives", () => {
    expect(buildView(call.slice(0, 5)).partial).toBe("a medium");
  });

  it("collects latencies, skipping missing ones", () => {
    expect(v.latency).toEqual({ llm_ttft: [400, 600] });
    expect(median(v.latency.llm_ttft)).toBe(500);
  });

  it("marks interrupted agent speech and keeps the last scorecard", () => {
    expect(v.entries.find((e) => e.kind === "agent" && e.interrupted)).toBeTruthy();
    expect(v.scorecard?.overall).toBe("warn");
    expect(v.entries[v.entries.length - 1]).toMatchObject({ kind: "note", text: "Order placed, the agent hung up" });
  });
});

describe("format helpers", () => {
  it("formats", () => {
    expect(money(885)).toBe("$8.85");
    expect(clock(65_400)).toBe("1:05");
    expect(median([3, 1, 2])).toBe(2);
    expect(median([])).toBeNull();
  });
});
