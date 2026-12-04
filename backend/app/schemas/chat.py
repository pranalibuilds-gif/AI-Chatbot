from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.thread import MessageRead


class MessageCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    content: str = Field(min_length=1, max_length=8000)
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=128)

    @field_validator("content", mode="before")
    @classmethod
    def strip_content(cls, value: object) -> object:
        if isinstance(value, str):
            stripped = value.strip()
            if not stripped:
                raise ValueError("content must not be empty")
            return stripped
        return value

    @field_validator("idempotency_key")
    @classmethod
    def strip_idempotency_key(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if not value.strip():
            raise ValueError("idempotency_key must not be empty")
        return value.strip()


__all__ = ["MessageCreate", "MessageRead"]
