"""The speech-to-text setup, shared by the live agent and the offline replay so both hear the same way."""
from __future__ import annotations

import os

from .menu import Catalog


def default_endpointing_ms() -> int:
    # Silence Deepgram waits for before finalising a phrase. Its 25 ms default chops
    # "with a | little muffin" into fragments, each transcribed with too little context.
    return int(os.environ.get("STT_ENDPOINTING_MS", "300"))


def make_stt(catalog: Catalog, *, endpointing_ms: int | None = None, keyterms: bool = True,
             http_session=None):
    from livekit.plugins import deepgram

    kwargs = {}
    if keyterms:
        kwargs["keyterm"] = catalog.keyterms()
    if http_session is not None:
        kwargs["http_session"] = http_session
    return deepgram.STT(
        model="nova-3", filler_words=True,
        endpointing_ms=default_endpointing_ms() if endpointing_ms is None else endpointing_ms,
        **kwargs,
    )
