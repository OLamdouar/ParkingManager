"""Table de la base du service Notifications."""
import uuid
from typing import Optional

from sqlalchemy import Index, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from src.db import Base


class NotificationRow(Base):
    __tablename__ = "notifications"
    __table_args__ = (Index("uq_notifications_event_id", "event_id", unique=True),)

    id: Mapped[int] = mapped_column(primary_key=True)
    # Identifiant de l'événement : un événement reçu deux fois n'est enregistré qu'une fois
    event_id: Mapped[Optional[uuid.UUID]]
    event: Mapped[str] = mapped_column(String(100), index=True)
    # Utilisateur géré par un autre service : simple référence, sans clé étrangère
    user_id: Mapped[Optional[int]] = mapped_column(index=True)
    message: Mapped[str] = mapped_column(Text)
    timestamp: Mapped[Optional[str]] = mapped_column(String(50))
    data: Mapped[dict] = mapped_column(JSONB)  # événement d'origine complet
