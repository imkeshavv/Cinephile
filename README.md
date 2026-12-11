# ORBIT — Personal Cinema AI OS (Cinephile OS)

Futuristic, JARVIS-inspired personal entertainment management system featuring **ORBIT AI**, **Admin & Read-Only Guest Modes**, **Seconds-Precision Watching-Time Engine**, **Rewatch Tracking**, **Cinema DNA & Hybrid ML Recommendations**, **9-Sheet Excel & PDF Reports**, and **Local Voice Recognition + Piper TTS**.

## Architecture

- **Frontend (`frontend/`)**: Next.js 14 (App Router), React 18, TypeScript, Tailwind CSS, Lucide icons, Recharts. Dark navy/black futuristic HUD (`#050914`, `#070d1b`) with cyan/electric-blue accents, glowing circular ORBIT visualizer, centralized click-to-cycle `TimeDisplay` (`h → d → s → m`), Welcome/Login gate, Admin & Guest dashboards, and Pending queue.
- **Backend (`backend/`)**: Python 3.11+, FastAPI, SQLAlchemy 2.x ORM + SQLite/PostgreSQL, WebSockets (`/ws/orbit`), PBKDF2-HMAC-SHA256 Admin auth + read-only Guest sessions, `WatchingTimeEngine`, `ExcelReportGenerator` (9 sheets), `PDFReportGenerator`, `RecommendationEngine` (with user feedback), and `CinephileAgent` (ORBIT).
- **Local AI & Voice (CPU-Only Optimized for Windows 11 / 16 GB RAM)**:
  - **Ollama**: `qwen3.5:4b` (or `qwen2.5:3b` / `llama3.2:3b`) via `http://127.0.0.1:11434` with validated backend tool calling and automatic deterministic fallback.
  - **Faster-Whisper**: `small` model on CPU INT8 with automatic English/Hindi/Hinglish language detection.
  - **Piper TTS**: Local neural voice synthesis (`en_US-lessac-medium.onnx`).

## Quick Start

### 1. Environment Variables
```bash
cp .env.example .env
# Add TMDB_API_KEY, OMDB_API_KEY, and optionally GEMINI_API_KEY / OPENAI_API_KEY
```

### 2. Initialize Database & Run Backend
```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python3 migrations/migrate.py
uvicorn app.main:app --reload --port 8000
```
API docs: `http://127.0.0.1:8000/docs`

### 3. Run Frontend (Web App)
```bash
cd frontend
cp .env.example .env.local
npm install
npm run dev
```
Web app: `http://127.0.0.1:3000`

### 4. Optional PostgreSQL + Redis (Production Stack)
```bash
docker compose up -d
# Set DATABASE_URL=postgresql://cinephile:cinephile_dev_password@localhost:5432/cinephile_os
python3 backend/migrations/migrate.py
```

### 5. Run Automated Tests
```bash
cd backend
python3 -m unittest discover -s tests -v
```

### 6. Windows Desktop Packaging
See `docs/WINDOWS_BUILD.md` for Tauri v2 Windows `.msi`/`.exe` build instructions.

## Voice assistant

The global panel supports typed allowlisted UI commands and routes other text to the existing CinephileAgent. Local microphone wake-word, speech recognition, and Piper playback are implemented behind optional local dependencies and model files; they were not verified against hardware here. The semantic recommendation upgrade is not implemented. See [`docs/VOICE_ASSISTANT.md`](docs/VOICE_ASSISTANT.md) for setup and current limitations.
