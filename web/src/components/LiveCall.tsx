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
import { Icon } from "./Icon";
import { analyseTrack } from "../audioGraph";
import { Spectrogram } from "./Spectrogram";
import { RecordingControls, RecordingNotice } from "./RecordingControls";
import { addAgentVoice, cancelRecording, nameRecording, useRecording } from "../recording";

/** An analyser on a live track, rebuilt when the track changes. */
function useTrackAnalyser(track: MediaStreamTrack | undefined): AnalyserNode | null {
  const [analyser, setAnalyser] = useState<AnalyserNode | null>(null);
  useEffect(() => {
    if (!track) return setAnalyser(null);
    try {
      const { analyser, stop } = analyseTrack(track);
      setAnalyser(analyser);
      return stop;
    } catch {
      setAnalyser(null);
    }
  }, [track]);
  return analyser;
}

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
    <div className="mr-2 flex items-center gap-2.5" title="Demo calls end automatically at the time limit">
      <div
        className="h-1.5 w-24 overflow-hidden rounded-full bg-shell-line"
        role="progressbar"
        aria-label="Call time used"
        aria-valuemin={0}
        aria-valuemax={max}
        aria-valuenow={Math.round(elapsed / 1000)}
      >
        <div
          className={`h-full transition-[width] duration-300 ${left < 15_000 ? "bg-[#f0c060]" : "bg-accent-bright"}`}
          style={{ width: `${(elapsed / (max * 1000)) * 100}%` }}
        />
      </div>
      <span className="font-mono text-xs tabular-nums text-on-shell-muted">{clock(elapsed)} / {clock(max * 1000)}</span>
    </div>
  );
}

