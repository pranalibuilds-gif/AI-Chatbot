import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, String, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class UserPreference(Base):
    __tablename__ = "user_preferences"
    __table_args__ = (
        CheckConstraint(
            "default_category IN ('casual', 'professional', 'creative')",
            name="default_category_valid",
        ),
        CheckConstraint("theme IN ('system', 'light', 'dark')", name="theme_valid"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    bot_name: Mapped[str] = mapped_column(
        String(80), nullable=False, default="Assistant", server_default="Assistant"
    )
    theme: Mapped[str] = mapped_column(
        String(16), nullable=False, default="system", server_default="system"
    )
    default_category: Mapped[str] = mapped_column(
        String(32), nullable=False, default="casual", server_default="casual"
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )
