"""
Application configuration.
Uses Pydantic Settings to read from environment variables.
No os.getenv wrappers — Pydantic handles env var resolution natively.
"""
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    PROJECT_NAME: str = "FPE Budget App"
    API_V1_STR: str = "/api/v1"

    # --- Security ---
    # IMPORTANT: In production, SECRET_KEY MUST be overridden via env var.
    # The app will refuse to start if the default is used with DEBUG=False.
    SECRET_KEY: str = "dev_secret_key_change_in_prod"
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 15
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7

    # --- Argon2 Params ---
    ARGON2_TIME_COST: int = 3
    ARGON2_MEMORY_COST: int = 65536  # 64 MB
    ARGON2_PARALLELISM: int = 4

    # --- Database ---
    DATABASE_URL: str = "postgresql+asyncpg://postgres:postgres_password@db:5432/budget_db"

    # --- CORS ---
    CORS_ORIGINS: str = "http://localhost:5173,http://localhost:3000"

    # --- App Mode ---
    DEBUG: bool = True

    # --- Rate Limiting ---
    # AUTH_RATE_LIMIT: intended for IP-based rate limiting middleware.
    # NOTE: No rate-limiting middleware is currently wired in main.py.
    # The brute-force protection uses per-account counters (failed_login_attempts)
    # instead. AUTH_RATE_LIMIT is a config placeholder only.
    AUTH_RATE_LIMIT: str = "5/minute"  # Login attempts per IP
    MAX_FAILED_LOGIN_ATTEMPTS: int = 5
    ACCOUNT_LOCK_MINUTES: int = 30

    @property
    def cors_origins_list(self) -> list[str]:
        return [origin.strip() for origin in self.CORS_ORIGINS.split(",")]

    class Config:
        case_sensitive = True
        env_file = ".env"


settings = Settings()


def validate_production_settings() -> None:
    """
    Called at startup. Prevents running in production with insecure defaults.
    """
    if not settings.DEBUG and settings.SECRET_KEY == "dev_secret_key_change_in_prod":
        raise RuntimeError(
            "FATAL: SECRET_KEY is set to the development default. "
            "Set a strong SECRET_KEY via environment variable before running in production."
        )
