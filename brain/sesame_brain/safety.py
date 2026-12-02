"""A last safety net on everything Sesame says, sings or jokes about.

The system prompt is the main protection; this catches the rare slip of a
small model. If a reply contains a word from these lists, the whole reply is
replaced with a harmless one. Add words your family doesn't like to
EXTRA_WORDS.
"""

from __future__ import annotations

import random
import re

# Swearing, insults, and topics not for young children. Matched as whole words
# (and simple plurals), so "class", "warm" or "killer whale" are fine. Words that
# are harmless in children's stories ("ugly duckling", "shooting star") are left out.
BLOCKED_WORDS = [
    # swearing
    "fuck", "fucking", "shit", "bitch", "bastard", "asshole", "arse", "arsehole", "dick", "piss",
    "crap", "damn", "bloody", "wtf", "cunt", "slut", "whore",
    # insults
    "stupid", "idiot", "dumb", "moron", "loser", "shut up", "hate you", "fatso",
    # grown-up topics
    "sex", "sexy", "naked", "porn", "drugs", "cocaine", "beer", "wine", "vodka",
    "alcohol", "drunk", "cigarette", "cigarettes", "vape", "gambling", "casino",
    # violence and scary things
    "kill", "killed", "killing", "murder", "suicide", "blood", "gun", "guns",
    "stab", "stabbed", "bomb", "weapon", "weapons", "terrorist", "war", "corpse",
]
EXTRA_WORDS: list[str] = []

FALLBACKS = [
    "Oops, my circuits got tangled! Want to hear a joke instead?",
    "Beep boop, let's talk about something else! Do you want to see me dance?",
    "Hmm, my robot brain says let's change the subject. What's your favourite animal?",
]

_pattern = None


def _compiled():
    global _pattern
    words = sorted(set(w.lower() for w in BLOCKED_WORDS + EXTRA_WORDS), key=len, reverse=True)
    if _pattern is None or _pattern[0] != words:
        alternation = "|".join(re.escape(w).replace(r"\ ", r"\s+") for w in words)
        _pattern = (words, re.compile(rf"\b(?:{alternation})(?:s|es)?\b", re.IGNORECASE))
    return _pattern[1]


def unsafe_words(text: str) -> list[str]:
    return [m.group(0) for m in _compiled().finditer(text or "")]


def is_kid_safe(*texts: str) -> bool:
    return not any(unsafe_words(t) for t in texts)


def fallback(rng=random) -> str:
    return rng.choice(FALLBACKS)
