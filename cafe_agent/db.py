"""Neon Postgres persistence for finished calls. Optional: skipped when DATABASE_URL is unset."""
from __future__ import annotations

import json
import logging
from datetime import datetime

from .events import Event

log = logging.getLogger("cafe_agent.db")

SCHEMA = """
create table if not exists calls (
    id            text primary key,
    room          text not null,
    started_at    timestamptz not null,
    ended_at      timestamptz not null,
    end_reason    text,
    final_cart    jsonb,
    scorecard     jsonb,
    overall       text,
    score         real
);
create table if not exists call_events (
    call_id  text not null references calls(id) on delete cascade,
    seq      integer not null,
    t_ms     integer not null,
    type     text not null,
    data     jsonb not null,
    primary key (call_id, seq)
);
create index if not exists call_events_type on call_events (call_id, type);
"""


async def persist_call(dsn: str, *, call_id: str, room: str, started_at: datetime, ended_at: datetime,
                       events: list[Event], scorecard: dict) -> None:
    import asyncpg  # imported lazily so tests and replay don't need it

    end = next((e for e in reversed(events) if e.type == "call.end"), None)
    cart = next((e.data for e in reversed(events) if e.type == "cart.snapshot"), None)
    conn = await asyncpg.connect(dsn)
    try:
        await conn.execute(SCHEMA)
        async with conn.transaction():
            await conn.execute(
                """insert into calls (id, room, started_at, ended_at, end_reason, final_cart, scorecard, overall, score)
                   values ($1,$2,$3,$4,$5,$6::jsonb,$7::jsonb,$8,$9)
                   on conflict (id) do nothing""",
                call_id, room, started_at, ended_at, end.data.get("reason") if end else None,
                json.dumps(cart), json.dumps(scorecard), scorecard.get("overall"), scorecard.get("score"),
            )
            await conn.executemany(
                "insert into call_events (call_id, seq, t_ms, type, data) values ($1,$2,$3,$4,$5::jsonb) "
                "on conflict do nothing",
                [(call_id, e.seq, e.t_ms, e.type, json.dumps(e.data)) for e in events],
            )
    finally:
        await conn.close()
    log.info("persisted call %s (%d events)", call_id, len(events))
