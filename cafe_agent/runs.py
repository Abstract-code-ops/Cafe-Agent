"""List and label saved test runs, without restarting the worker between runs.

  python -m cafe_agent.runs                                  # list runs in logs/
  python -m cafe_agent.runs tag "noise=med voice=low"        # label the newest run
  python -m cafe_agent.runs tag "noise=med voice=low" logs/<file>.jsonl
  python -m cafe_agent.runs tag "S02 noise=med" 85cc86                 # by call id (or time, e.g. 144239)

Tagging rewrites the label inside the log, renames the file to include it, and,
if DATABASE_URL is set, updates the same run in Neon.
"""
from __future__ import annotations

import argparse
import asyncio
import os
import re
import sys
from pathlib import Path

from .events import Event, read_jsonl, write_jsonl
from .summarize import main as summarize_main

LOG_DIR = Path(os.getenv("CALL_LOG_DIR", "logs"))
# <YYYYmmddTHHMMSS>_<call_id>[_<label slug>].jsonl
NAME = re.compile(r"^(\d{8}T\d{6}_[0-9a-f]+)(?:_.*)?\.jsonl$")


def slug(label: str) -> str:
    return re.sub(r"-+", "-", "".join(c if c.isalnum() else "-" for c in label)).strip("-")


def find_log(folder: Path, ref: str) -> Path:
    """A run by path, or by any unique part of its file name: the call id (85cc86) or time (144239)."""
    p = Path(ref)
    if p.exists():
        return p
    hits = sorted(f for f in folder.glob("*.jsonl") if ref in f.name)
    if len(hits) != 1:
        raise SystemExit(f"{'no' if not hits else len(hits)} runs in {folder}/ match {ref!r}"
                         + ("".join(f"\n  {h.name}" for h in hits) if hits else ""))
    return hits[0]


def newest_log(folder: Path) -> Path:
    logs = sorted(folder.glob("*.jsonl"))
    if not logs:
        raise SystemExit(f"no call logs in {folder}/ yet (a log is written when the session ends)")
    return logs[-1]  # names start with a timestamp, so the last one is the newest


def tag(path: Path, label: str) -> Path:
    events = read_jsonl(path)
    start = next((i for i, e in enumerate(events) if e.type == "call.start"), None)
    if start is None:
        raise SystemExit(f"{path} has no call.start event; is it a call log?")
    e = events[start]
    events[start] = Event(e.seq, e.t_ms, e.type, {**e.data, "label": label})

    m = NAME.match(path.name)
    base = m.group(1) if m else path.stem
    new_path = path.with_name(f"{base}_{slug(label)}.jsonl" if slug(label) else f"{base}.jsonl")
    tmp = new_path.with_suffix(".jsonl.tmp")
    write_jsonl(events, tmp)
    tmp.replace(new_path)
    if new_path != path:
        path.unlink()
        audio, new_audio = path.with_suffix(".ogg"), new_path.with_suffix(".ogg")
        if audio.exists():
            audio.replace(new_audio)
            _set_audio_name(new_path, new_audio.name)
        for ext in (".txt", ".stt.json", ".stt.log"):  # typed reference and saved transcripts
            old = path.with_name(path.stem + ext)
            if old.exists():
                old.replace(new_path.with_name(new_path.stem + ext))

    if dsn := os.getenv("DATABASE_URL"):
        from .db import update_label

        call_id = e.data.get("call_id", "")
        found = asyncio.run(update_label(dsn, call_id, label))
        print(f"Neon: {'updated' if found else 'call not found (was DATABASE_URL set during the run?)'}")
    return new_path


def _set_audio_name(log: Path, name: str) -> None:
    events = read_jsonl(log)
    events = [Event(e.seq, e.t_ms, e.type, {**e.data, "file": name}) if e.type == "audio.saved" else e
              for e in events]
    write_jsonl(events, log)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd")
    t = sub.add_parser("tag", help="label a run (default: the newest)")
    t.add_argument("label")
    t.add_argument("file", nargs="?", help="the run: its file, call id or time (default: the newest)")
    sub.add_parser("list", help="list runs (default)")
    a = p.parse_args(argv)

    if a.cmd == "tag":
        path = find_log(LOG_DIR, a.file) if a.file else newest_log(LOG_DIR)
        new = tag(path, a.label)
        print(f"tagged {new}")
        return 0
    return summarize_main([str(LOG_DIR)])


if __name__ == "__main__":
    from dotenv import load_dotenv

    load_dotenv()  # picks up DATABASE_URL / CALL_LOG_DIR from .env
    sys.exit(main())
