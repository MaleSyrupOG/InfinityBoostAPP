from pydantic import BaseModel, ConfigDict
from uuid import UUID
from datetime import datetime
from app.models.transaction import TransactionType, PaymentMethod


class TransactionBase(BaseModel):
    gold_amount: int
    character_received: str
    realm_received: str
    notes: str | None = None


class TransactionCreate(TransactionBase):
    model_config = ConfigDict()  # strict=True removed: has UUID and Enum fields that fail FastAPI validate_python in strict mode

    order_id: UUID | None = None
    order_number: str | None = None  # Alternative to order_id
    type: TransactionType = TransactionType.PAYMENT
    paid_by_discord_id: str | None = None
    paid_by_character: str | None = None
    paid_by_realm: str | None = None
    payment_method: PaymentMethod = PaymentMethod.TRADE
    screenshot_url: str | None = None
    total_gold: int | None = None  # Allow updating the order's total gold (for price negotiation)


class TransactionResponse(TransactionBase):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    order_id: UUID
    type: TransactionType
    paid_by_discord_id: str | None
    paid_by_character: str | None
    paid_by_realm: str | None
    payment_method: PaymentMethod | None
    screenshot_url: str | None
    confirmed_by: UUID | None
    confirmed_by_discord_id: str | None
    confirmed_at: datetime | None
    created_at: datetime


class TransactionWithOrderResponse(TransactionResponse):
    order_number: str | None = None
    service_name: str | None = None
    customer_discord_id: str | None = None
    confirmed_by_discord_username: str | None = None


class TransactionListResponse(BaseModel):
    transactions: list[TransactionWithOrderResponse]
    total: int
    page: int
    page_size: int
