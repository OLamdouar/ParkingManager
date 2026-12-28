from typing import Optional

from fastapi import APIRouter, Query

from src.schemas import Notification
from src.services import notifications as service

router = APIRouter()


@router.get("/notifications", response_model=list[Notification])
def list_notifications(user_id: Optional[int] = Query(default=None)) -> list[Notification]:
    return service.list_notifications(user_id)
