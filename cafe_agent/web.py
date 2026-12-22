"""Web server for the dashboard: LiveKit tokens, saved calls for replay, and the built React app.

    python -m cafe_agent.web            # http://localhost:8000 (build the UI first: cd web && npm run build)
    cd web && npm run dev               # while working on the UI: http://localhost:5173, /api goes to :8000

The agent worker runs separately (python -m cafe_agent.agent dev); it joins each room the browser creates.
"""
from __future__ import annotations

import json
import os
import re
import secrets
from datetime import timedelta
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .audio import audio_offset_ms
from .events import read_jsonl
from .menu import MENU_PATH

load_dotenv()

ROOT = Path(__file__).resolve().parent.parent
DIST = Path(os.getenv("WEB_DIST", ROOT / "web" / "dist"))
CALL_ID = re.compile(r"^[0-9a-f]{6,32}$")
LOG_NAME = re.compile(r"^(\d{8}T\d{6})_([0-9a-f]+)(?:_(.+))?\.jsonl$")

app = FastAPI(title="Café voice agent")


def log_dir() -> Path:
    return Path(os.getenv("CALL_LOG_DIR", "logs"))


def call_max_seconds() -> int:
    return int(os.getenv("CALL_MAX_SECONDS", "90"))


def show_saved_calls() -> bool:
    """Saved calls are listed for replay unless SHOW_SAVED_CALLS=0 (turn it off for the public demo)."""
    return os.getenv("SHOW_SAVED_CALLS", "1") != "0"


def can_delete() -> bool:
    """Recorded calls can be deleted from the page unless ALLOW_DELETE=0 (turn it off for the public demo)."""
    return show_saved_calls() and os.getenv("ALLOW_DELETE", "1") != "0"


def trash_dir() -> Path:
    return log_dir() / "deleted"


# ---------------------------------------------------------------- live calls
@app.post("/api/token")
def token() -> dict:
    from livekit import api

    url, key, secret = (os.getenv(k, "") for k in ("LIVEKIT_URL", "LIVEKIT_API_KEY", "LIVEKIT_API_SECRET"))
    if not (url and key and secret):
        raise HTTPException(503, "LIVEKIT_URL, LIVEKIT_API_KEY and LIVEKIT_API_SECRET must be set in .env")
    room = f"cafe-{secrets.token_hex(4)}"
    identity = f"guest-{secrets.token_hex(3)}"
    at = (api.AccessToken(key, secret)
          .with_identity(identity)
          .with_name("Customer")
          .with_ttl(timedelta(minutes=2))  # only needs to last until the browser joins
          .with_grants(api.VideoGrants(room_join=True, room=room, can_publish=True, can_subscribe=True,
                                       can_publish_data=False)))
    if agent_name := os.getenv("AGENT_NAME", "").strip():  # named agents only join when dispatched
        at = at.with_room_config(api.RoomConfiguration(agents=[api.RoomAgentDispatch(agent_name=agent_name)]))
    return {"url": url, "token": at.to_jwt(), "room": room, "identity": identity,
            "max_seconds": call_max_seconds()}


# ---------------------------------------------------------------- saved calls
def _logs() -> list[Path]:
    return sorted(log_dir().glob("*.jsonl"), reverse=True)  # names start with the time: newest first


def _find(call_id: str) -> Path:
    if not show_saved_calls():
        raise HTTPException(404, "saved calls are hidden")
    if not CALL_ID.match(call_id):
        raise HTTPException(400, "bad call id")
    for log in _logs():
        m = LOG_NAME.match(log.name)
        if m and m[2].startswith(call_id):
            return log
    raise HTTPException(404, "no such call")


def _summary(log: Path) -> dict | None:
    m = LOG_NAME.match(log.name)
    if not m:
        return None
    label, card, cart, reason, last_ms, first_words = "", None, None, None, 0, ""
    try:
        with open(log) as fh:
            for line in fh:
                if not line.strip():
                    continue
                e = json.loads(line)
                last_ms = e.get("t_ms", last_ms)
                d = e.get("data", {})
                if e["type"] == "call.start":
                    label = d.get("label") or ""
                elif e["type"] == "metric.update":
                    card = d.get("scorecard")
                elif e["type"] == "cart.snapshot":
                    cart = d
                elif e["type"] == "call.end":
                    reason = d.get("reason")
                elif e["type"] == "stt.final" and not first_words:
                    first_words = (d.get("text") or "").strip()
    except (OSError, ValueError, KeyError):
        return None
    t = m[1]
    return {
        "id": m[2],
        "started": f"{t[0:4]}-{t[4:6]}-{t[6:8]}T{t[9:11]}:{t[11:13]}:{t[13:15]}",
        "label": label,
        "first_words": first_words[:80] + ("…" if len(first_words) > 80 else ""),
        "seconds": round(last_ms / 1000),
        "end_reason": reason,
        "overall": card and card.get("overall"),
        "score": card and card.get("score"),
        "items": len(cart["lines"]) if cart else 0,
        "total_cents": cart["total_cents"] if cart else 0,
        "has_audio": log.with_suffix(".ogg").exists(),
    }


