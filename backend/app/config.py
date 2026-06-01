from pydantic_settings import BaseSettings, SettingsConfigDict
from typing import List, Optional


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore"
    )

    # API keys & tokens
    HUGGING_FACE_TOKEN: str
    TAVILY_API_KEY: Optional[str] = None

    # Redis (Upstash) connection
    # Upstash Redis (single database)
    REDIS_URL: str = "rediss://default:yourpassword@adapting-starling-79033.upstash.io:6379/0"

    # Celery – broker and result backend share same Redis but use different key spaces
    CELERY_BROKER_URL: str = REDIS_URL   # broker keys start with '_kombu.*'
    CELERY_RESULT_BACKEND: str = f"{REDIS_URL}?key_prefix=celery_result_"

    # MongoDB (Async)
    MONGODB_URL: str = "mongodb://localhost:27017"
    MONGODB_DB_NAME: str = "aspira_db"

    # CORS allowed origins (comma-separated in .env)
    CORS_ORIGINS: List[str] = [
        "http://localhost:5173",
        "http://localhost:5174",
        "http://127.0.0.1:5173",
        "http://127.0.0.1:5174",
    ]

    # Server port
    PORT: int = 8000

    # Timeouts & limits
    REQUEST_TIMEOUT_SECONDS: int = 90
    MAX_SEARCH_RESULTS: int = 3

    # JWT settings
    JWT_SECRET_KEY: str = "your-secret-key-change-this"   # override in .env
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRE_MINUTES: int = 60 * 24  # 24 hours


settings = Settings()
