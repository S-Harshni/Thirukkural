"""Configuration from environment variables.

Local development needs no variables at all: SQLite in ./instance, a random per-process secret key, BM25 search,
recorded tutor answers. Production (APP_ENV=production, or Render's RENDER variable) refuses to start without
SECRET_KEY and turns on secure cookies.
"""
from __future__ import annotations

import os
import secrets
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _flag(name: str, default: bool = False) -> bool:
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def normalize_db_url(url: str) -> str:
    return url.replace("postgres://", "postgresql://", 1) if url.startswith("postgres://") else url


def is_production() -> bool:
    return os.environ.get("APP_ENV", "").lower() == "production" or bool(os.environ.get("RENDER"))


def from_env() -> dict:
    production = is_production()
    secret = os.environ.get("SECRET_KEY", "").strip()
    if not secret:
        if production:
            raise RuntimeError("SECRET_KEY must be set in production (APP_ENV=production or on Render).")
        secret = secrets.token_hex(32)  # dev only: sessions reset when the process restarts

    instance = Path(os.environ.get("INSTANCE_DIR", ROOT / "instance"))
    db_url = os.environ.get("DATABASE_URL", "").strip() or f"sqlite:///{instance / 'thirukkural.db'}"

    return {
        "SECRET_KEY": secret,
        "PRODUCTION": production,
        "INSTANCE_DIR": str(instance),
        "SQLALCHEMY_DATABASE_URI": normalize_db_url(db_url),
        "SQLALCHEMY_TRACK_MODIFICATIONS": False,
        "SQLALCHEMY_ENGINE_OPTIONS": {"pool_pre_ping": True},
        "SESSION_COOKIE_HTTPONLY": True,
        "SESSION_COOKIE_SAMESITE": "Lax",
        "SESSION_COOKIE_SECURE": production,
        "REMEMBER_COOKIE_SECURE": production,
        "REMEMBER_COOKIE_HTTPONLY": True,
        "PREFERRED_URL_SCHEME": "https" if production else "http",
        "WTF_CSRF_TIME_LIMIT": None,  # token lives as long as the session
        "RATELIMIT_STORAGE_URI": os.environ.get("RATELIMIT_STORAGE_URI", "memory://"),
        "RATELIMIT_HEADERS_ENABLED": True,
        "AUDIO_CACHE_DIR": os.environ.get("AUDIO_CACHE_DIR", str(instance / "audio")),
        # Optional providers
        "GOOGLE_CLIENT_ID": os.environ.get("GOOGLE_CLIENT_ID", ""),
        "GOOGLE_CLIENT_SECRET": os.environ.get("GOOGLE_CLIENT_SECRET", ""),
        "TWILIO_ACCOUNT_SID": os.environ.get("TWILIO_ACCOUNT_SID", ""),
        "TWILIO_AUTH_TOKEN": os.environ.get("TWILIO_AUTH_TOKEN", ""),
        "TWILIO_FROM": os.environ.get("TWILIO_FROM", ""),
        # Thirukkural AI
        "SEMANTIC_SEARCH": _flag("SEMANTIC_SEARCH"),
        "LLM_URL": os.environ.get("LLM_URL", "").strip(),  # e.g. http://localhost:11434/api/chat (Ollama)
        "LLM_MODEL": os.environ.get("LLM_MODEL", "qwen2.5:3b").strip(),
        "TTS_ENABLED": _flag("TTS_ENABLED", True),
        "SITE_URL": os.environ.get("SITE_URL", "").rstrip("/"),
    }
