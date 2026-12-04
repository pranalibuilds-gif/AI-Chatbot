from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

Theme = Literal["light", "dark", "system"]
Category = Literal["casual", "professional", "creative"]


class PreferenceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    user_id: UUID
    bot_name: str
    theme: Theme
    default_category: Category
    updated_at: datetime


class PreferenceUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    bot_name: str | None = Field(default=None, min_length=1, max_length=50)
    theme: Theme | None = None
    default_category: Category | None = None

    @field_validator("bot_name")
    @classmethod
    def normalize_bot_name(cls, value: str | None) -> str:
        if value is None or not value.strip():
            raise ValueError("bot_name must not be empty")
        return value.strip()

    @model_validator(mode="after")
    def reject_null_updates(self) -> "PreferenceUpdate":
        for field_name in self.model_fields_set:
            if getattr(self, field_name) is None:
                raise ValueError(f"{field_name} cannot be null")
        return self
