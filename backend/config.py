"""All settings in one place. Values come from environment variables or the .env file."""
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql://postgres:postgres@localhost:5433/matcher"
    upload_dir: str = "data/uploads"
    encryption_key: str = ""          # Fernet key: encrypts files and contact details
    hash_secret: str = ""             # secret for email fingerprints (used for deletion)

    ai_provider: str = "gemini"       # "gemini", or "fake" for tests and offline demos
    gemini_api_key: str = ""
    llm_model: str = "gemini-3.1-flash-lite"   # 2.5 Flash-Lite is closed to new API keys
    embed_model: str = "gemini-embedding-001"
    embed_dims: int = 768

    max_file_mb: int = 5
    max_top_x: int = 50
    run_worker: bool = True           # start the background worker inside the API process
    worker_threads: int = 4
    stale_seconds: int = 300          # a job 'processing' this long means its worker died: re-queue it
    daily_ai_calls: int = 2000        # per org, per day
    ai_retry_wait_s: float = 2.0      # first wait when the AI is busy (then 2.5x that), before re-queueing

    # USD per 1 million tokens (Gemini paid tier), used to show the cost of each search
    price_in: float = 0.25
    price_out: float = 1.50
    price_embed: float = 0.15


@lru_cache
def settings() -> Settings:
    return Settings()
