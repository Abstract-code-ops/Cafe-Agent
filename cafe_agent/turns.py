"""Deciding whether a finished user turn was speech at all.

A cough, a throat clear or a lone "um" can reach speech-to-text as "Uh." or "[cough]". Replying to
that ("Sorry, could you repeat?") derails the order, so such turns are dropped before the LLM.
"Mm-hm" and "uh-huh" are kept: after "Is that okay?" they mean yes.
"""
from __future__ import annotations

import re

NOISE_WORDS = {
    "uh", "uhh", "uhm", "um", "umm", "hmm", "hm", "hmmm", "mm", "mmm", "ah", "ahh", "eh", "er", "erm",
    "ahem", "cough", "coughs", "coughing", "sneeze", "sneezes", "throat", "clearing", "clears",
    "laughter", "laughs", "noise", "inaudible", "background",
}
_TAG = re.compile(r"[\[(<][^\])>]*[\])>]")  # [cough], (coughs), <noise>
_WORD = re.compile(r"[a-z]+(?:[-'][a-z]+)*")


def is_noise_only(text: str) -> bool:
    words = _WORD.findall(_TAG.sub(" ", text.lower()))
    return all(w in NOISE_WORDS for w in words)
