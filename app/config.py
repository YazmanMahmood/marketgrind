"""Every configurable value in MarketGrind, in one place.

Settings are read from environment variables (which Docker Compose loads from
.env). Nothing else in the codebase reads os.environ directly -- if you want to
know what can be configured, this file is the complete answer.

Secrets use pydantic's SecretStr. Printing or logging a SecretStr shows
"**********" instead of the value, so a stray log line cannot leak a key.
"""

from __future__ import annotations

import secrets
from functools import lru_cache
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # -- Environment --------------------------------------------------------
    environment: Literal["development", "production"] = "development"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    log_format: Literal["json", "text"] = "json"
    timezone: str = "Asia/Karachi"

    # -- Database -----------------------------------------------------------
    database_url: str = "postgresql+psycopg://marketgrind:marketgrind@db:5432/marketgrind"
    db_pool_size: int = Field(default=5, ge=1, le=50)
    db_max_overflow: int = Field(default=5, ge=0, le=50)

    # -- Security -----------------------------------------------------------
    secret_key: SecretStr = SecretStr("")

    # -- Groq ---------------------------------------------------------------
    groq_api_key: SecretStr = SecretStr("")
    # llama-3.3-70b-versatile, the old default, was retired by Groq and
    # answers 404 as of December 2026.
    groq_model: str = "openai/gpt-oss-120b"
    # Tried when the model above has used its day's tokens. Groq's limits
    # are per model, so a second model is a second day's quota; the
    # analysis pass stopped dead at 13:48 one afternoon with the other
    # model untouched. Empty disables the switch.
    groq_fallback_model: str = "openai/gpt-oss-20b"
    groq_timeout_seconds: float = Field(default=60.0, gt=0)
    groq_max_retries: int = Field(default=1, ge=0, le=5)

    # -- Gemini -------------------------------------------------------------
    # A second model, used for the two reasoning-heavy, user-triggered jobs:
    # building a business profile and judging whether a company is really a
    # competitor. Leave the key empty and those fall back to Groq, which is
    # what every per-article call uses regardless.
    gemini_api_key: SecretStr = SecretStr("")
    gemini_model: str = "gemini-3.5-flash"
    # Which tier the key is on. On the unpaid tier Google may use prompts
    # and outputs to improve its products and human reviewers may read
    # them, so `app/analysis/llm.py` keeps any task that carries a reader's
    # own business data on Groq unless this says "paid". The default is the
    # cautious one: a deployment has to claim it pays before a profile goes.
    gemini_tier: Literal["free", "paid"] = "free"
    # The model for Google Search grounding. Used only by the reader-
    # triggered "check latest posts" (app/social/search.py). The free tier
    # had grounding on gemini-2.5-flash, but that model is closed to new
    # keys (404 "no longer available to new users", 18 Dec 2026) and the
    # 3.x models ground only on the paid tier: 5,000 searches a month
    # included, then $14 per 1,000, capped at 1,500 a day (pricing page,
    # same date). So this needs billing enabled on the Gemini project; the
    # two caps below keep a day well under that, and are counted per
    # process. Without billing the check says so rather than failing.
    gemini_grounding_model: str = "gemini-3.5-flash-lite"
    grounded_checks_per_user_per_day: int = Field(default=5, ge=0, le=100)
    grounded_checks_per_day: int = Field(default=400, ge=0, le=500)

    # -- Web search (competitor discovery) -------------------------------------
    # Tavily, on its free plan: 1,000 credits a month, a basic search is one.
    # Empty means no provider, and discovery uses our own corpus and the
    # model's recall as before. The two ceilings are counted in the database
    # (search_credits) and kept under the plan's allowance on purpose.
    tavily_api_key: SecretStr = SecretStr("")
    search_monthly_credits: int = Field(default=900, ge=0, le=100_000)
    search_monthly_credits_per_user: int = Field(default=30, ge=0, le=10_000)
    gemini_timeout_seconds: float = Field(default=90.0, gt=0)
    gemini_max_retries: int = Field(default=1, ge=0, le=5)

    # -- YouTube ------------------------------------------------------------
    # The one social platform with a lawful, free way to read another
    # company's public posts: an API key from the Google Cloud console, no
    # review, no account linking, 10,000 quota units a day -- and reading one
    # company's uploads costs two of them. Leave it empty and the collector
    # reports that it is not configured rather than failing.
    youtube_api_key: SecretStr = SecretStr("")
    # Urgent alerts by Telegram (app/alerts/telegram.py). Empty means the
    # channel does not exist on this installation: nothing is called and the
    # settings page says so. The username is the bot's, for the t.me link.
    telegram_bot_token: SecretStr = SecretStr("")
    telegram_bot_username: str = ""
    # Browser notifications (app/alerts/webpush.py). Both keys empty means
    # the channel does not exist here. A VAPID key pair is made once per
    # installation; the contact is the mailto: or https: URL push services
    # may use to reach the operator.
    vapid_public_key: str = ""
    vapid_private_key: SecretStr = SecretStr("")
    vapid_contact: str = ""
    youtube_timeout_seconds: float = Field(default=30.0, gt=0)
    #: How many recent uploads to read per channel per pass. The API caps a
    #: single page at 50.
    youtube_max_items: int = Field(default=25, ge=1, le=50)

    # -- Browser collection -------------------------------------------------
    # Reading a competitor's public LinkedIn page in a headless browser, via
    # scrapling. Off by default and deliberately so: it is the one path in
    # this product that identifies as a browser rather than as itself, and
    # LinkedIn's terms forbid it. Turning it on is the operator's decision,
    # made here, in writing. See app/social/browser.py for what it does and
    # does not reach.
    social_browser_collection: bool = False
    browser_timeout_seconds: float = Field(default=60.0, gt=0)

    # -- Instagram guest reading --------------------------------------------
    # Reading a competitor's public Instagram profile as a guest through
    # instaloader (app/social/instagram.py). Against Instagram's terms, like
    # the browser path above, and unlike it on by default: the user chose it
    # on 18 December 2026 as the interim while the Gemini search path waits
    # for a paid tier ("use instaloader for now, we will change it later").
    # Never signs in. One page of posts per profile, profiles read one at a
    # time with a pause between them, because guest reading is throttled per
    # address and a burst gets the address blocked for everyone.
    instagram_collection: bool = True
    instagram_max_posts: int = Field(default=12, ge=1, le=50)
    instagram_pause_seconds: float = Field(default=30.0, ge=0)
    instagram_timeout_seconds: float = Field(default=60.0, gt=0)

    # -- Email --------------------------------------------------------------
    # "console" writes the message to the log instead of sending it. It is the
    # default so that development can never email a real person by accident.
    email_provider: Literal["console", "resend", "brevo"] = "console"
    email_api_key: SecretStr = SecretStr("")
    email_from: str = "alerts@marketgrind.pk"
    email_from_name: str = "MarketGrind"
    admin_alert_email: str = ""

    # -- Collector manners --------------------------------------------------
    user_agent: str = "MarketGrindBot/0.1 (+https://marketgrind.pk/bot)"
    http_timeout_seconds: float = Field(default=30.0, gt=0)
    per_domain_delay_seconds: float = Field(default=3.0, ge=0)
    respect_robots_txt: bool = True
    # How often the worker looks for sources that are due. Each source has
    # its own `fetch_interval_minutes` in sources.yaml on top of this, so a
    # ministry page set to 180 is fetched every three hours whatever this
    # says; this is only how often the question is asked.
    collect_interval_minutes: int = Field(default=15, ge=1, le=1440)

    # -- GDELT ----------------------------------------------------------------
    # A free, keyless search over the world's news (app/sources/gdelt.py).
    # One request every five seconds is what GDELT asks, so a pass is
    # rationed: at most this many searches, the rest next pass.
    gdelt_collection: bool = True
    gdelt_max_queries_per_pass: int = Field(default=20, ge=1, le=200)

    # -- Ports --------------------------------------------------------------
    app_port: int = 8000
    # Where links in emails point. An email is read outside the application,
    # so it cannot work this out from the request -- there is no request.
    # Left empty in development, where it falls back to localhost.
    app_base_url: str = ""

    @field_validator("timezone")
    @classmethod
    def _timezone_must_exist(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except ZoneInfoNotFoundError as exc:  # pragma: no cover - config error path
            raise ValueError(
                f"TIMEZONE={value!r} is not a known timezone. "
                "Pakistan time is 'Asia/Karachi'."
            ) from exc
        return value

    @field_validator("database_url")
    @classmethod
    def _database_url_uses_psycopg3(cls, value: str) -> str:
        # SQLAlchemy defaults a bare "postgresql://" URL to psycopg2, which we
        # do not install. Say psycopg (v3) explicitly so the failure is a clear
        # config message now rather than an import error at connect time.
        if value.startswith("postgresql://"):
            return value.replace("postgresql://", "postgresql+psycopg://", 1)
        return value

    @model_validator(mode="after")
    def _production_requires_real_secrets(self) -> "Settings":
        if self.environment != "production":
            return self

        missing = [
            name
            for name, value in (
                ("SECRET_KEY", self.secret_key.get_secret_value()),
                ("GROQ_API_KEY", self.groq_api_key.get_secret_value()),
                ("ADMIN_ALERT_EMAIL", self.admin_alert_email),
            )
            if not value.strip()
        ]
        if missing:
            raise ValueError(
                "ENVIRONMENT=production but these are empty in the environment: "
                + ", ".join(missing)
            )
        if self.email_provider == "console":
            raise ValueError(
                "ENVIRONMENT=production with EMAIL_PROVIDER=console would mean "
                "no alert is ever delivered. Set a real provider."
            )
        return self

    @property
    def tz(self) -> ZoneInfo:
        """The one timezone the product thinks in: Pakistan."""
        return ZoneInfo(self.timezone)

    def secret_values(self) -> list[str]:
        """The raw secrets, so the log formatter can redact them if they leak."""
        return [
            value
            for value in (
                self.secret_key.get_secret_value(),
                self.groq_api_key.get_secret_value(),
                self.gemini_api_key.get_secret_value(),
                self.youtube_api_key.get_secret_value(),
                self.email_api_key.get_secret_value(),
                self.tavily_api_key.get_secret_value(),
                self.telegram_bot_token.get_secret_value(),
                self.vapid_private_key.get_secret_value(),
            )
            if len(value) >= 8
        ]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Load settings once per process.

    Cached because reading and validating the environment on every request
    would be wasted work, and because every caller must see the same values.
    """
    settings = Settings()
    if settings.environment == "development" and not settings.secret_key.get_secret_value():
        # Development convenience only: a throwaway key so the app starts
        # before you have filled in .env. Sessions do not survive a restart,
        # which is the point -- it is obviously not a real key. Production
        # refuses to start without one (see the validator above).
        settings = settings.model_copy(
            update={"secret_key": SecretStr(secrets.token_urlsafe(48))}
        )
    return settings
