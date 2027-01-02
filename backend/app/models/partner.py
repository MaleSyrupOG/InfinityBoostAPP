"""API Partner model for external community integrations."""
import uuid
from datetime import datetime, timezone

from sqlalchemy import String, Integer, Boolean, DateTime
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.dialects.postgresql import UUID, JSONB

from app.database import Base


def _utc_now_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class ApiPartner(Base):
    __tablename__ = "api_partners"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    name: Mapped[str] = mapped_column(String(100))
    api_key_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    permissions: Mapped[list] = mapped_column(JSONB, default=list)
    # The requests that its key can make in a minute (get_partner)
    rate_limit_per_minute: Mapped[int] = mapped_column(Integer, default=60)
    # Its orders that can wait for their payment at once, each one with its ticket in Discord (refuse_more_orders)
    max_unpaid_orders: Mapped[int] = mapped_column(Integer, default=20, server_default="20")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utc_now_naive)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    def __repr__(self):
        return f"<ApiPartner {self.name} active={self.is_active}>"
