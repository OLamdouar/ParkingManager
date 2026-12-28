"""Table de la base du service Notifications."""
from typing import Optional

from sqlalchemy import String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from src.db import Base


class NotificationRow(Base):
    __tablename__ = "notifications"

    id: Mapped[int] = mapped_column(primary_key=True)
    event: Mapped[str] = mapped_column(String(100), index=True)
    # Utilisateur géré par un autre service : simple référence, sans clé étrangère
    user_id: Mapped[Optional[int]] = mapped_column(index=True)
    message: Mapped[str] = mapped_column(Text)
    timestamp: Mapped[Optional[str]] = mapped_column(String(50))
    data: Mapped[dict] = mapped_column(JSONB)  # événement d'origine complet
