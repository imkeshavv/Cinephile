"""Environment-based configuration for Cinephile OS with automatic .env loading."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def _load_dotenv_files() -> None:
    """Load key=value pairs from project root or backend .env without external dependencies."""
    backend_dir = Path(__file__).resolve().parents[1]
    project_root = backend_dir.parent
    for env_path in (project_root / ".env", backend_dir / ".env"):
        if not env_path.is_file():
            continue
        for raw_line in env_path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, val = line.split("=", 1)
            key = key.strip()
            val = val.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = val


_load_dotenv_files()


@dataclass(frozen=True)
class Settings:
    app_name: str = "Cinephile OS"
    app_version: str = "1.0.0"
    environment: str = os.getenv("CINEPHILE_ENV", "development")
    database_url: str = os.getenv(
        "DATABASE_URL",
        f"sqlite:///{(Path(__file__).resolve().parents[1] / 'data' / 'cinephile_os.db').as_posix()}",
    )
    redis_url: str = os.getenv("REDIS_URL", "")
    exports_dir: Path = Path(
        os.getenv(
            "EXPORTS_DIR",
            str(Path(__file__).resolve().parents[1] / "data" / "exports"),
        )
    )
    backups_dir: Path = Path(
        os.getenv(
            "BACKUPS_DIR",
            str(Path(__file__).resolve().parents[1] / "data" / "backups"),
        )
    )
    tmdb_api_key: str = os.getenv("TMDB_API_KEY", "")
    omdb_api_key: str = os.getenv("OMDB_API_KEY", "")
    wikidata_user_agent: str = os.getenv(
        "WIKIDATA_USER_AGENT", "CinephileOS/1.0 (local personal cinema manager)"
    )
    ai_provider: str = os.getenv("AI_PROVIDER", "ollama")  # ollama | groq | xai | gemini | openai | local
    ollama_base_url: str = os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434")
    ollama_model: str = os.getenv("OLLAMA_MODEL", "qwen3.5:4b")
    groq_api_key: str = os.getenv("GROQ_API_KEY", "")
    xai_api_key: str = os.getenv("XAI_API_KEY", "")
    gemini_api_key: str = os.getenv("GEMINI_API_KEY", "")
    openai_api_key: str = os.getenv("OPENAI_API_KEY", "")
    ai_base_url: str = os.getenv("AI_BASE_URL", "")
    ai_model: str = os.getenv("AI_MODEL", "llama-3.3-70b-versatile")
    jwt_secret: str = os.getenv("ORBIT_JWT_SECRET", "")
    auth_required: bool = os.getenv("ORBIT_AUTH_REQUIRED", "true").lower() in ("1", "true", "yes")
    local_profile_token: str = os.getenv("CINEPHILE_LOCAL_TOKEN", "")
    cors_origins: str = os.getenv(
        "CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000,tauri://localhost"
    )
    frontend_reset_url: str = os.getenv("FRONTEND_RESET_URL", "")
    metadata_request_timeout: float = float(os.getenv("METADATA_TIMEOUT_SECONDS", "10.0"))

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def active_ai_api_key(self) -> str:
        mapping = {
            "groq": self.groq_api_key,
            "xai": self.xai_api_key,
            "grok": self.xai_api_key,
            "gemini": self.gemini_api_key,
            "openai": self.openai_api_key,
        }
        chosen = mapping.get(self.ai_provider.lower(), "")
        return chosen or self.groq_api_key or self.xai_api_key or self.gemini_api_key or self.openai_api_key

    @property
    def resolved_ai_base_url(self) -> str:
        if self.ai_base_url:
            return self.ai_base_url.rstrip("/")
        prov = self.ai_provider.lower()
        if prov == "groq" or (self.groq_api_key and not self.xai_api_key and not self.openai_api_key):
            return "https://api.groq.com/openai/v1"
        if prov in ("xai", "grok") or self.xai_api_key:
            return "https://api.x.ai/v1"
        return "https://api.openai.com/v1"

    def provider_status(self) -> dict[str, dict[str, object]]:
        return {
            "tmdb": {
                "configured": bool(self.tmdb_api_key),
                "env_var": "TMDB_API_KEY",
                "role": "Primary metadata, posters, seasons, episodes",
            },
            "omdb": {
                "configured": bool(self.omdb_api_key),
                "env_var": "OMDB_API_KEY",
                "role": "Secondary metadata, ratings, awards cross-check",
            },
            "wikidata": {
                "configured": True,
                "env_var": "WIKIDATA_USER_AGENT",
                "role": "Franchise & cinematic universe relationships",
            },
            "ai_provider": {
                "configured": bool(self.active_ai_api_key),
                "provider": self.ai_provider,
                "model": self.ai_model,
                "base_url": self.resolved_ai_base_url,
                "env_var": "GROQ_API_KEY, XAI_API_KEY, GEMINI_API_KEY, or OPENAI_API_KEY",
                "role": "LLM reasoning & natural-language tool orchestration (deterministic local planner active when unconfigured)",
            },
            "redis": {
                "configured": bool(self.redis_url),
                "env_var": "REDIS_URL",
                "role": "Optional background worker queue (in-process async worker active when unconfigured)",
            },
        }


def get_settings() -> Settings:
    _load_dotenv_files()
    return Settings(
        environment=os.getenv("CINEPHILE_ENV", "development"),
        database_url=os.getenv(
            "DATABASE_URL",
            f"sqlite:///{(Path(__file__).resolve().parents[1] / 'data' / 'cinephile_os.db').as_posix()}",
        ),
        redis_url=os.getenv("REDIS_URL", ""),
        exports_dir=Path(
            os.getenv(
                "EXPORTS_DIR",
                str(Path(__file__).resolve().parents[1] / "data" / "exports"),
            )
        ),
        backups_dir=Path(
            os.getenv(
                "BACKUPS_DIR",
                str(Path(__file__).resolve().parents[1] / "data" / "backups"),
            )
        ),
        tmdb_api_key=os.getenv("TMDB_API_KEY", ""),
        omdb_api_key=os.getenv("OMDB_API_KEY", ""),
        wikidata_user_agent=os.getenv(
            "WIKIDATA_USER_AGENT", "CinephileOS/1.0 (local personal cinema manager)"
        ),
        ai_provider=os.getenv("AI_PROVIDER", "ollama"),
        ollama_base_url=os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434"),
        ollama_model=os.getenv("OLLAMA_MODEL", "qwen3.5:4b"),
        groq_api_key=os.getenv("GROQ_API_KEY", ""),
        xai_api_key=os.getenv("XAI_API_KEY", ""),
        gemini_api_key=os.getenv("GEMINI_API_KEY", ""),
        openai_api_key=os.getenv("OPENAI_API_KEY", ""),
        ai_base_url=os.getenv("AI_BASE_URL", ""),
        ai_model=os.getenv("AI_MODEL", "llama-3.3-70b-versatile"),
        jwt_secret=os.getenv("ORBIT_JWT_SECRET", ""),
        auth_required=os.getenv("ORBIT_AUTH_REQUIRED", "true").lower() in ("1", "true", "yes"),
        local_profile_token=os.getenv("CINEPHILE_LOCAL_TOKEN", ""),
        cors_origins=os.getenv(
            "CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000,tauri://localhost"
        ),
        frontend_reset_url=os.getenv("FRONTEND_RESET_URL", ""),
    )
