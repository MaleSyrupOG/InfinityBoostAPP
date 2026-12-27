from pydantic import BaseModel, ConfigDict, Field
from uuid import UUID
from datetime import datetime
from app.models.transaction import TransactionType, PaymentMethod


class TransactionBase(BaseModel):
    """No limits here, they are in TransactionCreate: what was saved before one existed must still be readable."""
    gold_amount: int
    character_received: str
    realm_received: str
    notes: str | None = None


class TransactionCreate(TransactionBase):
    model_config = ConfigDict()  # strict=True removed: has UUID and Enum fields that fail FastAPI validate_python in strict mode

    gold_amount: int = Field(..., gt=0, le=999_999_999)
    character_received: str = Field(..., max_length=50)
    realm_received: str = Field(..., max_length=100)
    notes: str | None = Field(None, max_length=2000)
    order_id: UUID | None = None
    order_number: str | None = Field(None, max_length=20)
    type: TransactionType = TransactionType.PAYMENT
    paid_by_discord_id: str | None = Field(None, max_length=50)
    paid_by_character: str | None = Field(None, max_length=50)
    paid_by_realm: str | None = Field(None, max_length=100)
    payment_method: PaymentMethod = PaymentMethod.TRADE
    screenshot_url: str | None = Field(None, max_length=500)
    total_gold: int | None = Field(None, gt=0, le=999_999_999)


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