function InCall({ conn, notice, onEnded }: { conn: Connection; notice: string | null; onEnded: (callId: string | null) => void }) {
  const [view, dispatch] = useReducer(applyEvent, emptyView);
  const [startedAt, setStartedAt] = useState<number | null>(null);
  const [noAgent, setNoAgent] = useState(false);
  const room = useRoomContext();
  const { localParticipant, isMicrophoneEnabled, microphoneTrack } = useLocalParticipant();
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
  const micAnalyser = useTrackAnalyser(microphoneTrack?.track?.mediaStreamTrack);
  const agentTrack = audioTrack?.publication?.track?.mediaStreamTrack;
  const agentAnalyser = useTrackAnalyser(agentTrack);
  const recording = useRecording();
  useEffect(() => addAgentVoice(agentTrack), [agentTrack, recording.status]);
  useEffect(() => {
    if (view.callId) nameRecording(view.callId);
  }, [view.callId]);
  return (
    <Dashboard
      view={view}
      live
      meter={!ended && <BarVisualizer state={agentState} trackRef={audioTrack} barCount={5} aria-label="Agent voice level" />}
      signal={
        <Spectrogram
          running={!ended}
          voices={[
            { label: "You", analyser: isMicrophoneEnabled ? micAnalyser : null },
            { label: "Agent", analyser: agentAnalyser },
          ]}
          note={!isMicrophoneEnabled && !ended ? "Muted" : undefined}
        />
      }
      controls={
        <>
          <RecordingControls />
          <Timer startedAt={startedAt} max={conn.max_seconds} ended={ended} />
          {!ended && (
            <>
              <Button
                pressed={!isMicrophoneEnabled}
                onClick={() => localParticipant.setMicrophoneEnabled(!isMicrophoneEnabled)}
              >
                <Icon name={isMicrophoneEnabled ? "mic" : "micOff"} />
                {isMicrophoneEnabled ? "Mute" : "Unmute"}
              </Button>
              <Button kind="danger" onClick={() => { setHungUp(true); room.disconnect(); }}>
                <Icon name="hangUp" />
                End call
              </Button>
            </>
          )}
        </>
      }
      below={
        <>
          <StartAudio
            label="Your browser blocked the agent's voice. Tap to hear it."
            className="mx-auto mt-3 inline-flex h-10 items-center rounded-full bg-accent px-5 text-sm font-semibold text-white hover:bg-accent-hover"
          />
          <RecordingNotice />
          {notice && (
            <p role="alert" className="mx-4 mt-3 rounded-lg border border-fail/30 bg-fail/5 px-4 py-3 text-sm text-fail sm:mx-5">
              {notice}
            </p>
          )}
          {noAgent && (
            <div role="status" className="mx-4 mt-3 rounded-lg border border-warn/30 bg-[#fdf3e0] px-4 py-3 text-sm sm:mx-5">
              <b>No agent has joined after 15 seconds.</b> Check that the agent is running: start it in a terminal with{" "}
              <code className="rounded bg-surface px-1.5 py-0.5 font-mono text-xs">python -m cafe_agent.agent dev</code>, then
              call again.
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
  const [notice, setNotice] = useState<string | null>(null); // a problem once the call is up
  const [joined, setJoined] = useState(false);
  const fail = (msg: string) => (joined ? setNotice(msg) : setError(msg));

  useEffect(() => {
    let cancelled = false;
    getToken()
      .then((c) => !cancelled && setConn(c))
      .catch((e) => !cancelled && setError(String(e.message ?? e)));
    return () => {
      cancelled = true;
    };
  }, []);

  const rec = useRecording();
  useEffect(() => {
    if (error && !joined) cancelRecording();
  }, [error, joined]);

  if (error) {
    return (
      <Centered>
        <h1 className="font-display text-2xl">Couldn't start the call</h1>
        <p className="mt-2 text-sm text-muted text-pretty">{error}</p>
        <div className="mt-6 flex items-center justify-center gap-4">
          <button
            type="button"
            onClick={() => window.location.reload()}
            className="inline-flex h-10 items-center rounded-full bg-accent px-5 text-sm font-semibold text-white hover:bg-accent-hover"
          >
            Try again
          </button>
          <a href="#/" className="text-sm font-semibold text-accent underline">Back to the start</a>
        </div>
        {rec.status === "error" && <p className="mt-4 text-xs text-muted">{rec.message}</p>}
      </Centered>
    );
  }
  if (!conn) return <Centered><p className="text-sm text-muted" role="status">Getting a line to the café…</p></Centered>;

  return (
    <div className="flex h-full flex-col">
      <LiveKitRoom
        serverUrl={conn.url}
        token={conn.token}
        connect={connected}
        audio={{ echoCancellation: true, noiseSuppression: true, autoGainControl: true }}
        video={false}
        className="flex min-h-0 flex-1 flex-col"
        onConnected={() => setJoined(true)}
        onDisconnected={() => setConnected(false)}
        onError={(e) => fail(e.message)}
        onMediaDeviceFailure={(f) =>
          fail(
            f === MediaDeviceFailure.PermissionDenied
              ? "Microphone access was blocked. Allow it in the browser's address bar and try again."
              : "No microphone found.",
          )
        }
      >
        <RoomAudioRenderer />
        <InCall conn={conn} notice={notice} onEnded={(id) => setEndedCall({ id })} />
      </LiveKitRoom>
      {endedCall && <EndedBar callId={endedCall.id} />}
    </div>
  );
}

function EndedBar({ callId }: { callId: string | null }) {
  return (
    <div className="on-shell flex flex-wrap items-center justify-center gap-3 bg-shell px-4 py-3 text-sm text-on-shell">
      <span className="text-on-shell-muted">The call is over.</span>
      {callId && (
        <a className="inline-flex h-9 items-center rounded-full border border-shell-line px-4 font-semibold hover:bg-shell-line" href={`#/replay/${callId}`}>
          Replay it with audio
        </a>
      )}
      <Button kind="primary" onClick={() => window.location.reload()}>Call again</Button>
    </div>
  );
}
