import uuid
from datetime import datetime

from pydantic import BaseModel, Field


class CategoryCreate(BaseModel):
    name: str = Field(min_length=1, max_length=50)
    icon: str = Field(default="category", max_length=50)
    color: str = Field(default="#6BD8CB", pattern=r"^#[0-9a-fA-F]{6}$")
    parent_id: uuid.UUID | None = None


class CategoryUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=50)
    icon: str | None = Field(default=None, max_length=50)
    color: str | None = Field(default=None, pattern=r"^#[0-9a-fA-F]{6}$")
    parent_id: uuid.UUID | None = None


class CategoryResponse(BaseModel):
    model_config = {"from_attributes": True}

    id: uuid.UUID
    user_id: uuid.UUID | None
    name: str
    icon: str
    color: str
    parent_id: uuid.UUID | None
    is_default: bool
    created_at: datetime
