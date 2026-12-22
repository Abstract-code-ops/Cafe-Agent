import {
  BarVisualizer,
  LiveKitRoom,
  RoomAudioRenderer,
  StartAudio,
  useConnectionState,
  useDataChannel,
  useLocalParticipant,
  useRoomContext,
  useVoiceAssistant,
} from "@livekit/components-react";
import { ConnectionState, MediaDeviceFailure } from "livekit-client";
import { useEffect, useReducer, useState } from "react";
import { type Connection, getToken } from "../api";
import { type AgentEvent, applyEvent, clock, emptyView } from "../state";
import { Button, Centered, Dashboard } from "./Dashboard";

const decoder = new TextDecoder();
const NO_AGENT_AFTER_MS = 15_000;

function Timer({ startedAt, max, ended }: { startedAt: number | null; max: number; ended: boolean }) {
  const [now, setNow] = useState(Date.now());
  useEffect(() => {
    if (ended) return;
    const t = setInterval(() => setNow(Date.now()), 250);
    return () => clearInterval(t);
  }, [ended]);
  const elapsed = startedAt ? Math.min(max * 1000, now - startedAt) : 0;
  const left = max * 1000 - elapsed;
  return (
    <div className="flex items-center gap-2" title="The demo call ends automatically at the limit">
      <div className="h-1.5 w-24 overflow-hidden rounded-full bg-line">
        <div
          className={`h-full transition-[width] duration-300 ${left < 15_000 ? "bg-warn" : "bg-crema"}`}
          style={{ width: `${(elapsed / (max * 1000)) * 100}%` }}
        />
      </div>
      <span className="font-mono text-xs tabular-nums text-muted">{clock(elapsed)} / {clock(max * 1000)}</span>
    </div>
  );
}

function InCall({ conn, onEnded }: { conn: Connection; onEnded: (callId: string | null) => void }) {
  const [view, dispatch] = useReducer(applyEvent, emptyView);
  const [startedAt, setStartedAt] = useState<number | null>(null);
  const [noAgent, setNoAgent] = useState(false);
  const room = useRoomContext();
  const { localParticipant, isMicrophoneEnabled } = useLocalParticipant();
  const { state: agentState, audioTrack } = useVoiceAssistant();

  useDataChannel("events", (msg) => {
    try {
      const e = JSON.parse(decoder.decode(msg.payload)) as AgentEvent;
      if (e.type === "call.start") setStartedAt(Date.now());
      dispatch(e);
    } catch {
      /* not one of ours */
    }
  });

  useEffect(() => {
    if (view.callId) return setNoAgent(false);
    const t = setTimeout(() => setNoAgent(true), NO_AGENT_AFTER_MS);
    return () => clearTimeout(t);
  }, [view.callId]);

  // If the room closes before the agent's "call.end" reaches us, end the view here.
  const connection = useConnectionState();
  const [wasConnected, setWasConnected] = useState(false);
  const [hungUp, setHungUp] = useState(false);
  useEffect(() => {
    if (connection === ConnectionState.Connected) setWasConnected(true);
    if (connection === ConnectionState.Disconnected && wasConnected && !view.endReason) {
      dispatch({ seq: -1, t_ms: view.lastMs, type: "call.end", data: { reason: hungUp ? "user_hangup" : "disconnected" } });
    }
  }, [connection, wasConnected, hungUp, view.endReason, view.lastMs]);

  useEffect(() => {
    if (view.endReason) onEnded(view.callId);
  }, [view.endReason, view.callId, onEnded]);

  const ended = !!view.endReason;
  return (
    <Dashboard
      view={view}
      live
      badge={!ended && <BarVisualizer state={agentState} trackRef={audioTrack} barCount={5} />}
      controls={
        <>
          <Timer startedAt={startedAt} max={conn.max_seconds} ended={ended} />
          {!ended && (
            <>
              <Button onClick={() => localParticipant.setMicrophoneEnabled(!isMicrophoneEnabled)}>
                {isMicrophoneEnabled ? "Mute" : "Unmute"}
              </Button>
              <Button kind="danger" onClick={() => { setHungUp(true); room.disconnect(); }}>End call</Button>
            </>
          )}
        </>
      }
      footer={
        <>
          <StartAudio
            label="Tap to hear the agent"
            className="mx-auto mt-3 rounded-full bg-crema px-4 py-1.5 text-sm font-medium text-white"
          />
          {noAgent && (
            <div className="mx-4 mt-3 rounded-xl border border-warn/40 bg-warn/10 px-4 py-3 text-sm sm:mx-6">
              <b>No agent has joined yet.</b> Is the worker running? Start it in a terminal with{" "}
              <code className="rounded bg-card px-1.5 py-0.5 font-mono text-xs">python -m cafe_agent.agent dev</code>
            </div>
          )}
        </>
      }
    />
  );
}

export function LiveCall() {
  const [conn, setConn] = useState<Connection | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [connected, setConnected] = useState(true);
  const [endedCall, setEndedCall] = useState<{ id: string | null } | null>(null);

  useEffect(() => {
    let cancelled = false;
    getToken()
      .then((c) => !cancelled && setConn(c))
      .catch((e) => !cancelled && setError(String(e.message ?? e)));
    return () => {
      cancelled = true;
    };
  }, []);

  if (error) {
    return (
      <Centered>
        <h1 className="font-serif text-2xl">Couldn't start the call</h1>
        <p className="mt-2 text-sm text-muted">{error}</p>
        <a href="#/" className="mt-6 inline-block text-sm font-medium text-crema-dark underline">Back</a>
      </Centered>
    );
  }
  if (!conn) return <Centered><p className="text-sm text-muted">Getting a line to the café…</p></Centered>;

  return (
    <div className="flex h-full flex-col">
      <LiveKitRoom
        serverUrl={conn.url}
        token={conn.token}
        connect={connected}
        audio={{ echoCancellation: true, noiseSuppression: true, autoGainControl: true }}
        video={false}
        className="flex min-h-0 flex-1 flex-col"
        onDisconnected={() => setConnected(false)}
        onError={(e) => setError(e.message)}
        onMediaDeviceFailure={(f) =>
          setError(
            f === MediaDeviceFailure.PermissionDenied
              ? "Microphone access was blocked. Allow it in the browser's address bar and try again."
              : "No microphone found.",
          )
        }
      >
        <RoomAudioRenderer />
        <InCall conn={conn} onEnded={(id) => setEndedCall({ id })} />
      </LiveKitRoom>
      {endedCall && <EndedBar callId={endedCall.id} />}
    </div>
  );
}

function EndedBar({ callId }: { callId: string | null }) {
  return (
    <div className="flex flex-wrap items-center justify-center gap-3 border-t border-line bg-card px-4 py-3 text-sm">
      <span className="text-muted">Call over.</span>
      {callId && (
        <a className="font-medium text-crema-dark underline" href={`#/replay/${callId}`}>
          Replay it with audio
        </a>
      )}
      <Button kind="primary" onClick={() => window.location.reload()}>Call again</Button>
    </div>
  );
}
