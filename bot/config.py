import os
from dotenv import load_dotenv

load_dotenv()


class Config:
    # REQUIRED - Discord bot token from Developer Portal
    BOT_TOKEN = os.getenv("DISCORD_BOT_TOKEN", "")
    GUILD_ID = int(os.getenv("DISCORD_GUILD_ID", "0"))
    DATABASE_URL = os.getenv("DATABASE_URL", "postgresql+asyncpg://postgres:password@localhost:5432/wow_pos")
    API_URL = os.getenv("API_URL", "http://backend:8000")
    # REQUIRED - must match backend BOT_API_KEY (generate with: openssl rand -hex 32)
    BOT_API_KEY = os.getenv("BOT_API_KEY", "")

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
    TICKET_INACTIVE_HOURS = int(os.getenv("TICKET_INACTIVE_HOURS", "48"))
    PAYMENT_DEADLINE_HOURS = int(os.getenv("PAYMENT_DEADLINE_HOURS", "24"))
