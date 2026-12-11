# Voice assistant

The assistant panel is mounted globally by the Next.js `AppShell`. It requests lifecycle status on launch, exposes pause/resume controls, routes approved UI commands through a typed allowlist, and sends other text commands to the existing `CinephileAgent`. Library operations therefore continue to use the current permission manager and confirmation-token flow. The frontend bridge supports navigation, search, genre filtering, scrolling, and browser history.

## Local audio and current model requirements

Audio must remain local. Browser speech recognition and cloud transcription are not used. The normal backend install does not pull in audio or ML dependencies. On Windows, install the optional packages from the project root:

```powershell
python -m pip install -r backend/requirements-voice.txt
# or
./install-voice.ps1
```

Set these paths in `.env` to already-downloaded local model files/directories:

```dotenv
CINEPHILE_WAKE_MODEL_PATH=C:/models/orbit.onnx
CINEPHILE_STT_MODEL_PATH=C:/models/faster-whisper-small
CINEPHILE_TTS_MODEL_PATH=C:/models/en_US-lessac-medium.onnx
```

Keep Piper's matching `.onnx.json` beside the TTS model. Faster Whisper needs a local model directory (the `small` model is several hundred MB; larger models require multiple GB). Piper voices commonly occupy tens to hundreds of MB. A custom openWakeWord model for **“Hey Orbit”** must be supplied at the wake model path; the project does not train or download a custom wake model implicitly. Do not point these settings at URLs.

The app includes the local microphone/model worker, lifecycle/status/configuration endpoints, deterministic typed command planning, frontend events, and CinephileAgent fallback. Installing packages alone is not enough: the custom wake model, local Whisper model directory, Piper model and sidecar JSON, and microphone are required. Until these are present, status reports the missing setup and the text command panel remains available. The worker uses memory buffers for microphone audio and does not persist recordings or send audio to an LLM. This hardware/model-dependent path has not been exercised in this environment.

## API

- `GET /api/voice/status`
- `POST /api/voice/start`, `/pause`, `/resume`
- `PATCH /api/voice/config`
- `POST /api/voice/command` with `{"text":"open movies"}`
- `GET /api/voice/events?after=<event-id>`

Supported direct UI phrases include opening the major library/intelligence pages, searching, filtering genres, scrolling, and browser back/forward. Other text is passed to the existing agent; existing destructive actions still require its confirmation flow.

## Privacy and limitations

Voice commands are sent to the local FastAPI server. The existing text agent may use a configured text LLM provider according to the current Cinephile OS settings, but no audio is sent to that provider. The semantic embedding recommender requested in the master build specification is not implemented; the existing deterministic recommendation engine remains active. The microphone voice path requires locally supplied models and has not been verified against physical hardware here.
