"""Pydantic schemas for API requests and responses."""

from typing import Literal

from pydantic import BaseModel, Field


class AuthorResponse(BaseModel):
    name: str = Field(examples=["Свінарьов Євген-Микола Сергійович"])
    group: str = Field(examples=["КІСК-12"])


class HealthResponse(BaseModel):
    status: Literal["ok"]
