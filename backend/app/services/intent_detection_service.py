"""IntentDetectionService: English, Hindi, and Hinglish classification for Yes/No, Confirm, Exit, Abort, Reset, Sleep."""
from __future__ import annotations

import re


class IntentDetectionService:
    """Deterministic, high-precision intent classifier for conversational control and Yes/No responses."""

    POSITIVE_PATTERNS = (
        r"^(?:yes|yeah|yep|yup|sure|ok|okay|do it|confirm|proceed|affirmative|absolutely|definitely)\b",
        r"^(?:haan|haanji|hanji|ha|ji|bilkul|karo|kar do|theek hai|sahi hai)\b",
        r"\b(?:i have|already watched|watched it|dekh chuka hoon|dekh chuki hoon|dekhi hai|dekha hai|dekh liya)\b",
    )

    NEGATIVE_PATTERNS = (
        r"^(?:no|nope|nah|not really|negative)\b",
        r"^(?:nahi|na|nahin|mat karo|rehndo|rehne do)\b",
        r"\b(?:not yet|i haven'?t|haven'?t watched|nahi dekhi|nahi dekha|abhi nahi dekha|abhi nahi)\b",
    )

    EXIT_PATTERNS = (
        r"^(?:exit|quit|leave)(?:\s+(?:orbit|voice\s+assistant|assistant|now|please))?$",
        r"^(?:stop\s+orbit|stop\s+everything|cancel\s+everything|close\s+(?:voice\s+)?assistant|close\s+orbit|end\s+conversation|end\s+session|turn\s+off\s+orbit|shut\s+down\s+orbit)$",
        r"^(?:stop)$",
        r"^(?:bas|band\s+karo|bas\s+band\s+karo)$",
    )

    STOP_LISTENING_PATTERNS = (
        r"^(?:stop\s+listening|pause\s+listening|mute\s+mic|pause\s+mic|mute\s+microphone)$",
    )

    ABORT_PATTERNS = (
        r"^(?:abort|cancel|never\s*mind|nevermind|back\s+out|cancel\s+(?:that|this|command|operation)|cancel\s+karo|roko)$",
    )

    FORGET_PATTERNS = (
        r"\b(?:forget this conversation|forget conversation|clear conversation|clear context|bhool jao)\b",
    )

    FRESH_PATTERNS = (
        r"\b(?:start fresh|new conversation|fresh conversation|nayi conversation shuru karo|nayi chat)\b",
    )

    @classmethod
    def classify_yes_no(cls, text: str) -> str | None:
        low = text.strip().lower()
        for pat in cls.POSITIVE_PATTERNS:
            if re.search(pat, low):
                return "yes"
        for pat in cls.NEGATIVE_PATTERNS:
            if re.search(pat, low):
                return "no"
        return None

    @classmethod
    def classify_control_command(cls, text: str) -> str | None:
        low = re.sub(r"^(?:yo\s+orbit|hey\s+orbit|hi\s+orbit|hello\s+orbit|orbit)[,:\s]+", "", text.strip().lower()).strip(" .!?")
        for pat in cls.STOP_LISTENING_PATTERNS:
            if re.search(pat, low):
                return "stop_listening"
        for pat in cls.FORGET_PATTERNS:
            if re.search(pat, low):
                return "forget_conversation"
        for pat in cls.FRESH_PATTERNS:
            if re.search(pat, low):
                return "start_fresh"
        for pat in cls.EXIT_PATTERNS:
            if re.search(pat, low):
                return "exit"
        for pat in cls.ABORT_PATTERNS:
            if re.search(pat, low):
                return "abort"
        return None
