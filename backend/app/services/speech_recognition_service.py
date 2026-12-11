"""SpeechRecognitionService: Faster-Whisper (CPU INT8), auto EN/HI/Hinglish, vocabulary bias & confidence."""
from __future__ import annotations

import os
import tempfile
from pathlib import Path
from typing import Any

from app.db.database import DatabaseManager


class SpeechRecognitionService:
    """CPU-optimized Faster-Whisper transcription with dynamic entertainment vocabulary."""

    BASE_VOCAB = [
        "ORBIT", "exit", "stop orbit", "cancel", "remove", "delete", "rewatch",
        "watchlist", "pending", "watched", "movie", "web series",
        "TV show", "anime", "season", "episode", "Captain Marvel", "Fast & Furious",
        "Iron Man", "Breaking Bad", "Money Heist", "Marvel", "Primer", "Inception",
        "Interstellar", "Stranger Things", "Game of Thrones", "A Knight of the Seven Kingdoms", "The Batman",
    ]

    def __init__(self, db: DatabaseManager | None = None):
        self.db = db
        self._model: Any = None

    @staticmethod
    def _safe_exists(path: Path) -> bool:
        try:
            return path.exists()
        except OSError:
            return False

    def is_ready(self) -> bool:
        stt_raw = os.getenv("CINEPHILE_STT_MODEL_PATH", "").strip()
        return bool(stt_raw and self._safe_exists(Path(stt_raw).expanduser()))

    def _get_model(self) -> Any:
        if self._model is not None:
            return self._model
        stt_raw = os.getenv("CINEPHILE_STT_MODEL_PATH", "").strip()
        stt_path = Path(stt_raw).expanduser()
        if not stt_raw or not self._safe_exists(stt_path):
            raise RuntimeError("Local Faster-Whisper model directory not found at CINEPHILE_STT_MODEL_PATH.")
        from faster_whisper import WhisperModel

        self._model = WhisperModel(str(stt_path), device="cpu", compute_type="int8", local_files_only=True)
        return self._model

    def build_vocabulary_prompt(self, limit: int = 40) -> str:
        """Build context-aware initial_prompt from library titles, actors, directors, and cinema terms."""
        terms = list(self.BASE_VOCAB)
        if self.db is not None:
            try:
                with self.db.transaction() as conn:
                    titles = self.db.fetchall(conn, "SELECT title FROM titles ORDER BY updated_at DESC LIMIT ?", (limit,))
                    people = self.db.fetchall(conn, "SELECT name FROM people LIMIT 25")
                    terms.extend(r["title"] for r in titles if r.get("title"))
                    terms.extend(p["name"] for p in people if p.get("name"))
            except Exception:
                pass
        deduped = list(dict.fromkeys(terms))
        return "Entertainment library terms: " + ", ".join(deduped[:65])

    def transcribe_audio(
        self,
        audio_input: Any,
        language: str | None = None,
    ) -> dict[str, Any]:
        """Transcribe PCM float32 array or WAV/audio bytes with confidence and language detection."""
        model = self._get_model()
        prompt = self.build_vocabulary_prompt()
        lang_arg = None if language in (None, "", "auto") else language

        tmp_path: Path | None = None
        target = audio_input
        if isinstance(audio_input, (bytes, bytearray)):
            with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
                tmp.write(audio_input)
                tmp_path = Path(tmp.name)
            target = str(tmp_path)

        try:
            segments, info = model.transcribe(
                target,
                language=lang_arg,
                beam_size=4,
                condition_on_previous_text=False,
                vad_filter=True,
                vad_parameters={"min_silence_duration_ms": 400},
                initial_prompt=prompt,
            )
            seg_list = list(segments)
            transcript = " ".join(s.text.strip() for s in seg_list).strip()
            avg_logprob = (
                sum(float(getattr(s, "avg_logprob", -0.3)) for s in seg_list) / len(seg_list)
                if seg_list
                else -2.0
            )
            no_speech = (
                sum(float(getattr(s, "no_speech_prob", 0.0)) for s in seg_list) / len(seg_list)
                if seg_list
                else 1.0
            )
            # Map logprob [-1.5..0.0] into [0..1] confidence
            confidence = round(max(0.0, min(1.0, (1.0 + avg_logprob / 1.5) * (1.0 - no_speech * 0.5))), 3)
            return {
                "transcript": transcript,
                "language": getattr(info, "language", "en") or "en",
                "confidence": confidence,
                "low_confidence": confidence < 0.45 or not transcript,
            }
        finally:
            if tmp_path is not None:
                try:
                    tmp_path.unlink(missing_ok=True)
                except Exception:
                    pass
