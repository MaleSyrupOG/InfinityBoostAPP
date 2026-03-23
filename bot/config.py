import logging
import os

from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger(__name__)


class Config:
    # REQUIRED - Discord bot token from Developer Portal
    BOT_TOKEN = os.getenv("DISCORD_BOT_TOKEN", "")
    GUILD_ID = int(os.getenv("DISCORD_GUILD_ID", "0"))
    DATABASE_URL = os.getenv("DATABASE_URL", "")
    API_URL = os.getenv("API_URL", "http://backend:8000")
    # REQUIRED - must match backend BOT_API_KEY (generate with: openssl rand -hex 32)
    BOT_API_KEY = os.getenv("BOT_API_KEY", "")
    FRONTEND_URL = (os.getenv("FRONTEND_URL") or "https://infinityboost.me").rstrip("/")
    # OG preview URL base — backend serves /og/* endpoints for Discord rich previews
    OG_BASE_URL = (os.getenv("OG_BASE_URL") or os.getenv("API_URL") or "https://api.infinityboost.me").rstrip("/")
    SLA_ALERT_CHANNEL_ID = int(os.getenv("SLA_ALERT_CHANNEL_ID", "0"))

    # Channel IDs (REQUIRED - set these in your .env)
    ORDER_CHANNEL_ID = int(os.getenv("ORDER_CHANNEL_ID", "0"))
    TICKET_CATEGORY_ID = int(os.getenv("TICKET_CATEGORY_ID", "0"))
    WFPAYMENT_CATEGORY_ID = int(os.getenv("WFPAYMENT_CATEGORY_ID", "0"))
    CREATE_ORDER_CHANNEL_ID = int(os.getenv("CREATE_ORDER_CHANNEL_ID", "0"))
    AUDIT_LOG_CHANNEL_ID = int(os.getenv("AUDIT_LOG_CHANNEL_ID", "0"))
    ORDER_STATUS_CHANNEL_ID = int(os.getenv("ORDER_STATUS_CHANNEL_ID", "0"))
    TRANSCRIPT_CHANNEL_ID = int(os.getenv("TRANSCRIPT_CHANNEL_ID", "0"))
    BOOSTER_APPLICATIONS_CHANNEL_ID = int(os.getenv("BOOSTER_APPLICATIONS_CHANNEL_ID", "0"))
    ADVERTISER_APPLICATIONS_CHANNEL_ID = int(os.getenv("ADVERTISER_APPLICATIONS_CHANNEL_ID", "0"))
    DISPUTE_CATEGORY_ID = int(os.getenv("DISPUTE_CATEGORY_ID", "0"))

    # Role IDs
    ADMIN_ROLE_ID = int(os.getenv("ADMIN_ROLE_ID", "0"))
    BOOSTER_ROLE_ID = int(os.getenv("BOOSTER_ROLE_ID", "0"))
    ADVERTISER_ROLE_ID = int(os.getenv("ADVERTISER_ROLE_ID", "0"))

    # Error alerting -- defaults to AUDIT_LOG_CHANNEL_ID if not set separately
    ERROR_ALERT_CHANNEL_ID = int(
        os.getenv("ERROR_ALERT_CHANNEL_ID", "0")
    ) or int(os.getenv("AUDIT_LOG_CHANNEL_ID", "0"))

    # Settings
    BOOSTER_EARNINGS_RATE = float(os.getenv("BOOSTER_EARNINGS_RATE", "0.65"))
    TICKET_INACTIVE_HOURS = int(os.getenv("TICKET_INACTIVE_HOURS", "48"))
    PAYMENT_DEADLINE_HOURS = int(os.getenv("PAYMENT_DEADLINE_HOURS", "24"))
    PRESENCE_GRACE_MINUTES = int(os.getenv("PRESENCE_GRACE_MINUTES", "5"))
    PRESENCE_MANUAL_OVERRIDE_MINUTES = int(os.getenv("PRESENCE_MANUAL_OVERRIDE_MINUTES", "60"))

    @classmethod
    def validate(cls) -> None:
        """Validate that all required configuration values are set.

        Raises RuntimeError if any critical env var is missing or empty.
        Logs warnings for non-critical but recommended values.
        """
        missing: list[str] = []
        if not cls.BOT_TOKEN:
            missing.append("DISCORD_BOT_TOKEN")
        if not cls.BOT_API_KEY:
            missing.append("BOT_API_KEY")
        if not cls.DATABASE_URL:
            missing.append("DATABASE_URL")
        if missing:
            raise RuntimeError(
                f"Required environment variables are not set: {', '.join(missing)}. "
                "The bot cannot start without these values."
            )
        if not cls.SLA_ALERT_CHANNEL_ID:
            logger.warning(
                "SLA_ALERT_CHANNEL_ID is not set; SLA alerts will not be posted to a channel"
            )
