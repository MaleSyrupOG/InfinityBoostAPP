from pydantic import BaseModel
from uuid import UUID
from datetime import datetime
from app.models.service import ServiceCategory, OptionType


class ServiceOptionCreate(BaseModel):
    name: str
    option_type: OptionType
    choices: dict | None = None
    min_value: int | None = None
    max_value: int | None = None
    price_per_unit: int | None = None
    boolean_price: int | None = None
    is_required: bool = False
    sort_order: int = 0


class ServiceOptionResponse(ServiceOptionCreate):
    id: UUID
    service_id: UUID

    class Config:
        from_attributes = True


class ServiceBase(BaseModel):
    name: str
    category: ServiceCategory
    description: str
    price_eu: int = 0
    price_us: int = 0
    price_kr: int = 0
    price_tw: int = 0
    is_active: bool = True
    image_url: str | None = None
    sort_order: int = 0


class ServiceCreate(ServiceBase):
    options: list[ServiceOptionCreate] | None = None


class ServiceUpdate(BaseModel):
    name: str | None = None
    category: ServiceCategory | None = None
    description: str | None = None
    price_eu: int | None = None
    price_us: int | None = None
    price_kr: int | None = None
    price_tw: int | None = None
    is_active: bool | None = None
    image_url: str | None = None
    sort_order: int | None = None


class ServiceResponse(ServiceBase):
    id: UUID
    created_at: datetime
    options: list[ServiceOptionResponse] = []

    class Config:
        from_attributes = True
