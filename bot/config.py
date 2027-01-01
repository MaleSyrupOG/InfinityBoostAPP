import logging
import os

from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger(__name__)


class Config:
    # REQUIRED - Discord bot token from Developer Portal
    BOT_TOKEN = os.getenv("DISCORD_BOT_TOKEN", "")
    GUILD_ID = int(os.getenv("DISCORD_GUILD_ID", "0"))
    API_URL = os.getenv("API_URL", "http://backend:8000")
    # REQUIRED - must match backend BOT_API_KEY (generate with: openssl rand -hex 32)
    BOT_API_KEY = os.getenv("BOT_API_KEY", "")
    FRONTEND_URL = (os.getenv("FRONTEND_URL") or "https://infinityboost.me").rstrip("/")
    # The same one as in the e-mails and on the web: one that never expires
    DISCORD_INVITE_URL = os.getenv("DISCORD_INVITE_URL") or "https://discord.gg/sNNhdhGRXB"
    SLA_ALERT_CHANNEL_ID = int(os.getenv("SLA_ALERT_CHANNEL_ID", "0"))

    # Channel IDs (REQUIRED - set these in your .env)
    ORDER_CHANNEL_ID = int(os.getenv("ORDER_CHANNEL_ID", "0"))
    TICKET_CATEGORY_ID = int(os.getenv("TICKET_CATEGORY_ID", "0"))
    WFPAYMENT_CATEGORY_ID = int(os.getenv("WFPAYMENT_CATEGORY_ID", "0"))
    CREATE_ORDER_CHANNEL_ID = int(os.getenv("CREATE_ORDER_CHANNEL_ID", "0"))
    AUDIT_LOG_CHANNEL_ID = int(os.getenv("AUDIT_LOG_CHANNEL_ID", "0"))
    ORDER_STATUS_CHANNEL_ID = int(os.getenv("ORDER_STATUS_CHANNEL_ID", "0"))
    RAIDS_CHANNEL_ID = int(os.getenv("RAIDS_CHANNEL_ID", "0"))  # where each run of a raid has its message
    TRANSCRIPT_CHANNEL_ID = int(os.getenv("TRANSCRIPT_CHANNEL_ID", "0"))
    BOOSTER_APPLICATIONS_CHANNEL_ID = int(os.getenv("BOOSTER_APPLICATIONS_CHANNEL_ID", "0"))
    ADVERTISER_APPLICATIONS_CHANNEL_ID = int(os.getenv("ADVERTISER_APPLICATIONS_CHANNEL_ID", "0"))
    DISPUTE_CATEGORY_ID = int(os.getenv("DISPUTE_CATEGORY_ID", "0"))

    # Whoever has this Discord ID is the owner of the website: an admin whatever roles they have here (cogs/base.py). It is
    # compared as text, so something that is not an ID is nobody's.
    OWNER_DISCORD_ID = os.getenv("OWNER_DISCORD_ID", "").strip()

    # Role IDs
    ADMIN_ROLE_ID = int(os.getenv("ADMIN_ROLE_ID", "0"))
    BOOSTER_ROLE_ID = int(os.getenv("BOOSTER_ROLE_ID", "0"))
    ADVERTISER_ROLE_ID = int(os.getenv("ADVERTISER_ROLE_ID", "0"))

    # Error alerting -- defaults to AUDIT_LOG_CHANNEL_ID if not set separately
    ERROR_ALERT_CHANNEL_ID = int(
        os.getenv("ERROR_ALERT_CHANNEL_ID", "0")
    ) or int(os.getenv("AUDIT_LOG_CHANNEL_ID", "0"))

    # Settings
    TICKET_INACTIVE_HOURS = int(os.getenv("TICKET_INACTIVE_HOURS", "48"))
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
        if missing:
            raise RuntimeError(
                f"Required environment variables are not set: {', '.join(missing)}. "
                "The bot cannot start without these values."
            )
        if not cls.alerts_channel_id():
            logger.warning(
                "Neither SLA_ALERT_CHANNEL_ID nor AUDIT_LOG_CHANNEL_ID is set: what needs an admin is not said in Discord"
            )

        if not cls.TRANSCRIPT_CHANNEL_ID:
            logger.warning("TRANSCRIPT_CHANNEL_ID is not set: nothing is kept of what was said in a support ticket once it closes")

    @classmethod
    def alerts_channel_id(cls) -> int:
        """The channel where all the admins read what needs one of them, and who takes care of it."""
        return cls.SLA_ALERT_CHANNEL_ID or cls.AUDIT_LOG_CHANNEL_ID
