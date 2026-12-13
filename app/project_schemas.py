"""Pydantic schemas for projects and bills of materials."""

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas import ComponentResponse

MAX_BOM_ITEMS = 200

ComponentId = Annotated[
    int,
    Field(gt=0, le=9223372036854775807, strict=True),
]


class ProjectInput(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
    )

    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=1000)


class ProjectResponse(ProjectInput):
    id: int = Field(gt=0)
    created_at: str = Field(description="Creation timestamp in UTC")
    updated_at: str = Field(description="Last update timestamp in UTC")


class BomItemInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    component_id: ComponentId
    required_quantity: int = Field(
        ge=1,
        le=1000000,
        strict=True,
    )


class BomInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[BomItemInput] = Field(max_length=MAX_BOM_ITEMS)

    @field_validator("items")
    @classmethod
    def validate_unique_components(
        cls,
        items: list[BomItemInput],
    ) -> list[BomItemInput]:
        component_ids = [item.component_id for item in items]

        if len(component_ids) != len(set(component_ids)):
            raise ValueError(
                "Each component may appear only once in a BOM"
            )

        return items


class BomItemResponse(BomItemInput):
    component: ComponentResponse


class ProjectDetailResponse(ProjectResponse):
    bom: list[BomItemResponse]
