from typing import Literal
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict
from functools import lru_cache
from urllib.parse import urlsplit


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "Infinity Boost"
    debug: bool = False

    # Database (REQUIRED — set DATABASE_URL in .env or environment)
    database_url: str
    redis_url: str = "redis://localhost:6379/0"

    # Discord
    discord_client_id: str = ""
    discord_client_secret: str = ""
    discord_bot_token: str = ""
    discord_guild_id: str = ""
    discord_redirect_uri: str = "http://localhost:3000/auth/callback"
    companion_redirect_uri: str = "http://localhost:9847/callback"

    # The Discord ID of the owner: the only superadmin, and always an admin (app/owner.py). The bot reads it too.
    owner_discord_id: str = ""

    # Discord Channel/Role IDs (optional, used by bot)
    order_channel_id: str = ""
    ticket_category_id: str = ""
    admin_role_id: str = ""
    booster_role_id: str = ""
    advertiser_role_id: str = ""

    # Bot API Key (REQUIRED - generate with: openssl rand -hex 32)
    bot_api_key: str
    previous_bot_api_key: str = ""  # For zero-downtime rotation

    # What Prometheus shows to read /metrics (generate with: openssl rand -hex 32). Without it, nobody reads them
    metrics_key: str = ""

    # JWT (REQUIRED - generate with: openssl rand -hex 32)
    secret_key: str
    # For zero-downtime key rotation: set previous_secret_key to the old key
    # AND set secret_key_rotated_at to the current UTC ISO timestamp.
    # The previous key is only accepted for access_token_expire_minutes after rotation.
    previous_secret_key: str = ""
    secret_key_rotated_at: str = ""  # ISO 8601 UTC timestamp of last rotation
    algorithm: Literal["HS256", "HS384", "HS512"] = "HS256"
    access_token_expire_minutes: int = 15  # Short-lived access tokens (refresh via refresh_token)
    refresh_token_expire_days: int = 7
    session_max_days: int = Field(default=30, ge=1)  # Since the sign-in, however much the session is used

    # Frontend
    frontend_url: str = "http://localhost:3000"
    vite_api_url: str = "http://localhost:8000"  # where the website asks the API, which serves the pictures too (routers/seo.py)

    # Bot
    bot_webhook_url: str = "http://bot:8080"

    # VAPID (Web Push)
    vapid_private_key: str = ""
    vapid_public_key: str = ""
    vapid_claims_email: str = "admin@infinityboost.me"

    # Payout
    # How long a round is open after its first roll, for a team and for one booster
    group_roll_seconds: int = Field(default=30, ge=10, le=3600)
    solo_roll_seconds: int = Field(default=30, ge=10, le=3600)
    payment_deadline_hours: int = Field(default=24, ge=1)  # Hours to pay before an unpaid order is cancelled
    # How many orders of a customer can wait for their first payment at once. Each one has a ticket in Discord, where a category takes 50
    unpaid_orders_per_customer: int = Field(default=10, ge=1)
    schedule_max_days: int = Field(default=60, ge=1)  # How far ahead /schedule can ask for a time
    booster_earnings_rate_bp: int = Field(default=6500, ge=1, le=10000)  # Basis points: 6500 = 65.00%
    payment_stale_alert_hours: int = 12  # Hours before AWAITING_CONFIRMATION triggers stale alert
    review_reminder_delay_hours: int = 1  # Hours after completion before sending review reminder DM

    # The live connections of the web (app/websocket.py): how many pages can be open at once at one address, and of one person
    live_pages_per_address: int = Field(default=5, ge=1)
    live_pages_per_person: int = Field(default=3, ge=1)

    # How many proxies there are in front of the API. The address of a visitor is the one that the first of them wrote (app/middleware.py)
    trusted_proxy_count: int = Field(default=1, ge=1)
    # Is there a tunnel of Cloudflare in front of a proxy of this server? Without it, what Cloudflare says counts only if it calls by itself
    behind_cloudflare: bool = False

    # ngrok domain (for public access)
    ngrok_domain: str = ""


def refuse_weak_secrets(settings: Settings) -> None:
    """Before the app starts: each one is written by whoever installs it, and long enough. It says which one is not, and not what it is."""
    said = {name: getattr(settings, name).strip() for name in (
        "secret_key", "bot_api_key", "metrics_key", "previous_secret_key", "previous_bot_api_key", "discord_bot_token", "discord_client_secret",
    )}
    inside = {f"The password in {name.upper()}": urlsplit(getattr(settings, name)).password or "" for name in ("database_url", "redis_url")}
    for name, value in {**{name.upper(): value for name, value in said.items()}, **inside}.items():
        if value.lower().startswith("your"):
            raise RuntimeError(f"{name} still has the text of an example. Write your own (use: openssl rand -hex 32, or the one of Discord)")
    # The ones of Discord are as long as Discord says. The others are ours, and only the first two have to be there
    for name in ("secret_key", "bot_api_key", "metrics_key", "previous_secret_key", "previous_bot_api_key"):
        if (said[name] or name in ("secret_key", "bot_api_key")) and len(said[name]) < 32:
            raise RuntimeError(f"{name.upper()} must be at least 32 characters (use: openssl rand -hex 32)")


@lru_cache()
def get_settings() -> Settings:
    return Settings()


def refresh_settings():
    """Clear cached settings to pick up new environment values."""
    get_settings.cache_clear()
