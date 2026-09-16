"""
Centralized settings for the JARVIS backend.

Phase 1 only needs FRONTEND_ORIGIN (for CORS). GEMINI_API_KEY is read here
too, from now on, so that later phases don't need to touch this file again —
but it is NOT used yet in Phase 1.
"""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")

    # Used by Phase 3+ (Gemini Live integration). Not used in Phase 1/2.
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.1-flash-live-preview"

    # Where the Vite dev server runs, so CORS allows it.
    frontend_origin: str = "http://localhost:5173"

    # Toggles verbose [VOICE]/[GEMINI]/[TTS]-style logging in later phases.
    debug_mode: bool = False


@lru_cache
def get_settings() -> Settings:
    return Settings()
