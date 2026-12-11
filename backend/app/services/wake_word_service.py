"""WakeWordService: Local wake-word detection, sleep mode, and wake-up mode for ORBIT."""
from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any


class WakeWordService:
    """Handles lightweight local wake-word detection and ORBIT sleep/wake state."""

    WAKE_PHRASES = (
        "yo orbit, wake up",
        "yo orbit wake up",
        "orbit, wake up",
        "orbit wake up",
        "hey orbit, wake up",
        "hey orbit wake up",
        "yo orbit",
        "hey orbit",
        "wake up orbit",
        "orbit",
    )
    WAKE_STT_VARIANTS_RE = re.compile(
        r"\b(?:(?:hey|yo|hi|ok|okay)\s+)?(?:orbit|or\s*bit|orvit|arbrit|morbid)\b",
        re.I,
    )
    SLEEP_PHRASES = (
        "orbit, sleep",
        "orbit sleep",
        "go to sleep",
        "sleep orbit",
    )

    def __init__(self, sensitivity: float = 0.35):
        self.sensitivity = sensitivity
        self.sleeping = False
        self._detector: Any = None
        self._model_path: str = os.getenv("CINEPHILE_WAKE_MODEL_PATH", "").strip()

    @staticmethod
    def _safe_exists(path: Path) -> bool:
        try:
            return path.exists()
        except OSError:
            return False

    def is_model_available(self) -> bool:
        self._model_path = os.getenv("CINEPHILE_WAKE_MODEL_PATH", "").strip()
        return bool(self._model_path and self._safe_exists(Path(self._model_path).expanduser()))

    def load_detector(self) -> bool:
        if self._detector is not None:
            return True
        if not self.is_model_available():
            return False
        try:
            from openwakeword.model import Model

            self._detector = Model(
                wakeword_models=[str(Path(self._model_path).expanduser())],
                inference_framework="onnx",
            )
            return True
        except Exception:
            self._detector = None
            return False

    def detect_frame(self, pcm_frame: Any, sensitivity: float | None = None) -> dict[str, Any]:
        """Score a 16kHz int16 audio frame for wake-word activation."""
        thresh = sensitivity if sensitivity is not None else self.sensitivity
        if self._detector is None and not self.load_detector():
            return {"detected": False, "score": 0.0, "model_loaded": False}
        scores = self._detector.predict(pcm_frame)
        best = max((float(v) for v in scores.values()), default=0.0) if scores else 0.0
        return {"detected": best >= thresh, "score": best, "model_loaded": True}

    @classmethod
    def matches_wake_phrase(cls, text: str) -> bool:
        norm = re.sub(r"[^a-z0-9\s]", "", text.lower()).strip()
        if not norm:
            return False
        if cls.WAKE_STT_VARIANTS_RE.search(norm):
            return True
        return any(re.sub(r"[^a-z0-9\s]", "", p) in norm for p in cls.WAKE_PHRASES)

    @classmethod
    def extract_after_wake(cls, text: str) -> str:
        m = cls.WAKE_STT_VARIANTS_RE.search(text or "")
        if not m:
            return ""
        return (text[m.end() :] or "").lstrip(" ,:;.!?").strip()

    @classmethod
    def matches_sleep_phrase(cls, text: str) -> bool:
        norm = re.sub(r"[^a-z0-9\s]", "", text.lower()).strip()
        return any(re.sub(r"[^a-z0-9\s]", "", p) == norm or re.sub(r"[^a-z0-9\s]", "", p) in norm for p in cls.SLEEP_PHRASES)

    def enter_sleep(self) -> None:
        self.sleeping = True

    def wake_up(self) -> None:
        self.sleeping = False
