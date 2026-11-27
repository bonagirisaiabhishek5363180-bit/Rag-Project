from __future__ import annotations
from datetime import datetime
from typing import Optional, TYPE_CHECKING
from sqlalchemy import DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship
from backend.models.base import Base, utc_now

if TYPE_CHECKING:
    from backend.models.user import User


class Profile(Base):
    __tablename__ = "profiles"

    user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="CASCADE"),
        primary_key=True
    )
    display_name: Mapped[str] = mapped_column(String(100), default="", nullable=False)
    bio: Mapped[str] = mapped_column(Text, default="", nullable=False)

    # Object storage reference columns (NO IMAGE BYTES / NO BASE64 IN DATABASE)
    avatar_key: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    avatar_content_type: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    avatar_size_bytes: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    avatar_updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)

    user: Mapped["User"] = relationship("User", back_populates="profile")
