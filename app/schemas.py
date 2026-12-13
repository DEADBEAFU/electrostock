"""Pydantic schemas for API requests and responses."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, computed_field


class AuthorResponse(BaseModel):
    name: str = Field(examples=["Свінарьов Євген-Микола Сергійович"])
    group: str = Field(examples=["КІСК-12"])


class HealthResponse(BaseModel):
    status: Literal["ok"]


class AuthResponse(BaseModel):
    authenticated: Literal[True]
    key_id: str


class ComponentInput(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
    )

    name: str = Field(min_length=1, max_length=120)
    category: str = Field(min_length=1, max_length=80)
    value: str = Field(default="", max_length=120)
    package: str = Field(default="", max_length=80)
    quantity: int = Field(default=0, ge=0, le=1000000, strict=True)
    low_stock_threshold: int = Field(
        default=0,
        ge=0,
        le=1000000,
        strict=True,
    )
    storage_location: str = Field(default="", max_length=120)
    unit_price_minor: int = Field(ge=0, le=1000000000, strict=True)
    currency: Literal["UAH", "USD", "EUR"] = "UAH"
    notes: str = Field(default="", max_length=1000)


class ComponentResponse(ComponentInput):
    id: int = Field(gt=0)
    created_at: str = Field(description="Creation timestamp in UTC")
    updated_at: str = Field(description="Last update timestamp in UTC")

    @computed_field
    @property
    def low_stock(self) -> bool:
        return self.quantity <= self.low_stock_threshold
