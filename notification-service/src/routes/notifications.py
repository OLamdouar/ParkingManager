from typing import Annotated, Optional

from fastapi import APIRouter, Query

from src.auth import SignedIn, own_or_chosen
from src.errors import NotFoundError
from src.routes.common import Limit, Offset, errors
from src.schemas import Notification
from src.services import notifications as service

router = APIRouter(prefix="/notifications", tags=["notifications"])


@router.get("", summary="Mes notifications, de la plus ancienne à la plus récente")
def list_notifications(
    caller: SignedIn,
    user_id: Optional[int] = None,
    event: Annotated[Optional[str], Query(examples=["reservation.created"])] = None,
    limit: Limit = None,
    offset: Offset = 0,
) -> list[Notification]:
    """`user_id` : un autre utilisateur, pour un administrateur."""
    return service.list_notifications(own_or_chosen(caller, user_id), event, limit, offset)


@router.get(
    "/{notification_id}",
    summary="Détail d'une notification",
    responses=errors({404: "Notification introuvable"}),
)
def get_notification(notification_id: int, caller: SignedIn) -> Notification:
    notification = service.get_notification(notification_id)
    if not caller.can_see(notification.user_id):
        raise NotFoundError("Notification introuvable")
    return notification
