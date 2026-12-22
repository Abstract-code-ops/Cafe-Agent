// Records a demo video in the browser: this tab's picture, the microphone exactly as it hears the room (no echo
// cancellation, noise suppression or gain control, unlike the copy sent to the agent), and the agent's voice.
import { useSyncExternalStore } from "react";
import { audioContext } from "./audioGraph";

export type RecState =
  | { status: "idle" }
  | { status: "recording"; startedAt: number; rawMic: boolean; camera: MediaStream | null; cameraProblem?: string }
  | { status: "saving" }
  | { status: "saved"; url: string; file: string; bytes: number }
  | { status: "error"; message: string };

let state: RecState = { status: "idle" };
const listeners = new Set<() => void>();
const set = (s: RecState) => {
  state = s;
  listeners.forEach((l) => l());
};

let recorder: MediaRecorder | null = null;
let chunks: Blob[] = [];
let cleanup: (() => void)[] = [];
let mix: AudioNode | null = null; // where voices join: a limiter feeding the recorder
let agentTrackId: string | null = null;
let fileStem = "sicheens-cafe-call";

/** The first container and codecs this browser can record: MP4 where supported, otherwise WebM. */
function pickType(): { mimeType: string; ext: string } {
  const types: [string, string][] = [
    ["video/mp4;codecs=avc1.640028,mp4a.40.2", "mp4"],
    ["video/mp4;codecs=avc1,opus", "mp4"],
    ["video/mp4", "mp4"],
    ["video/webm;codecs=vp9,opus", "webm"],
    ["video/webm;codecs=vp8,opus", "webm"],
    ["video/webm", "webm"],
  ];
  const hit = types.find(([t]) => MediaRecorder.isTypeSupported(t));
  return hit ? { mimeType: hit[0], ext: hit[1] } : { mimeType: "", ext: "webm" };
}

const CAMERA_KEY = "cafe.recordCamera";
/** Whether demo videos include your camera (a bubble on the page, so the tab capture records it). On by default. */
export const cameraWanted = () => localStorage.getItem(CAMERA_KEY) !== "0";
export const setCameraWanted = (on: boolean) => localStorage.setItem(CAMERA_KEY, on ? "1" : "0");

async function openCamera(): Promise<{ camera: MediaStream | null; cameraProblem?: string }> {
  if (!cameraWanted()) return { camera: null };
  try {
    const camera = await navigator.mediaDevices.getUserMedia({
      video: { facingMode: "user", width: { ideal: 720 }, height: { ideal: 720 }, frameRate: { ideal: 30 } },
    });
    return { camera };
  } catch (e) {
    const err = e as DOMException;
    return {
      camera: null,
      cameraProblem:
        err.name === "NotAllowedError"
          ? "Camera access was blocked, so the video is recording without it."
          : "No camera found, so the video is recording without it.",
    };
  }
}

/** Takes the camera out of the recording (and turns it off) partway through. */
export function hideCamera() {
  if (state.status !== "recording" || !state.camera) return;
  state.camera.getTracks().forEach((t) => t.stop());
  set({ ...state, camera: null });
}

/**
 * Asks to share this tab and the microphone, then starts recording. Call it straight from a click:
 * browsers only open the share picker in response to one.
 */
