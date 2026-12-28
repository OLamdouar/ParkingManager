"""Transforme les événements reçus en notifications lisibles."""
import json
import logging
from typing import Optional

from sqlalchemy import select

from src.db import Session, paginate
from src.errors import NotFoundError
from src.models import NotificationRow
from src.schemas import Notification, NotificationIn

logger = logging.getLogger("notification")


def build_message(event: str, data: dict) -> str:
    where = f"place {data.get('spot_number')} ({data.get('vehicle_type')}) du parking « {data.get('parking_name')} »"
    plate = data.get("plate")
    rid = data.get("reservation_id")
    if event == "reservation.created":
        return f"Réservation n°{rid} confirmée : {where} pour le véhicule {plate}."
    if event == "reservation.cancelled":
        return f"Réservation n°{rid} annulée : {where} (véhicule {plate}) est de nouveau libre."
    return f"Événement {event} reçu."


def handle_event(channel: str, raw: str) -> Optional[Notification]:
    """Enregistre un message Redis comme notification. Ignore les messages invalides."""
    try:
        data = json.loads(raw)
        if not isinstance(data, dict):
            raise ValueError("le message n'est pas un objet JSON")
        event = data.get("event", channel)
        content = NotificationIn(
            event=event,
            user_id=data.get("user_id"),
            message=build_message(event, data),
            timestamp=data.get("timestamp"),
            data=data,
        )
    except ValueError as exc:  # JSON invalide ou champ du mauvais type
        logger.warning("Message ignoré sur %s : %s", channel, exc)
        return None
    with Session.begin() as db:
        row = NotificationRow(**content.model_dump())
        db.add(row)
        db.flush()
        notification = Notification.model_validate(row)
    logger.info("NOTIFICATION [%s] → %s", event, notification.message)
    return notification


def list_notifications(
    user_id: Optional[int] = None,
    event: Optional[str] = None,
    limit: Optional[int] = None,
    offset: int = 0,
) -> list[Notification]:
    query = select(NotificationRow).order_by(NotificationRow.id)
    if user_id is not None:
        query = query.where(NotificationRow.user_id == user_id)
    if event is not None:
        query = query.where(NotificationRow.event == event)
    with Session() as db:
        rows = db.scalars(paginate(query, limit, offset))
        return [Notification.model_validate(row) for row in rows]


def get_notification(notification_id: int) -> Notification:
    with Session() as db:
        row = db.get(NotificationRow, notification_id)
        if row is None:
            raise NotFoundError("Notification introuvable")
        return Notification.model_validate(row)
