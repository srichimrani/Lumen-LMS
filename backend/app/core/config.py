"""Application settings, loaded from environment variables and the backend .env file."""
from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env", env_file_encoding="utf-8", extra="ignore"
    )

    app_name: str = "Lumen LMS"
    environment: str = Field(default="development", pattern="^(development|production|test)$")

    database_url: str = f"sqlite:///{(BACKEND_DIR / 'data' / 'lms.db').as_posix()}"
    upload_dir: Path = BACKEND_DIR / "data" / "uploads"
    max_upload_mb: int = Field(default=10, ge=1, le=100)

    # Browser origin of the frontend; used for CORS and for links in reset emails.
    frontend_url: str = "http://localhost:5173"

    session_cookie_name: str = "lms_session"
    session_days: int = Field(default=7, ge=1, le=60)
    # Set true when serving over HTTPS.
    cookie_secure: bool = False

    reset_token_minutes: int = Field(default=30, ge=5, le=240)
    # Development only: print reset links to the server console when SMTP is not configured.
    reset_link_console_fallback: bool = False

    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_username: str | None = None
    smtp_password: str | None = None
    smtp_from: str | None = None
    smtp_starttls: bool = True

    login_max_attempts: int = 5
    login_window_minutes: int = 15
    # New accounts allowed from one IP address per window (students and teachers together).
    register_max_per_ip: int = 30
    register_window_minutes: int = 60
    # Wrong enrollment codes allowed per student per course per window.
    enroll_code_max_attempts: int = 5
    enroll_code_window_minutes: int = 15

    # PROVISIONAL similarity thresholds. They aren't proven to be accurate or safe, so teachers must
    # review every match. Saved reports don't change with these settings, so run checks again.
    # Exact (wording score): a design choice. Our datasets can't validate it.
    similarity_exact_threshold: float = Field(default=0.80, gt=0, le=1, allow_inf_nan=False)
    # Paraphrase (MiniLM cosine score): chosen on MRPC's validation data, which is news text, not
    # student work. It still wrongly flagged many pairs (see results/mrpc_validation_seeds.md).
    similarity_paraphrase_threshold: float = Field(default=0.74, gt=0, le=1, allow_inf_nan=False)

    @field_validator("upload_dir", mode="before")
    @classmethod
    def _resolve_upload_dir(cls, v: object) -> object:
        if isinstance(v, str) and v and not Path(v).is_absolute():
            return BACKEND_DIR / v
        return v

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024

    @property
    def email_configured(self) -> bool:
        return bool(self.smtp_host and self.smtp_from)

    @property
    def console_reset_links(self) -> bool:
        return self.reset_link_console_fallback and self.environment != "production"


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
