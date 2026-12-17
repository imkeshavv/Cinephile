"""ORBIT VoiceAssistant: Wake/Sleep lifecycle, AudioService, WakeWordService, SpeechRecognitionService & Piper TTS."""
from __future__ import annotations

import importlib.util
import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from collections import deque
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field, validator

from app.services.audio_service import AudioService
from app.services.command_router_service import CommandRouterService
from app.services.speech_recognition_service import SpeechRecognitionService
from app.services.wake_word_service import WakeWordService

logger = logging.getLogger("orbit.voice")


class VoiceState(str, Enum):
    INITIALIZING = "INITIALIZING"
    IDLE_LISTENING = "IDLE_LISTENING"
    WAKE_WORD_DETECTED = "WAKE_WORD_DETECTED"
    COMMAND_LISTENING = "COMMAND_LISTENING"
    PROCESSING = "PROCESSING"
    EXECUTING = "EXECUTING"
    SPEAKING = "SPEAKING"
    AWAITING_CONFIRMATION = "AWAITING_CONFIRMATION"
    SLEEPING = "SLEEPING"
    PAUSED = "PAUSED"
    ERROR = "ERROR"


class VoiceConfig(BaseModel):
    wake_phrase: str = Field(default_factory=lambda: os.getenv("CINEPHILE_WAKE_PHRASE", "Yo ORBIT"))
    speech_processing: str = "local"
    command_timeout_seconds: int = Field(8, ge=2, le=30)
    language: str = "auto"  # auto-detect English, Hindi, Hinglish via Faster-Whisper
    voice: str = "en_US-lessac-medium"
    speaking_speed: float = Field(1.0, ge=0.5, le=2.0)
    microphone_device: int | None = None
    sensitivity: float = Field(0.5, ge=0.05, le=0.99)

    @validator("speech_processing")
    def local_only(cls, value: str) -> str:
        if value != "local":
            raise ValueError("Voice audio processing must remain local")
        return value


class VoiceCommand(BaseModel):
    name: str
    parameters: dict[str, Any] = Field(default_factory=dict)


