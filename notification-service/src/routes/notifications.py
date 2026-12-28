from typing import Annotated, Optional

from fastapi import APIRouter, Query

from src.routes.common import Limit, Offset, errors, paginate
from src.schemas import Notification
from src.services import notifications as service

router = APIRouter(prefix="/notifications", tags=["notifications"])


@router.get("", summary="Lister les notifications, de la plus ancienne à la plus récente")
def list_notifications(
    user_id: Optional[int] = None,
    event: Annotated[Optional[str], Query(examples=["reservation.created"])] = None,
    limit: Limit = None,
    offset: Offset = 0,
) -> list[Notification]:
    return paginate(service.list_notifications(user_id, event), limit, offset)


@router.get(
    "/{notification_id}",
    summary="Détail d'une notification",
    responses=errors({404: "Notification introuvable"}),
)
def get_notification(notification_id: int) -> Notification:
    return service.get_notification(notification_id)
