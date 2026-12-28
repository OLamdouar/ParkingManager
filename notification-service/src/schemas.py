"""Modèles Pydantic."""
from typing import Optional

from pydantic import BaseModel


class Notification(BaseModel):
    id: int
    event: str
    user_id: Optional[int] = None
    message: str
    timestamp: Optional[str] = None
    data: dict
