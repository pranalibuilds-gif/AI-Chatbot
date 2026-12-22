from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.core.prompts import ThreadCategory
from app.schemas.feedback import FeedbackResponse

MessageRole = Literal["user", "assistant"]


class ThreadCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(default="New Chat", min_length=1, max_length=120)
    category: ThreadCategory | None = None
    preset_id: UUID | None = None

    @field_validator("title", mode="before")
    @classmethod
    def strip_title(cls, value: object) -> object:
        if isinstance(value, str):
            stripped = value.strip()
            if not stripped:
                raise ValueError("title must not be empty")
            return stripped
        return value


class ThreadUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, min_length=1, max_length=120)
    category: ThreadCategory | None = None
    preset_id: UUID | None = None

    @field_validator("title")
    @classmethod
    def strip_title(cls, value: str | None) -> str:
        if value is None or not value.strip():
            raise ValueError("title must not be empty")
        return value.strip()

    @model_validator(mode="after")
    def require_update_fields(self) -> "ThreadUpdate":
        if not self.model_fields_set:
            raise ValueError("at least one field must be provided")
        for field_name in self.model_fields_set:
            if field_name != "preset_id" and getattr(self, field_name) is None:
                raise ValueError(f"{field_name} cannot be null")
        return self


class MessageRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    thread_id: UUID
    role: MessageRole
    content: str
    created_at: datetime
    feedback: FeedbackResponse | None = None


class ThreadResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    title: str
    category: ThreadCategory
    preset_id: UUID | None
    created_at: datetime
    updated_at: datetime


class ThreadDetailResponse(ThreadResponse):
    messages: list[MessageRead]
