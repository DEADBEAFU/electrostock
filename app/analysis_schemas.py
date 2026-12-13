"""Pydantic schemas for assembly analysis and cost estimation."""

from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field

from app.services.exchange_rates import RateStatus


class ExchangeRateResponse(BaseModel):
    source: Literal["NBU"] = "NBU"
    status: RateStatus
    exchange_date: date | None = None
    fetched_at: datetime | None = None
    usd_uah: Decimal | None = None
    eur_uah: Decimal | None = None


class AssemblyItemResponse(BaseModel):
    component_id: int
    name: str
    required_per_device: int
    stock_quantity: int
    required_quantity: int
    deficit_quantity: int
    maximum_devices: int
    unit_price_minor: int
    currency: Literal["UAH", "USD", "EUR"]
    total_cost_uah: Decimal | None = None
    purchase_cost_uah: Decimal | None = None


class AssemblyAnalysisResponse(BaseModel):
    project_id: int
    project_name: str
    target_quantity: int = Field(ge=1, le=10000)
    bom_empty: bool
    can_fulfill: bool
    maximum_devices: int
    total_component_types: int
    shortage_component_types: int
    total_cost_uah: Decimal | None = None
    purchase_cost_uah: Decimal | None = None
    exchange_rates: ExchangeRateResponse
    items: list[AssemblyItemResponse]