class VoiceEvent(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    kind: str
    payload: dict[str, Any] = Field(default_factory=dict)
    created_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class CommandRegistry:
    """Allowlisted UI command planner. Handlers execute in the React application."""

    ROUTES = {
        "dashboard": "/",
        "home": "/",
        "movies": "/movies",
        "movie": "/movies",
        "tv": "/tv",
        "tv shows": "/tv",
        "shows": "/tv",
        "web series": "/series",
        "series": "/tv",
        "seasons": "/seasons",
        "anime": "/anime",
        "watchlist": "/watchlist",
        "pending": "/pending",
        "history": "/history",
        "rewatch": "/history",
        "rewatch history": "/history",
        "recommendations": "/recommendations",
        "cinema dna": "/dna",
        "dna": "/dna",
        "analytics": "/statistics",
        "statistics": "/statistics",
        "stats": "/statistics",
        "reports": "/reports",
        "settings": "/settings",
        "orbit": "/agent",
        "agent": "/agent",
    }

    def parse(self, text: str) -> VoiceCommand | None:
        value = text.strip()
        phrases = {
            "Yo ORBIT",
            "Hey ORBIT",
            "ORBIT",
            "Hey Orbit",
            "Hey Cinephile",
            os.getenv("CINEPHILE_WAKE_PHRASE", "Yo ORBIT"),
        }
        for phrase in sorted(phrases, key=len, reverse=True):
            value = re.sub(rf"\b{re.escape(phrase)}\b[, ]*", "", value, flags=re.I)
        value = value.strip(" .!?")
        low = value.lower()

        if low in ("sleep", "go to sleep", "standby"):
            return VoiceCommand(name="sleep_orbit")
        if low in ("wake up", "wake", "activate"):
            return VoiceCommand(name="wake_orbit")
        if low in ("stop listening", "pause listening", "pause"):
            return VoiceCommand(name="pause_listening")
        if low in ("resume listening", "start listening", "listen"):
            return VoiceCommand(name="resume_listening")
        if low in ("go back", "back"):
            return VoiceCommand(name="navigate_back")
        if low in ("go forward", "forward"):
            return VoiceCommand(name="navigate_forward")
        if low in ("scroll down", "scroll up", "scroll to top", "scroll to bottom"):
            return VoiceCommand(name="scroll", parameters={"direction": low.removeprefix("scroll ")})
        for prefix in ("open ", "show me ", "show ", "go to ", "navigate to "):
            if low.startswith(prefix):
                destination = re.sub(r"^(?:my|the)\s+", "", low[len(prefix) :].strip())
                if destination in self.ROUTES:
                    return VoiceCommand(name="navigate", parameters={"path": self.ROUTES[destination]})
        if low.startswith(("find ", "search for ", "search ")):
            query = re.sub(r"^(find|search for|search)\s+", "", value, flags=re.I).strip()
            if query:
                return VoiceCommand(name="search", parameters={"query": query})
        genre_match = re.search(r"(?:show only|filter(?: movies)? by)\s+(.+?)(?:\s+movies)?$", low)
        if genre_match:
            genre = (
                genre_match.group(1)
                .strip()
                .replace("sci-fi", "science fiction")
                .replace("science-fiction", "science fiction")
            )
            if genre:
                return VoiceCommand(name="filter_genre", parameters={"genre": genre})
        if low in ("clear filters", "clear search"):
            return VoiceCommand(name="clear_search")
        return None

    def validate(self, command: VoiceCommand) -> VoiceCommand:
        allowed = {
            "sleep_orbit",
            "wake_orbit",
            "pause_listening",
            "resume_listening",
            "navigate_back",
            "navigate_forward",
            "scroll",
            "navigate",
            "search",
            "filter_genre",
            "clear_search",
        }
        if command.name not in allowed:
            raise ValueError("Unsupported voice command")
        if command.name == "navigate" and command.parameters.get("path") not in set(self.ROUTES.values()):
            raise ValueError("Unsupported application route")
        if command.name == "scroll" and command.parameters.get("direction") not in {"up", "down", "to top", "to bottom"}:
            raise ValueError("Unsupported scroll direction")
        if command.name == "search" and not str(command.parameters.get("query", "")).strip():
            raise ValueError("Search text is required")
        if command.name == "filter_genre" and not str(command.parameters.get("genre", "")).strip():
            raise ValueError("Genre is required")
        return command


class VoiceAssistant:
    """ORBIT voice lifecycle, local Faster-Whisper transcription, Piper TTS, and wake/sleep state."""

    OPTIONAL_MODULES = {
        "sounddevice": "sounddevice",
        "wave file support": "soundfile",
        "wake word": "openwakeword",
        "speech recognition": "faster_whisper",
        "speech synthesis": "piper",
    }

    def __init__(
        self,
        audio_service: AudioService | None = None,
        wake_word_service: WakeWordService | None = None,
        speech_service: SpeechRecognitionService | None = None,
    ):
        self.config = VoiceConfig()
        self.audio = audio_service or AudioService()
        self.wake_word = wake_word_service or WakeWordService(sensitivity=self.config.sensitivity)
        self.speech = speech_service or SpeechRecognitionService()
        self.state = VoiceState.PAUSED
        self.error: str | None = None
        self.events: deque[VoiceEvent] = deque(maxlen=200)
        self.lock = threading.RLock()
        self.registry = CommandRegistry()
        self.seen_commands: dict[str, float] = {}
        self._stop_event = threading.Event()
        self._tts_stop_event = threading.Event()
        self._session_epoch = 0
        self._worker: threading.Thread | None = None
        self.agent_handler: Any = None
        self.active_conversation_id: int | None = None

    @staticmethod
    def _safe_exists(path: Path) -> bool:
        try:
            return path.exists()
        except OSError:
            return False

    def status(self) -> dict[str, Any]:
        missing = [label for label, module in self.OPTIONAL_MODULES.items() if importlib.util.find_spec(module) is None]
        tts_path = Path(os.getenv("CINEPHILE_TTS_MODEL_PATH", "")).expanduser()
        onnx_wake_ok = self.wake_word.is_model_available()
        stt_ok = self.speech.is_ready()
        wake_ok = onnx_wake_ok or stt_ok
        tts_ok = str(tts_path) != "." and self._safe_exists(tts_path) and self._safe_exists(Path(str(tts_path) + ".json"))

        if not stt_ok or not tts_ok:
            missing.append("local model files")

        mic_info = self.audio.check_microphone(self.config.microphone_device)
        hardware_listening = (
            self.audio.is_listening()
            and mic_info["available"]
            and wake_ok
            and self.state in (VoiceState.IDLE_LISTENING, VoiceState.WAKE_WORD_DETECTED, VoiceState.COMMAND_LISTENING, VoiceState.SLEEPING)
        )

        return {
            "name": "ORBIT",
            "state": self.state.value,
            "sleeping": self.state == VoiceState.SLEEPING,
            "wake_phrase": self.config.wake_phrase,
            "wake_word_mode": "onnx" if onnx_wake_ok else ("local_stt_vad" if stt_ok else "browser_fallback"),
            "processing": "local",
            "automatic_start": True,
            "hardware_listening": hardware_listening,
            "manual_fallback_active": not hardware_listening,
            "microphone_available": mic_info["available"],
            "microphone_name": mic_info["device_name"],
            "microphone_error": mic_info["error"],
            "wake_word_ready": wake_ok,
            "engine_ready": hardware_listening,
            "stt_ready": stt_ok and importlib.util.find_spec("faster_whisper") is not None,
            "tts_ready": tts_ok and importlib.util.find_spec("piper") is not None,
            "missing_components": missing,
            "error": self.error or mic_info["error"],
            "config": self.config.dict(),
        }

    def activate(self) -> dict[str, Any]:
        """Called when Boss opens the application: initialize microphone & wake-word if available, and greet."""
        with self.lock:
            self.wake_word.wake_up()
            greeting = "Yo Boss! ORBIT is online. All systems ready."
            self.enqueue(VoiceEvent(kind="assistant_response", payload={"text": greeting}))
            return self.start()

    def sleep(self) -> dict[str, Any]:
        """Enter lightweight sleep mode: stop command processing & speech output, keep wake-word listening."""
        with self.lock:
            self.wake_word.enter_sleep()
            self.state = VoiceState.SLEEPING
            self.error = None
            self.enqueue(
                VoiceEvent(
                    kind="assistant_response",
                    payload={"text": "Standing by, Boss. Say 'Yo ORBIT, wake up' whenever you need me."},
                )
            )
            return self.status()

    def wake(self) -> dict[str, Any]:
        """Wake ORBIT from sleep mode."""
        with self.lock:
            self.wake_word.wake_up()
            self.state = VoiceState.IDLE_LISTENING
            self.error = None
            self.enqueue(
                VoiceEvent(
                    kind="assistant_response",
                    payload={"text": "Welcome back, Boss. ORBIT is online."},
                )
            )
            return self.status()

    def start(self) -> dict[str, Any]:
        with self.lock:
            logger.info("[ORBIT:WAKE] WAKE_ENGINE_INITIALIZING")
            mic_info = self.audio.check_microphone(self.config.microphone_device)
            onnx_wake_ok = self.wake_word.is_model_available()
            stt_ok = self.speech.is_ready()
            wake_ok = onnx_wake_ok or stt_ok

            if not mic_info["available"] or not wake_ok or not stt_ok:
                logger.warning("[ORBIT:WAKE] WAKE_ENGINE_FAILED mic=%s wake_ok=%s stt_ok=%s", mic_info["available"], wake_ok, stt_ok)
                self.state = VoiceState.PAUSED if not mic_info["available"] else VoiceState.IDLE_LISTENING
                self.error = mic_info["error"] or (
                    "Wake-word or STT model not configured; manual/browser voice fallback active."
                )
                return self.status()

            if self._worker is not None and self._worker.is_alive():
                return self.status()

            if not self.audio.acquire_listener():
                return self.status()

            self.error = None
            self.state = VoiceState.INITIALIZING
            self._stop_event.clear()
            self._tts_stop_event.clear()
            self._worker = threading.Thread(target=self._audio_loop, name="orbit-local-voice", daemon=True)
            self._worker.start()
            return self.status()

    def pause(self) -> dict[str, Any]:
        self._stop_event.set()
        self._tts_stop_event.set()
        self.audio.release_listener()
        with self.lock:
            self.state = VoiceState.PAUSED
            self.error = None
        return self.status()

    def exit_assistant(self) -> dict[str, Any]:
        """Global high-priority Exit: stop listening, stop TTS, release mic, clear session/context, enter inactive state."""
        self._stop_event.set()
        self._tts_stop_event.set()
        self.wake_word.wake_up()
        self.audio.release_listener()
        with self.lock:
            self._session_epoch += 1
            self.active_conversation_id = None
            self.seen_commands.clear()
            self.state = VoiceState.PAUSED
            self.error = None
            self.enqueue(
                VoiceEvent(
                    kind="assistant_exit",
                    payload={
                        "state": "INACTIVE",
                        "stop_tts": True,
                        "stop_listening": True,
                        "close_ws": True,
                        "reset_conversation": True,
                        "return_to": "/",
                    },
                )
            )
        st = self.status()
        st["exited"] = True
        return st

    def resume(self) -> dict[str, Any]:
        return self.start()

    def configure(self, values: dict[str, Any]) -> dict[str, Any]:
        with self.lock:
            self.config = VoiceConfig(**{**self.config.dict(), **values})
            self.wake_word.sensitivity = self.config.sensitivity
        return self.status()

    def transcribe_audio_bytes(self, audio_bytes: bytes) -> dict[str, Any]:
        """Transcribe uploaded WAV/audio bytes locally using Faster-Whisper (CPU INT8) with auto language detection."""
        res = self.speech.transcribe_audio(audio_bytes, language=self.config.language)
        return res

    def synthesize_tts_bytes(self, text: str) -> bytes:
        """Synthesize local WAV speech using Piper TTS."""
        tts_path = Path(os.getenv("CINEPHILE_TTS_MODEL_PATH", "")).expanduser()
        if not self._safe_exists(tts_path):
            raise RuntimeError("Local Piper TTS model not found at CINEPHILE_TTS_MODEL_PATH.")
        piper = shutil.which("piper") or str(Path(sys.executable).with_name("piper.exe"))
        if not Path(piper).is_file():
            piper = shutil.which("piper-tts") or str(Path(sys.executable).with_name("piper-tts.exe"))
        if not piper or not Path(piper).is_file():
            raise RuntimeError("Piper executable not found.")
        with tempfile.TemporaryDirectory(prefix="orbit-tts-") as temp_dir:
            output = Path(temp_dir) / "orbit_reply.wav"
            subprocess.run(
                [piper, "--model", str(tts_path), "--output_file", str(output), "--length_scale", str(1.0 / self.config.speaking_speed)],
                input=text,
                text=True,
                capture_output=True,
                timeout=30,
                check=True,
            )
            return output.read_bytes()

    def _audio_loop(self) -> None:
        """Capture audio and run WakeWordService (ONNX or local energy-gated STT), SpeechRecognitionService, and Piper TTS."""
        try:
            import numpy as np
            import sounddevice as sd
            import soundfile as sf

            tts_path = Path(os.getenv("CINEPHILE_TTS_MODEL_PATH", "")).expanduser()
            piper = shutil.which("piper") or str(Path(sys.executable).with_name("piper.exe"))
            if not Path(piper).is_file():
                piper = shutil.which("piper-tts") or str(Path(sys.executable).with_name("piper-tts.exe"))
            has_piper = bool(piper and Path(piper).is_file() and self._safe_exists(tts_path))

            use_onnx = self.wake_word.is_model_available() and self.wake_word.load_detector()
            frame_seconds = 0.48 if use_onnx else 1.1
            logger.info("[ORBIT:WAKE] WAKE_ENGINE_READY mode=%s", "onnx" if use_onnx else "local_stt_vad")
            logger.info("[ORBIT:WAKE] MICROPHONE_STARTED device=%s", self.config.microphone_device)

            with self.lock:
                self.state = VoiceState.SLEEPING if self.wake_word.sleeping else VoiceState.IDLE_LISTENING
                self.error = None

            consecutive_errors = 0
            logged_stream = False
            while not self._stop_event.is_set():
                try:
                    frame = self.audio.capture_seconds(frame_seconds, self.config.microphone_device)
                    consecutive_errors = 0
                    if not logged_stream:
                        logger.info("[ORBIT:WAKE] AUDIO_STREAM_RECEIVED samples=%d", len(frame))
                        logged_stream = True
                except Exception as mic_exc:
                    consecutive_errors += 1
                    if consecutive_errors >= 3:
                        raise RuntimeError(f"Microphone interrupted: {mic_exc}") from mic_exc
                    time.sleep(0.5)
                    continue

                if self._stop_event.is_set():
                    break

                inline_command = ""
                if use_onnx:
                    wake_res = self.wake_word.detect_frame(frame, sensitivity=self.config.sensitivity)
                    if not wake_res["detected"]:
                        continue
                    logger.info("[ORBIT:WAKE] WAKE_PHRASE_DETECTED WAKE_CONFIDENCE=%.3f", wake_res.get("score", 1.0))
                else:
                    audio_f32 = frame.astype(np.float32) / 32768.0
                    rms = float(np.sqrt(np.mean(audio_f32 ** 2))) if len(audio_f32) else 0.0
                    if rms < 0.012:
                        continue
                    stt_wake = self.speech.transcribe_audio(audio_f32, language="en")
                    wake_txt = (stt_wake.get("transcript") or "").strip()
                    if not wake_txt or not WakeWordService.matches_wake_phrase(wake_txt):
                        continue
                    logger.info("[ORBIT:WAKE] WAKE_PHRASE_DETECTED WAKE_CONFIDENCE=%.3f", stt_wake.get("confidence", 0.8))
                    inline_command = WakeWordService.extract_after_wake(wake_txt)

                logger.info("[ORBIT:WAKE] ORBIT_ACTIVATED")
                if self.wake_word.sleeping:
                    self.wake_word.wake_up()
                    with self.lock:
                        self.state = VoiceState.IDLE_LISTENING
                    wake_msg = "Yo Boss! Systems online. What are we doing today?"
                    self.enqueue(VoiceEvent(kind="assistant_response", payload={"text": wake_msg}))
                    if has_piper:
                        self._speak(wake_msg, piper, tts_path, sd, sf)
                    if not inline_command:
                        continue

                with self.lock:
                    self.state = VoiceState.WAKE_WORD_DETECTED

                if inline_command:
                    transcript = inline_command
                else:
                    self.enqueue(VoiceEvent(kind="assistant_response", payload={"text": "Yes, Boss?"}))
                    if has_piper:
                        self._speak("Yes, Boss?", piper, tts_path, sd, sf)
                    if self._stop_event.is_set():
                        break

                    with self.lock:
                        self.state = VoiceState.COMMAND_LISTENING
                    logger.info("[ORBIT:WAKE] STT_STARTED")
                    cmd_pcm = self.audio.capture_seconds(self.config.command_timeout_seconds, self.config.microphone_device)
                    if self._stop_event.is_set():
                        break

                    with self.lock:
                        self.state = VoiceState.PROCESSING
                    audio_f32 = cmd_pcm.astype(np.float32) / 32768.0
                    stt_res = self.speech.transcribe_audio(audio_f32, language=self.config.language)
                    transcript = stt_res.get("transcript", "")
                    logger.info("[ORBIT:WAKE] STT_COMPLETED")
                    if not transcript:
                        msg = "I didn't catch that, Boss."
                        self.enqueue(VoiceEvent(kind="assistant_response", payload={"text": msg}))
                        if has_piper:
                            self._speak(msg, piper, tts_path, sd, sf)
                        with self.lock:
                            self.state = VoiceState.IDLE_LISTENING
                        continue

                self.enqueue(VoiceEvent(kind="transcription", payload={"text": transcript}))
                with self.lock:
                    self.state = VoiceState.EXECUTING
                result = self.process_text(transcript)
                reply = result.get("reply", "Done, Boss.")
                self.enqueue(
                    VoiceEvent(
                        kind="assistant_response",
                        payload={
                            "text": reply,
                            "requires_confirmation": result.get("requires_confirmation", False),
                            "confirmation_token": result.get("confirmation_token"),
                        },
                    )
                )
                if has_piper and not self.wake_word.sleeping and not result.get("exited"):
                    self._speak(reply, piper, tts_path, sd, sf)
                if self.state not in (VoiceState.PAUSED, VoiceState.SLEEPING, VoiceState.ERROR):
                    with self.lock:
                        self.state = VoiceState.IDLE_LISTENING
                logger.info("[ORBIT:WAKE] WAKE_LISTENER_RESTARTED")
        except Exception as exc:
            logger.error("[ORBIT:WAKE] WAKE_ENGINE_FAILED: %s", exc)
            with self.lock:
                if not self._stop_event.is_set():
                    self.state = VoiceState.ERROR
                    self.error = f"Local voice engine stopped: {exc}"
        finally:
            logger.info("[ORBIT:WAKE] MICROPHONE_STOPPED")
            self.audio.release_listener()

    def shutdown(self) -> None:
        self._stop_event.set()
        self.audio.release_listener()
        with self.lock:
            self.state = VoiceState.PAUSED

    def _speak(self, text: str, piper: str, model_path: Path, sd: Any, sf: Any) -> None:
        if self._tts_stop_event.is_set() or self._stop_event.is_set():
            try:
                sd.stop()
            except Exception:
                pass
            return
        self._tts_stop_event.clear()
        logger.info("[ORBIT:WAKE] TTS_STARTED")
        with self.lock:
            self.state = VoiceState.SPEAKING
        with tempfile.TemporaryDirectory(prefix="orbit-tts-") as temp_dir:
            output = Path(temp_dir) / "response.wav"
            subprocess.run(
                [piper, "--model", str(model_path), "--output_file", str(output), "--length_scale", str(1.0 / self.config.speaking_speed)],
                input=text,
                text=True,
                capture_output=True,
                timeout=30,
                check=True,
            )
            if self._tts_stop_event.is_set() or self._stop_event.is_set():
                return
            samples, rate = sf.read(str(output), dtype="float32")
            sd.play(samples, rate)
            sd.wait()
        logger.info("[ORBIT:WAKE] TTS_COMPLETED")

    def enqueue(self, event: VoiceEvent) -> None:
        with self.lock:
            self.events.append(event)

    def poll(self, after: str | None = None) -> list[dict[str, Any]]:
        with self.lock:
            events = list(self.events)
        if after:
            for index, event in enumerate(events):
                if event.id == after:
                    return [item.dict() for item in events[index + 1 :]]
        return [item.dict() for item in events]

    def process_text(self, text: str, user_id: int | None = None) -> dict[str, Any]:
        key = re.sub(r"\s+", " ", text.strip().lower())
        if not key:
            raise ValueError("Command text cannot be empty")

        route = CommandRouterService.route(text)
        logger.info(
            "[ORBIT:VOICE] recognized_transcript=%r | interpreted_intent=%s | priority=%d | entity=%r",
            text,
            route.intent,
            route.priority,
            route.entity_query,
        )

        # Priority 1 global EXIT / STOP_LISTENING always executes immediately, bypassing deduplication & sleep/title matching
        if route.intent == "EXIT":
            if self.agent_handler:
                try:
                    self.agent_handler(text, conversation_id=self.active_conversation_id, voice_input=True)
                except Exception:
                    pass
            self.exit_assistant()
            return {
                "duplicate": False,
                "exited": True,
                "recognized_transcript": text,
                "interpreted_intent": route.intent,
                "route": route.to_dict(),
                "command": {"name": "exit_orbit", "parameters": {}},
                "reply": "Voice assistant stopped. Goodbye, Boss.",
            }

        if route.intent == "STOP_LISTENING":
            self.pause()
            return {
                "duplicate": False,
                "recognized_transcript": text,
                "interpreted_intent": route.intent,
                "route": route.to_dict(),
                "command": {"name": "pause_listening", "parameters": {}},
                "reply": "Microphone paused, Boss.",
            }

        now = time.monotonic()
        dedupe_key = f"{user_id or 0}:{key}"
        self.seen_commands = {item: timestamp for item, timestamp in self.seen_commands.items() if now - timestamp < 1.2}
        if dedupe_key in self.seen_commands:
            return {
                "duplicate": True,
                "recognized_transcript": text,
                "interpreted_intent": route.intent,
                "reply": "I already handled that command, Boss.",
            }
        self.seen_commands[dedupe_key] = now

        # Handle sleep / wake phrases even when sleeping
        if self.state == VoiceState.SLEEPING or self.wake_word.sleeping:
            if WakeWordService.matches_wake_phrase(text):
                self.wake()
                return {"duplicate": False, "recognized_transcript": text, "interpreted_intent": "WAKE", "command": {"name": "wake_orbit", "parameters": {}}, "reply": "Yo Boss! Systems online. What are we doing today?"}
            return {"duplicate": False, "sleeping": True, "recognized_transcript": text, "interpreted_intent": "SLEEPING", "reply": "ORBIT is in sleep mode. Say 'Yo ORBIT, wake up' to resume."}

        if WakeWordService.matches_sleep_phrase(text):
            self.sleep()
            return {"duplicate": False, "recognized_transcript": text, "interpreted_intent": "SLEEP", "command": {"name": "sleep_orbit", "parameters": {}}, "reply": "Standing by, Boss. Say 'Yo ORBIT, wake up' anytime."}

        command = self.registry.parse(text)
        if command is None:
            if self.agent_handler:
                kwargs: dict[str, Any] = {"voice_input": True}
                if self.active_conversation_id is not None:
                    kwargs["conversation_id"] = self.active_conversation_id
                if user_id is not None:
                    kwargs["user_id"] = user_id
                result = self.agent_handler(text, **kwargs)
                if result.get("action_taken") == "voice_exit":
                    self.exit_assistant()
                    return {
                        "duplicate": False,
                        "exited": True,
                        "recognized_transcript": text,
                        "interpreted_intent": "EXIT",
                        "route": route.to_dict(),
                        "reply": result.get("reply", "Voice assistant stopped. Goodbye, Boss."),
                        "agent": result,
                    }
                self.active_conversation_id = result.get("conversation_id", self.active_conversation_id)
                return {
                    "duplicate": False,
                    "recognized_transcript": text,
                    "interpreted_intent": route.intent,
                    "route": route.to_dict(),
                    "reply": result.get("reply", "Done, Boss."),
                    "agent": result,
                    "requires_confirmation": result.get("requires_confirmation", False),
                    "confirmation_token": result.get("confirmation_token"),
                }
            return {
                "duplicate": False,
                "recognized_transcript": text,
                "interpreted_intent": route.intent,
                "route": route.to_dict(),
                "reply": "I couldn't map that to a supported voice action yet, Boss.",
            }

        self.registry.validate(command)
        if command.name == "sleep_orbit":
            self.sleep()
        elif command.name == "wake_orbit":
            self.wake()
        elif command.name == "pause_listening":
            self.pause()
        elif command.name == "resume_listening":
            self.resume()
        else:
            self.enqueue(VoiceEvent(kind="frontend_command", payload=command.dict()))
        return {
            "duplicate": False,
            "recognized_transcript": text,
            "interpreted_intent": route.intent,
            "route": route.to_dict(),
            "command": command.dict(),
            "reply": self._reply(command),
        }

    @staticmethod
    def _reply(command: VoiceCommand) -> str:
        names = {
            "navigate": "Opening that section for you, Boss.",
            "search": "Searching your library, Boss.",
            "scroll": "Scrolling, Boss.",
            "navigate_back": "Going back, Boss.",
            "navigate_forward": "Going forward, Boss.",
            "clear_search": "Clearing search filters, Boss.",
            "filter_genre": "Applying that genre filter, Boss.",
            "pause_listening": "Microphone paused, Boss.",
            "resume_listening": "Listening resumed, Boss.",
            "sleep_orbit": "Standing by, Boss. Say 'Yo ORBIT, wake up' anytime.",
            "wake_orbit": "Yo Boss! Systems online. What are we doing today?",
        }
        return names.get(command.name, "Done, Boss.")
