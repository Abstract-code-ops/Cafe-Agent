"""The speech-to-text setup, shared by the live agent and the offline replay so both hear the same way.

STT_MODEL picks the model:
  deepgram/nova-3 (default)   Deepgram directly, with DEEPGRAM_API_KEY
  anything else               through LiveKit Inference with your LiveKit keys (no extra account),
                              e.g. deepgram/flux-general-en, assemblyai/universal-3-5-pro,
                              speechmatics/enhanced, cartesia/ink-2
Compare them on a saved call with: python -m cafe_agent.stt_replay --model <name>
"""
from __future__ import annotations

import os

from .menu import Catalog

DEFAULT_MODEL = "deepgram/nova-3"


def default_model() -> str:
    return os.environ.get("STT_MODEL", "").strip() or DEFAULT_MODEL


def default_endpointing_ms() -> int:
    # Silence Deepgram waits for before finalising a phrase. Its 25 ms default chops
    # "with a | little muffin" into fragments, each transcribed with too little context.
    return int(os.environ.get("STT_ENDPOINTING_MS", "300"))


def make_stt(catalog: Catalog, *, model: str | None = None, endpointing_ms: int | None = None,
             keyterms: bool = True, http_session=None):
    model = model or default_model()
    terms = catalog.keyterms() if keyterms else []
    common = {"http_session": http_session} if http_session is not None else {}

    if model == DEFAULT_MODEL and os.getenv("DEEPGRAM_API_KEY"):
        from livekit.plugins import deepgram

        return deepgram.STT(
            model="nova-3", filler_words=True,
            endpointing_ms=default_endpointing_ms() if endpointing_ms is None else endpointing_ms,
            **({"keyterm": terms} if terms else {}), **common,
        )

    from livekit.agents import inference

    extra = {}
    if terms:
        try:
            from livekit.agents.inference.stt import _keyterms_extra_for_model

            extra = _keyterms_extra_for_model(model, session_keyterms=terms) or {}
        except Exception:  # older/newer SDK without the helper: run without keyterms
            extra = {}
    if model.startswith("deepgram/nova"):
        extra["endpointing"] = default_endpointing_ms() if endpointing_ms is None else endpointing_ms
    return inference.STT(model, language="en", **({"extra_kwargs": extra} if extra else {}), **common)