export async function startRecording(): Promise<boolean> {
  if (state.status === "recording") return true;
  if (!navigator.mediaDevices?.getDisplayMedia || typeof MediaRecorder === "undefined") {
    set({ status: "error", message: "This browser can't record the page. Use Chrome or Edge on a computer." });
    return false;
  }
  let screen: MediaStream | null = null;
  try {
    screen = await navigator.mediaDevices.getDisplayMedia({
      video: { frameRate: 30, width: { ideal: 1920 }, height: { ideal: 1080 } },
      audio: false,
      preferCurrentTab: true,
      selfBrowserSurface: "include",
      surfaceSwitching: "exclude",
    } as DisplayMediaStreamOptions);
    const mic = await navigator.mediaDevices.getUserMedia({
      audio: { echoCancellation: false, noiseSuppression: false, autoGainControl: false, channelCount: 1 },
    });
    const micTrack = mic.getAudioTracks()[0];
    const applied = micTrack.getSettings();
    const rawMic = !applied.echoCancellation && !applied.noiseSuppression && !applied.autoGainControl;
    const { camera, cameraProblem } = await openCamera();

    const ctx = audioContext();
    const dest = ctx.createMediaStreamDestination();
    // A limiter, so your voice and the agent's speaking at once can't clip. It only acts on peaks.
    const limiter = ctx.createDynamicsCompressor();
    limiter.threshold.value = -3;
    limiter.knee.value = 0;
    limiter.ratio.value = 20;
    limiter.attack.value = 0.002;
    limiter.release.value = 0.2;
    limiter.connect(dest);
    mix = limiter;
    const micSource = ctx.createMediaStreamSource(mic);
    micSource.connect(limiter);

    const video = screen.getVideoTracks()[0];
    const out = new MediaStream([video, ...dest.stream.getAudioTracks()]);
    const { mimeType, ext } = pickType();
    recorder = new MediaRecorder(out, { ...(mimeType && { mimeType }), videoBitsPerSecond: 6_000_000, audioBitsPerSecond: 160_000 });
    chunks = [];
    recorder.ondataavailable = (e) => e.data.size && chunks.push(e.data);
    recorder.onstop = () => {
      const blob = new Blob(chunks, { type: recorder?.mimeType || mimeType || "video/webm" });
      const url = URL.createObjectURL(blob);
      const file = `${fileStem}.${ext}`;
      const a = document.createElement("a");
      a.href = url;
      a.download = file;
      a.click();
      set({ status: "saved", url, file, bytes: blob.size });
    };
    const s = screen;
    cleanup = [
      () => micSource.disconnect(),
      () => limiter.disconnect(),
      () => mic.getTracks().forEach((t) => t.stop()),
      () => s.getTracks().forEach((t) => t.stop()),
      () => camera?.getTracks().forEach((t) => t.stop()),
    ];
    // Stopping the share from the browser's own bar ends the recording too.
    video.addEventListener("ended", () => stopRecording());
    agentTrackId = null;
    fileStem = `sicheens-cafe-${new Date().toISOString().slice(0, 16).replace(/[-:T]/g, "")}`;
    recorder.start(1000);
    set({ status: "recording", startedAt: Date.now(), rawMic, camera, cameraProblem });
    return true;
  } catch (e) {
    screen?.getTracks().forEach((t) => t.stop());
    const err = e as DOMException;
    set({
      status: "error",
      message:
        err.name === "NotAllowedError"
          ? "Recording needs permission to share this tab and use the microphone."
          : `Couldn't start recording: ${err.message}`,
    });
    return false;
  }
}

/** Adds the agent's voice to the recording. Safe to call again with the same track. */
export function addAgentVoice(track: MediaStreamTrack | undefined) {
  if (!track || !mix || state.status !== "recording" || track.id === agentTrackId) return;
  agentTrackId = track.id;
  const ctx = audioContext();
  const src = ctx.createMediaStreamSource(new MediaStream([track]));
  const level = ctx.createGain();
  level.gain.value = 0.8; // a touch under your voice, as it sounds in the room
  src.connect(level).connect(mix);
  cleanup.push(() => level.disconnect());
  cleanup.push(() => src.disconnect());
}

/** Names the file after the call, once its id is known. */
export function nameRecording(callId: string) {
  fileStem = `sicheens-cafe-${callId.slice(0, 8)}`;
}

export function stopRecording() {
  if (state.status !== "recording" || !recorder) return;
  set({ status: "saving" });
  recorder.stop();
  cleanup.forEach((f) => f());
  cleanup = [];
  mix = null;
}

/** Ends a recording without saving it (the call never started). */
export function cancelRecording() {
  if (state.status !== "recording" || !recorder) return;
  recorder.onstop = null;
  recorder.stop();
  cleanup.forEach((f) => f());
  cleanup = [];
  mix = null;
  chunks = [];
  set({ status: "error", message: "The recording was discarded because the call didn't start." });
}

export function dismissRecording() {
  if (state.status === "saved") URL.revokeObjectURL(state.url);
  if (state.status !== "recording") set({ status: "idle" });
}

export function useRecording(): RecState {
  return useSyncExternalStore(
    (l) => {
      listeners.add(l);
      return () => listeners.delete(l);
    },
    () => state,
  );
}
