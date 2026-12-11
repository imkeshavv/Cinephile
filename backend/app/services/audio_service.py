"""AudioService: Microphone availability, device selection, capture, and single-listener lifecycle."""
from __future__ import annotations

import importlib.util
import threading
from typing import Any


class AudioService:
    """Manages local microphone availability, device selection, and thread-safe capture."""

    def __init__(self, sample_rate: int = 16000):
        self.sample_rate = sample_rate
        self._lock = threading.RLock()
        self._active = False
        self._device_index: int | None = None
        self._last_error: str | None = None

    def check_microphone(self, device_index: int | None = None) -> dict[str, Any]:
        """Detect whether sounddevice and a working input microphone are available."""
        if importlib.util.find_spec("sounddevice") is None:
            self._last_error = "sounddevice package is not installed."
            return {"available": False, "device_index": None, "device_name": None, "error": self._last_error}
        try:
            import sounddevice as sd

            devices = sd.query_devices()
            input_devices = [
                (idx, d) for idx, d in enumerate(devices) if int(d.get("max_input_channels", 0)) > 0
            ]
            if not input_devices:
                self._last_error = "No input microphone detected."
                return {"available": False, "device_index": None, "device_name": None, "error": self._last_error}

            chosen_idx = device_index if device_index is not None else sd.default.device[0]
            if chosen_idx is None or chosen_idx < 0 or chosen_idx >= len(devices) or int(devices[chosen_idx].get("max_input_channels", 0)) <= 0:
                chosen_idx, chosen_dev = input_devices[0]
            else:
                chosen_dev = devices[chosen_idx]

            self._device_index = int(chosen_idx)
            self._last_error = None
            return {
                "available": True,
                "device_index": int(chosen_idx),
                "device_name": str(chosen_dev.get("name", "Default Microphone")),
                "error": None,
            }
        except Exception as exc:
            self._last_error = f"Microphone access error: {exc}"
            return {"available": False, "device_index": None, "device_name": None, "error": self._last_error}

    def acquire_listener(self) -> bool:
        """Prevent multiple simultaneous microphone listeners."""
        with self._lock:
            if self._active:
                return False
            self._active = True
            return True

    def release_listener(self) -> None:
        with self._lock:
            self._active = False

    def is_listening(self) -> bool:
        with self._lock:
            return self._active

    def capture_seconds(self, seconds: float, device_index: int | None = None) -> Any:
        """Capture mono int16 PCM audio from the selected microphone."""
        import sounddevice as sd

        dev = device_index if device_index is not None else self._device_index
        frames = int(self.sample_rate * seconds)
        audio = sd.rec(frames, samplerate=self.sample_rate, channels=1, dtype="int16", device=dev)
        sd.wait()
        return audio.reshape(-1)