@app.get("/api/calls")
def calls(limit: int = 50) -> list[dict]:
    if not show_saved_calls():
        return []
    out = []
    for log in _logs():
        if (s := _summary(log)) is not None:
            out.append(s)
        if len(out) >= limit:
            break
    return out


@app.get("/api/calls/{call_id}")
def call(call_id: str) -> dict:
    log = _find(call_id)
    events = read_jsonl(log)
    has_audio = log.with_suffix(".ogg").exists()
    return {
        "summary": _summary(log),
        "events": [e.to_dict() for e in events],
        "audio_url": f"/api/calls/{call_id}/audio" if has_audio else None,
        "audio_offset_ms": audio_offset_ms(events) or 0,
    }


@app.get("/api/calls/{call_id}/audio")
def call_audio(call_id: str) -> FileResponse:
    audio = _find(call_id).with_suffix(".ogg")
    if not audio.exists():
        raise HTTPException(404, "this call has no audio")
    return FileResponse(audio, media_type="audio/ogg")


def _call_files(log: Path) -> list[Path]:
    """A call's log and everything saved beside it: audio, transcript, STT results."""
    stem = log.name[: -len(".jsonl")]
    return sorted(f for f in log.parent.iterdir() if f.is_file() and f.name.startswith(stem + "."))


def _move(files: list[Path], dest: Path) -> list[str]:
    dest.mkdir(parents=True, exist_ok=True)
    clash = [f.name for f in files if (dest / f.name).exists()]
    if clash:
        raise HTTPException(409, f"{dest} already has {', '.join(clash)}")
    for f in files:
        f.rename(dest / f.name)
    return [f.name for f in files]


@app.delete("/api/calls/{call_id}")
def delete_call(call_id: str) -> dict:
    """Move a call's files into logs/deleted/, so a mistake can be undone."""
    if not can_delete():
        raise HTTPException(403, "deleting calls is turned off (ALLOW_DELETE=0)")
    log = _find(call_id)
    return {"id": call_id, "moved": _move(_call_files(log), trash_dir())}


@app.post("/api/calls/{call_id}/restore")
def restore_call(call_id: str) -> dict:
    if not can_delete():
        raise HTTPException(403, "deleting calls is turned off (ALLOW_DELETE=0)")
    if not CALL_ID.match(call_id):
        raise HTTPException(400, "bad call id")
    trash = trash_dir()
    logs = [f for f in trash.glob("*.jsonl") if (m := LOG_NAME.match(f.name)) and m[2].startswith(call_id)] if trash.is_dir() else []
    if len(logs) != 1:
        raise HTTPException(404, "no such deleted call")
    return {"id": call_id, "moved": _move(_call_files(logs[0]), log_dir())}


@app.get("/api/config")
def config() -> dict:
    return {"show_saved_calls": show_saved_calls(), "can_delete": can_delete()}


def menu_view(raw: dict) -> dict:
    """The menu as the sidebar shows it: prices in cents, options by display name."""

    def priced(table: dict, ids=None) -> list[dict]:
        return [{"id": k, "name": v["name"], "price_cents": v["price_cents"]}
                for k, v in table.items() if ids is None or k in ids]

    items = []
    for iid, it in raw["items"].items():
        sizes = it.get("sizes")
        items.append({
            "id": iid,
            "name": it["name"],
            "category": it["category"],
            "sizes": [{"name": n, "price_cents": c} for n, c in sizes.items()] if sizes else [],
            "price_cents": it.get("price_cents"),
            "milk": bool(it.get("milk")),
            "temperatures": it.get("temperatures") or [],
            "modifiers": [raw["modifiers"][m]["name"] for m in it.get("modifiers") or []],
        })
    return {
        "currency": raw.get("currency", "USD"),
        "items": items,
        "milks": priced(raw["milks"]),
        "default_milk": raw["milks"][raw["default_milk"]]["name"],
        "modifiers": priced(raw["modifiers"]),
    }


@app.get("/api/menu")
def menu() -> dict:
    return menu_view(json.loads(MENU_PATH.read_text()))


@app.get("/api/health")
def health() -> dict:
    return {"ok": True, "ui_built": (DIST / "index.html").exists()}


# ---------------------------------------------------------------- the React app
if (DIST / "index.html").exists():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str) -> FileResponse:
        if path.startswith("api/"):
            raise HTTPException(404, "no such API route")
        f = (DIST / path).resolve()
        if path and f.is_file() and DIST.resolve() in f.parents:
            return FileResponse(f)
        return FileResponse(DIST / "index.html")


def main() -> None:
    import uvicorn

    port = int(os.getenv("PORT", "8000"))
    if not (DIST / "index.html").exists():
        print("note: the UI isn't built yet (cd web && npm install && npm run build); only /api works")
    uvicorn.run("cafe_agent.web:app", host="0.0.0.0", port=port, reload=os.getenv("RELOAD") == "1")


if __name__ == "__main__":
    main()
