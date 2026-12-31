from typing import Literal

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


class CameWith(BaseModel):
    """What whoever writes down the gold of a customer says of it: one of the two (services/payment_confirmation.py)."""
    payment_code: str | None = Field(None, max_length=64)
    without_code: bool = False
    # It is for a seat of a run that somebody else has: the order is cancelled, and this gold goes back to its customer
    give_back: bool = False


class GivenBy(BaseModel):
    # Of an order that its advertiser collects, or did (services/collected_orders.py)
    given_by: Literal["customer", "advertiser"] | None = None
    # What was paid of the order when they looked at it or, for a payout by hand, what was paid by hand of it. Without it nothing is written
    # down (services/ledger.py): the same gold would be in the order twice
    arrived_before: int | None = Field(None, ge=0)


class ConfirmPayment(CameWith):
    """The payment that the customer says they sent. Without a body when no gold arrives: a balance covers the order."""
    model_config = ConfigDict(strict=True)

    left: int | None = Field(None, ge=0)  # what was left to pay when they looked at it: it is what they say that arrived


class TransactionCreate(CameWith, GivenBy, TransactionBase):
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
    booster_discord_id: str | None = Field(None, max_length=50)  # whom a payout pays, if its order names no booster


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


# What a row of Transactions can be: a line of the ledger of an order, or gold between the platform and an advertiser
Movement = Literal["payment", "refund", "payout", "advertiser_payout", "commission_kept", "paid_back"]


class TransactionWithOrderResponse(TransactionResponse):
    """A row of Transactions. What is of the ledger is in the order that it names, and a payout of an advertiser can be of several or of none."""
    type: Movement
    type_name: str  # in words
    received_by: str  # who has the gold since then: a character of the platform, or somebody by their name
    received_with: str | None = None  # the character of that somebody, if it was written down
    order_id: UUID | None
    order_number: str | None = None
    service_name: str | None = None
    customer_discord_id: str | None = None
    confirmed_by_discord_username: str | None = None
    booster_discord_username: str | None = None  # whom a payout pays. None: an old one by hand, of the booster of its order
    can_undo: bool = False  # it is of a collected order, and what was written down in it can be taken off
    another_undoes: bool = False  # the same, and the order is of whoever asks: another admin does it


class TransactionListResponse(BaseModel):
    transactions: list[TransactionWithOrderResponse]
    total: int
    page: int
    page_size: int
