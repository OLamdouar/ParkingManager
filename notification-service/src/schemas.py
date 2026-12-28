"""Modèles Pydantic."""
from typing import Optional

from pydantic import BaseModel, ConfigDict


class NotificationIn(BaseModel):
    event: str
    user_id: Optional[int] = None
    message: str
    timestamp: Optional[str] = None
    data: dict


class Notification(NotificationIn):
    model_config = ConfigDict(from_attributes=True)

    id: int
