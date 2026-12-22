import { useEffect, useState } from "react";
import { dismissRecording, startRecording, stopRecording, useRecording } from "../recording";
import { clock } from "../state";
import { Button } from "./Dashboard";
import { Icon } from "./Icon";

function Elapsed({ since }: { since: number }) {
  const [now, setNow] = useState(Date.now());
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), 500);
    return () => clearInterval(t);
  }, []);
  return <span className="font-mono tabular-nums">{clock(now - since)}</span>;
}

/** Header buttons: start recording mid-call, or show the running recording with Stop. */
export function RecordingControls() {
  const rec = useRecording();
  if (rec.status === "recording") {
    return (
      <span className="flex items-center gap-2">
        <span className="flex items-center gap-1.5 text-sm font-semibold text-[#ff8a7a]" role="status">
          <Icon name="record" className="size-4" />
          Rec <Elapsed since={rec.startedAt} />
        </span>
        <Button onClick={stopRecording} label="Stop recording and save the video">
          <Icon name="stop" />
          Stop and save
        </Button>
      </span>
    );
  }
  if (rec.status === "saving") return <span className="text-sm text-on-shell-muted" role="status">Saving video…</span>;
  return (
    <Button onClick={() => void startRecording()} title="Record this tab with your microphone and the agent's voice">
      <Icon name="record" className="size-4 text-[#ff8a7a]" />
      Record
    </Button>
  );
}

/** A line under the header: the saved file, a failure, or a warning that the browser kept processing the mic. */
export function RecordingNotice() {
  const rec = useRecording();
  if (rec.status === "saved") {
    return (
      <div role="status" className="mx-4 mt-3 flex flex-wrap items-center gap-x-4 gap-y-2 rounded-lg border border-pass/30 bg-[#eef6f0] px-4 py-2.5 text-sm sm:mx-5">
        <span className="min-w-0 flex-1">
          <b className="font-semibold">Video saved</b> to your downloads as <code className="font-mono text-xs">{rec.file}</code> (
          {(rec.bytes / 1e6).toFixed(1)} MB).
        </span>
        <a href={rec.url} download={rec.file} className="inline-flex items-center gap-1.5 font-semibold text-accent underline">
          <Icon name="download" />
          Download again
        </a>
        <button type="button" onClick={dismissRecording} className="grid size-9 place-items-center rounded-full text-muted hover:bg-surface" aria-label="Dismiss">
          <Icon name="close" />
        </button>
      </div>
    );
  }
  if (rec.status === "error") {
    return (
      <p role="alert" className="mx-4 mt-3 rounded-lg border border-fail/30 bg-[#fdf1ef] px-4 py-2.5 text-sm text-fail sm:mx-5">
        {rec.message}
      </p>
    );
  }
  if (rec.status === "recording" && rec.cameraProblem) {
    return (
      <p role="status" className="mx-4 mt-3 rounded-lg border border-warn/30 bg-[#fdf3e0] px-4 py-2.5 text-sm sm:mx-5">
        {rec.cameraProblem}
      </p>
    );
  }
  if (rec.status === "recording" && !rec.rawMic) {
    return (
      <p role="status" className="mx-4 mt-3 rounded-lg border border-warn/30 bg-[#fdf3e0] px-4 py-2.5 text-sm sm:mx-5">
        This browser kept some processing on the microphone copy for the video, so it may not sound fully raw.
      </p>
    );
  }
  return null;
}
